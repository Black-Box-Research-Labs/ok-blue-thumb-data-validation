#!/usr/bin/env python3
"""
Objective 2: Volunteer Kit Precision vs Professional Field Precision
====================================================================
Two complementary analyses:

  Part A — Within-visit replicate precision (volunteer only)
    Volunteers take 2–3 replicate readings per visit for most parameters.
    CV = SD(replicates) / mean(replicates) × 100 per visit.
    Summarizes how reproducible a kit result is within a single field session.

  Part B — Temporal field precision (volunteer vs professional comparison)
    For sites with ≥3 visits, CV = SD(visits) / mean(visits) × 100.
    Compares site-level temporal variability between Blue Thumb and Rotating Basin.
    Uses the same truncation rules as the GLMM (statewide_lme.py):
      temporal overlap, longitudinal truncation, no subsampling (precision is
      about spread, not mean — subsampling is not applied here).

  Part C — Indoor QA precision (from Kim's data)
    Within-session SD and CV of volunteer readings against known standards.
    Already computed by objective1_accuracy.py; extracted here for Obj 2 framing.

Inputs:
  data/raw/arcgis_volunteer_all_params.csv
  data/raw/oklahoma_{param}.csv  (WQP professional data)
  data/raw/kim_qa_results.xlsx
  config/config.yaml

Output:
  data/outputs/objective2_precision/
    precision_report.txt
    precision_summary_partA.csv   (within-visit replicate CV)
    precision_summary_partB.csv   (temporal field CV, vol vs pro)
"""

import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yaml
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from datetime import datetime
from scipy import stats

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUT_DIR = DATA_DIR / "outputs" / "objective2_precision"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Replicate column definitions per parameter (volunteer kit structure)
#
# Volunteers switch test kits when a reading leaves a kit's range, and each kit
# writes to its own pair of *_Final columns. Reading a single pair therefore
# drops whole visits non-randomly by concentration, which is the same defect
# corrected in statewide_lme.py on 2026-09-07. Ranges are combined here on the
# *_Range flag so Part A covers every visit that has two readings.
#
# Column interpretation (verified against the raw layer, 2026-09-29):
#   Chloride: chloridetest3/5 are low-range drop counts; Chloride_Low*_Final is
#             those counts x5 mg/L. The high-range kit records only mg/L finals
#             in steps of 20 (546 visits, to 1,440 mg/L).
#   DO:       the kit labelled "High Range" is the ordinary one (3,339 visits,
#             1 mg/L per drop); "Low Range" is rare (105 visits, 0.2 mg/L).
#   OP:       orthotest1 is the background blank, NOT a reading -- per Rebecca
#             Bond's 2026-08-24 correction, the test is run twice like the
#             others. orthotest3/5 are the two independent comparator reads and
#             Orthophosphate_{Low,Mid,High}*_Final are their mg/L equivalents
#             across three wheel ranges.
#   pH:       pH1, pH2 are two reads of the colour-wheel comparator.
#   Nitrate:  nitratetest1, test2 are two reads of the strip comparator.
#
# Each entry is (range_field, [(range_label, col_1, col_2), ...]). A None
# range_field means the parameter has a single kit and the labels are ignored.
# ---------------------------------------------------------------------------
RANGE_REPLICATES = {
    "Chloride": ("Chloride_Range", [
        ("Low Range",  "Chloride_Low1_Final",  "Chloride_Low2_Final"),
        ("High Range", "Chloride_High1_Final", "Chloride_High2_Final"),
    ]),
    "DO": ("DO_Range", [
        ("Low Range",  "DO_Low1_Final",  "DO_Low2_Final"),
        ("High Range", "DO_High1_Final", "DO_High2_Final"),
    ]),
    "OP": ("Ortho_Range", [
        ("Low Range",  "Orthophosphate_Low1_Final",  "Orthophosphate_Low2_Final"),
        ("Mid Range",  "Orthophosphate_Mid1_Final",  "Orthophosphate_Mid2_Final"),
        ("High Range", "Orthophosphate_High1_Final", "Orthophosphate_High2_Final"),
    ]),
    "pH":      (None, [("single", "pH1", "pH2")]),
    "Nitrate": (None, [("single", "nitratetest1", "nitratetest2")]),
}

# Valid ranges (same as statewide_lme.py)
VALID_RANGES = {
    "Chloride":  (1, 2000),
    "DO":        (0, 25),
    "pH":        (4, 12),
    "Nitrate":   (0, 100),
    "OP":        (0, 10),
}

# WQP professional characteristic names
PRO_CHARACTERISTIC = {
    "Chloride": "Chloride",
    "DO":       "Dissolved oxygen (DO)",
    "pH":       "pH",
    "Nitrate":  "Nitrate",
    # Blue Thumb measures orthophosphate. WQP "Phosphorus" is total P for the
    # Rotating Basin, which includes particulate and organic fractions and so
    # exceeds orthophosphate by definition. Corrected in statewide_lme.py on
    # 2026-09-07; the same swap applied here.
    "OP":       "Orthophosphate",
}

PRO_FILE = {
    "Chloride": "raw/oklahoma_chloride.csv",
    "DO":       "raw/oklahoma_dissolved_oxygen_do.csv",
    "pH":       "raw/oklahoma_ph.csv",
    "Nitrate":  "raw/oklahoma_nitrate.csv",
    "OP":       "raw/oklahoma_orthophosphate.csv",
}

# Indoor QA session metadata (mirrors objective1_accuracy.py)
SESSION_META = [
    {"sheet": "Spr 2026-OP",           "param": "OP",      "known": 0.120, "col": "Orthophosphate", "exclude": False},
    {"sheet": "Spr 2024-pH,OP",        "param": "OP",      "known": 0.060, "col": "OP",             "exclude": False},
    {"sheet": "Fall 2022-Ammonia, OP", "param": "OP",      "known": 0.120, "col": "Orthophosphate", "exclude": False},
    {"sheet": "Spr 2020-pH, OP",       "param": "OP",      "known": 0.060, "col": "OP",             "exclude": True},
    {"sheet": "Spr 2019-OP",           "param": "OP",      "known": 0.088, "col": "OP",             "exclude": False},
    {"sheet": "Spr 2017-OP",           "param": "OP",      "known": 0.100, "col": "OP",             "exclude": False},
    {"sheet": "Fall 2025-pH, Nitrate", "param": "pH",      "known": 5.5,   "col": "pH",             "exclude": False},
    {"sheet": "Spr 2024-pH,OP",        "param": "pH",      "known": 10.0,  "col": "pH",             "exclude": False},
    {"sheet": "Spr 2022-pH, Nitrate",  "param": "pH",      "known": 6.0,   "col": "pH",             "exclude": False},
    {"sheet": "Spr 2020-pH, OP",       "param": "pH",      "known": 10.0,  "col": "pH",             "exclude": False},
    {"sheet": "Fall 2018-Ammonia,pH",  "param": "pH",      "known": 6.0,   "col": "pH",             "exclude": False},
    {"sheet": "Fall 2016-pH,Ammonia",  "param": "pH",      "known": 6.0,   "col": "pH",             "exclude": False},
    {"sheet": "Fall 2025-pH, Nitrate", "param": "Nitrate", "known": 8.0,   "col": "NO3-N mg/L",     "exclude": False},
    {"sheet": "Fall 2023-Nitrate",     "param": "Nitrate", "known": 8.0,   "col": "NO3-N mg/L",     "exclude": False},
    {"sheet": "Spr 2022-pH, Nitrate",  "param": "Nitrate", "known": 16.0,  "col": "Nitrate",        "exclude": False},
    {"sheet": "Fall 2019-Nitrate",     "param": "Nitrate", "known": 12.5,  "col": "Nitrate",        "exclude": False},
    {"sheet": "Fall 2017-Nitrate",     "param": "Nitrate", "known": 8.0,   "col": "NO3-N mg/L",     "exclude": False},
    {"sheet": "Fall 2024-Ammonia",     "param": "Ammonia", "known": 0.6,   "col": "Ammonia mg/L",   "exclude": False},
    {"sheet": "Fall 2022-Ammonia, OP", "param": "Ammonia", "known": 0.4,   "col": "Ammonia",        "exclude": False},
    {"sheet": "Fall 2020-Ammonia",     "param": "Ammonia", "known": 0.6,   "col": "Ammonia",        "exclude": False},
    {"sheet": "Fall 2018-Ammonia,pH",  "param": "Ammonia", "known": 0.4,   "col": "NH3-N mg/L",     "exclude": False},
    {"sheet": "Fall 2016-pH,Ammonia",  "param": "Ammonia", "known": 0.6,   "col": "Ammonia mg/L N", "exclude": False},
]


# ---------------------------------------------------------------------------
# Part A: within-visit replicate precision
# ---------------------------------------------------------------------------

def part_a_replicate_precision():
    """
    Within-visit repeatability of the volunteer kits, combined across test ranges.

    Reports agreement in mg/L (the units Joey asked for on 2026-08-28, annotation
    11) and in kit steps, where one step is the smallest non-zero difference the
    kit can express. The step is measured from the data rather than hard-coded so
    it cannot drift out of date: for chloride it recovers 5 mg/L on the low kit
    and 20 on the high one.

    Returns {parameter: {stats..., "_raw_cv": Series}}.
    """
    df = pd.read_csv(DATA_DIR / "raw" / "arcgis_volunteer_all_params.csv", low_memory=False)

    results = {}
    for param, (range_field, specs) in RANGE_REPLICATES.items():
        vmin, vmax = VALID_RANGES[param]

        frames = []
        for label, c1, c2 in specs:
            if c1 not in df.columns or c2 not in df.columns:
                continue
            a = pd.to_numeric(df[c1], errors="coerce")
            b = pd.to_numeric(df[c2], errors="coerce")
            if range_field is not None and range_field in df.columns:
                sel = df[range_field] == label
                a, b = a.where(sel), b.where(sel)
            ok = a.between(vmin, vmax) & b.between(vmin, vmax)
            sub = pd.DataFrame({"r1": a[ok], "r2": b[ok]})
            sub["Range"] = label
            frames.append(sub)

        if not frames:
            print(f"  {param}: no replicate columns found, skipping.")
            continue

        rep = pd.concat(frames, ignore_index=False)
        if rep.empty:
            print(f"  {param}: no visits with two valid readings, skipping.")
            continue

        rep["mean"] = rep[["r1", "r2"]].mean(axis=1)
        rep["absdiff"] = (rep["r1"] - rep["r2"]).abs()

        # Kit resolution, measured per range as the MODAL non-zero difference
        # between paired readings. The modal difference recovers the documented
        # resolution of every kit (chloride 5 and 20 mg/L, DO 1 and 0.2, the OP
        # wheel 0.007 = Kim Shaw's 0.120 mg/L at 18 wheel units, pH 0.1), where
        # the smallest observed difference instead picks up rounding artefacts.
        # Nitrate is the exception: the strip scale is non-uniform (0, 0.5, 1, 2,
        # 5, 10, 20), so a single step size is not well defined for it and the
        # step figures should be read as indicative only.
        steps = {}
        for label, grp in rep.groupby("Range"):
            nz = grp["absdiff"][grp["absdiff"] > 0].round(6)
            steps[label] = nz.mode().iloc[0] if len(nz) else np.nan
        rep["step"] = rep["Range"].map(steps)
        rep["diff_steps"] = rep["absdiff"] / rep["step"]

        n_visits = len(rep)
        pct_exact = (rep["absdiff"] == 0).mean() * 100
        pct_within1 = (rep["diff_steps"] <= 1).mean() * 100
        mean_abs = rep["absdiff"].mean()

        cv = ((rep[["r1", "r2"]].std(axis=1, ddof=1) / rep["mean"]) * 100).replace(
            [np.inf, -np.inf], np.nan).dropna()

        per_range = ", ".join(
            f"{lab} n={int((rep['Range'] == lab).sum())} step={steps[lab]:g}"
            for lab in steps if (rep["Range"] == lab).any())

        results[param] = {
            "N_visits": n_visits,
            "Pct_exact_%": round(pct_exact, 1),
            "Pct_within_1step_%": round(pct_within1, 1),
            "Mean_abs_diff_mgL": round(mean_abs, 4),
            "Median_abs_diff_mgL": round(rep["absdiff"].median(), 4),
            "Mean_abs_diff_steps": round(rep["diff_steps"].mean(), 3),
            "Median_CV_%": round(cv.median(), 2) if len(cv) else np.nan,
            "Q1_CV_%": round(cv.quantile(0.25), 2) if len(cv) else np.nan,
            "Q3_CV_%": round(cv.quantile(0.75), 2) if len(cv) else np.nan,
            "Mean_CV_%": round(cv.mean(), 2) if len(cv) else np.nan,
            "Ranges": per_range,
            "_raw_cv": cv,
        }
        print(f"  {param}: N={n_visits}, exact={pct_exact:.1f}%, within 1 step={pct_within1:.1f}%, "
              f"mean|diff|={mean_abs:.4f} ({rep['diff_steps'].mean():.2f} steps)")
        print(f"      {per_range}")

    return results


# ---------------------------------------------------------------------------
# Part B: temporal field precision — volunteer vs professional
# ---------------------------------------------------------------------------

def load_rotating_basin_orgs():
    with open(PROJECT_ROOT / "config" / "config.yaml") as f:
        config = yaml.safe_load(f)
    return set(config.get("organizations", {}).get("rotating_basin", []))


def load_vol_field(param):
    """Load volunteer field data for one parameter (same logic as statewide_lme.py)."""
    df = pd.read_csv(DATA_DIR / "raw" / "arcgis_volunteer_all_params.csv", low_memory=False)
    df["day"] = pd.to_datetime(df["day"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")

    field_col_map = {
        "Chloride": "Chloride_Low1_Final",
        "DO":       "DO_High1_Final",
        "pH":       lambda d: (pd.to_numeric(d["pH1"], errors="coerce") +
                               pd.to_numeric(d["pH2"], errors="coerce")) / 2,
        "Nitrate":  lambda d: (pd.to_numeric(d["nitratetest1"], errors="coerce") +
                               pd.to_numeric(d["nitratetest2"], errors="coerce")) / 2,
        "OP":       "orthotest1",
    }

    vmin, vmax = VALID_RANGES[param]
    src = field_col_map[param]
    if callable(src):
        df["_val"] = src(df)
    else:
        df["_val"] = pd.to_numeric(df[src], errors="coerce")

    df = df.dropna(subset=["_val", "day", "lon", "lat"])
    df = df[df["_val"].between(vmin, vmax)].copy()
    df = df.rename(columns={"WBIDName": "Site", "day": "Date", "lon": "Longitude"})
    df["Value"] = df["_val"]
    df["Year"] = df["Date"].dt.year
    df["Source"] = "Volunteer"
    return df[["Site", "Date", "Value", "Longitude", "Year", "Source"]].copy()


def load_pro_field(param, pro_orgs):
    """Load Rotating Basin professional field data for one parameter."""
    path = DATA_DIR / PRO_FILE[param]
    if not path.exists():
        return None

    df = pd.read_csv(path, low_memory=False)

    if "ActivityLocation/LatitudeMeasure" in df.columns:
        df = df.rename(columns={
            "ActivityLocation/LatitudeMeasure": "LatitudeMeasure",
            "ActivityLocation/LongitudeMeasure": "LongitudeMeasure",
        })

    df["ActivityStartDate"] = pd.to_datetime(df["ActivityStartDate"], errors="coerce")
    df["ResultMeasureValue"] = pd.to_numeric(df["ResultMeasureValue"], errors="coerce")
    df["LongitudeMeasure"] = pd.to_numeric(df["LongitudeMeasure"], errors="coerce")

    if pro_orgs and "OrganizationIdentifier" in df.columns:
        df = df[df["OrganizationIdentifier"].isin(pro_orgs)].copy()

    characteristic = PRO_CHARACTERISTIC[param]
    if "CharacteristicName" in df.columns:
        df = df[df["CharacteristicName"] == characteristic].copy()

    vmin, vmax = VALID_RANGES[param]
    df = df.dropna(subset=["ResultMeasureValue", "ActivityStartDate", "LongitudeMeasure"])
    df = df[df["ResultMeasureValue"].between(vmin, vmax)].copy()

    df = df.rename(columns={
        "MonitoringLocationIdentifier": "Site",
        "ActivityStartDate": "Date",
        "ResultMeasureValue": "Value",
        "LongitudeMeasure": "Longitude",
    })
    df["Year"] = df["Date"].dt.year
    df["Source"] = "Professional"
    return df[["Site", "Date", "Value", "Longitude", "Year", "Source"]].copy()


def apply_truncation(vol, pro):
    """Same truncation as statewide_lme.py: temporal + longitudinal."""
    vol_years = set(vol["Year"].unique())
    pro_years = set(pro["Year"].unique())
    overlap = sorted(vol_years & pro_years)
    if not overlap:
        return None, None
    start, end = overlap[0], overlap[-1]
    vol = vol[vol["Year"].between(start, end)].copy()
    pro = pro[pro["Year"].between(start, end)].copy()

    lon_min = vol["Longitude"].min()
    lon_max = vol["Longitude"].max()
    pro = pro[pro["Longitude"].between(lon_min, lon_max)].copy()
    return vol, pro


def compute_temporal_cv(df, min_visits=3):
    """
    Per site, compute CV = SD/mean × 100 across all visits.
    Only sites with ≥min_visits non-null values are included.
    """
    rows = []
    for site, grp in df.groupby("Site"):
        vals = grp["Value"].dropna()
        if len(vals) < min_visits or vals.mean() == 0:
            continue
        cv = vals.std(ddof=1) / vals.mean() * 100
        rows.append({"Site": site, "N_visits": len(vals), "CV": cv})
    return pd.DataFrame(rows)


def bootstrap_subsampled_median(cv_series, n_sample, n_boot=1000, seed=42):
    """
    Bootstrap median of professional CV when subsampled to n_sample sites.

    Joey's July 23 review flagged that comparing unequal N inflates apparent
    precision for the larger group. This addresses that concern: draw n_sample
    sites from the professional pool 1000×, compute median each time, report
    the distribution of those medians.

    Returns (boot_median, boot_ci_lo, boot_ci_hi, all_boot_medians).
    """
    rng = np.random.default_rng(seed)
    arr = cv_series.values
    boot_medians = np.array([
        np.median(rng.choice(arr, size=n_sample, replace=False))
        for _ in range(n_boot)
    ])
    return (
        float(np.median(boot_medians)),
        float(np.percentile(boot_medians, 2.5)),
        float(np.percentile(boot_medians, 97.5)),
        boot_medians,
    )


def part_b_temporal_precision(seed=42, n_boot=1000):
    """
    Compare temporal CV between volunteer and professional per parameter.

    Professional sites are subsampled to match volunteer N (1000 bootstrap draws)
    to address Joey's July 23 critique that unequal sample sizes inflate apparent
    precision differences.

    Returns dict of {param: summary_dict}.
    """
    pro_orgs = load_rotating_basin_orgs()
    results = {}

    params = ["Chloride", "DO", "pH", "Nitrate", "OP"]
    for param in params:
        print(f"\n  {param}:")
        try:
            vol = load_vol_field(param)
        except Exception as e:
            print(f"    Volunteer load failed: {e}")
            continue

        pro = load_pro_field(param, pro_orgs)
        if pro is None or len(pro) == 0:
            print(f"    Professional data not available, skipping.")
            continue

        vol_t, pro_t = apply_truncation(vol, pro)
        if vol_t is None:
            print(f"    No temporal overlap, skipping.")
            continue

        print(f"    Vol: {len(vol_t):,} records, {vol_t['Site'].nunique()} sites")
        print(f"    Pro: {len(pro_t):,} records, {pro_t['Site'].nunique()} sites")

        cv_vol = compute_temporal_cv(vol_t, min_visits=3)
        cv_pro = compute_temporal_cv(pro_t, min_visits=3)

        if len(cv_vol) == 0 or len(cv_pro) == 0:
            print(f"    Insufficient sites with ≥3 visits for comparison.")
            continue

        n_vol_sites = len(cv_vol)
        n_pro_sites = len(cv_pro)
        print(f"    Sites with ≥3 visits: vol={n_vol_sites}, pro={n_pro_sites}")

        # Full comparison (unequal N — reported for context)
        stat_full, pval_full = stats.mannwhitneyu(
            cv_vol["CV"], cv_pro["CV"], alternative="two-sided"
        )

        # Subsampled professional: bootstrap to match volunteer N
        if n_pro_sites > n_vol_sites:
            boot_med, boot_lo, boot_hi, boot_arr = bootstrap_subsampled_median(
                cv_pro["CV"], n_sample=n_vol_sites, n_boot=n_boot, seed=seed
            )
            # For the MW test on the subsampled comparison, use the single
            # draw at the median bootstrap iteration as representative
            rng = np.random.default_rng(seed)
            pro_sub_idx = rng.choice(len(cv_pro), size=n_vol_sites, replace=False)
            cv_pro_sub = cv_pro["CV"].iloc[pro_sub_idx]
            stat_sub, pval_sub = stats.mannwhitneyu(
                cv_vol["CV"], cv_pro_sub, alternative="two-sided"
            )
            print(f"    Pro subsampled ({n_vol_sites} sites, {n_boot} bootstraps):")
            print(f"      Median of boot medians: {boot_med:.1f}% "
                  f"[{boot_lo:.1f}–{boot_hi:.1f}% 95% CI]")
            print(f"      MW p (single subsample draw): {pval_sub:.4f}")
        else:
            boot_med = cv_pro["CV"].median()
            boot_lo = cv_pro["CV"].quantile(0.025)
            boot_hi = cv_pro["CV"].quantile(0.975)
            boot_arr = None
            pval_sub = pval_full
            cv_pro_sub = cv_pro["CV"]

        def summarize_cv(cv_series):
            return {
                "N_sites": len(cv_series),
                "Median_CV": round(float(cv_series.median()), 2),
                "Q1": round(float(cv_series.quantile(0.25)), 2),
                "Q3": round(float(cv_series.quantile(0.75)), 2),
                "Mean_CV": round(float(cv_series.mean()), 2),
            }

        results[param] = {
            "Volunteer": summarize_cv(cv_vol["CV"]),
            "Professional_full": summarize_cv(cv_pro["CV"]),
            "Professional_subsampled": {
                "N_sites": n_vol_sites,
                "Boot_median_CV": round(boot_med, 2),
                "Boot_CI_lo": round(boot_lo, 2),
                "Boot_CI_hi": round(boot_hi, 2),
            },
            "MW_p_full": round(pval_full, 4),
            "MW_p_subsampled": round(pval_sub, 4),
            "_cv_vol": cv_vol["CV"],
            "_cv_pro": cv_pro["CV"],
            "_cv_pro_sub": cv_pro_sub,
        }

        v = results[param]["Volunteer"]
        pf = results[param]["Professional_full"]
        print(f"    Vol median CV:  {v['Median_CV']:.1f}% "
              f"[IQR {v['Q1']:.1f}–{v['Q3']:.1f}%]")
        print(f"    Pro median CV (full, N={pf['N_sites']}): "
              f"{pf['Median_CV']:.1f}% [IQR {pf['Q1']:.1f}–{pf['Q3']:.1f}%]  "
              f"p={pval_full:.4f}")
        print(f"    Pro median CV (subsampled to N={n_vol_sites}): "
              f"{boot_med:.1f}% [{boot_lo:.1f}–{boot_hi:.1f}%]  "
              f"p={pval_sub:.4f}")

    return results


# ---------------------------------------------------------------------------
# Part D: professional test precision vs within-stream variability
#
# Joey Dyer, 2026-08-28 annotation 10: "In the data, replicate samples test
# within stream variability, and duplicates test the variability of the test.
# Each source of variability is interesting, but they need to be distinguished.
# With the BT data you are focused on the variability of the test."
#
# The Rotating Basin QA file he sent on 2026-08-21 carries that decomposition
# directly: 550 SAMPLEIDs, each with a Routine Sample, a Field Duplicate (the
# same sample analysed twice, so test variability alone), a Field Replicate (a
# second sample from the stream, so test + within-stream variability) and a
# Field Blank (deionised water, so a known concentration of zero).
#
# Routine-vs-Duplicate is therefore the like-for-like comparison against the
# volunteer within-visit pairs in Part A. Routine-vs-Replicate is not, and the
# difference between the two isolates the within-stream component Joey says has
# to be separated before the volunteer kit can be called less precise.
# ---------------------------------------------------------------------------

RB_QA_FILE = DATA_DIR / "raw" / "qa_rotating_basin_4.4-3.5.xlsx"

# Rotating Basin column name -> our parameter key.
RB_PARAM_COLS = {
    "Chloride": "Chloride",
    "DO": "DO",
    "pH": "pH",
    "Nitrate": "Nitrate",
    "Ortho Phosphorus, Total": "OP",
}


def part_d_professional_precision():
    """
    Decompose professional precision into test variability (duplicates) and
    test + within-stream variability (replicates), and report blank recovery.

    Returns {parameter: {...}}.
    """
    if not RB_QA_FILE.exists():
        print(f"  {RB_QA_FILE.name} not found, skipping Part D.")
        return {}

    qa = pd.read_excel(RB_QA_FILE)
    needed = {"SAMPLEID", "Type"}
    if not needed.issubset(qa.columns):
        print(f"  {RB_QA_FILE.name} missing {needed - set(qa.columns)}, skipping Part D.")
        return {}

    results = {}
    for rb_col, param in RB_PARAM_COLS.items():
        if rb_col not in qa.columns:
            continue
        vmin, vmax = VALID_RANGES[param]
        piv = qa.pivot_table(index="SAMPLEID", columns="Type",
                             values=rb_col, aggfunc="first")

        entry = {"Parameter": param}
        for kind, key in [("Field Duplicate", "dup"), ("Field Replicate", "rep")]:
            if kind not in piv.columns or "Routine Sample" not in piv.columns:
                entry[f"N_{key}"] = 0
                entry[f"MAD_{key}"] = np.nan
                entry[f"Median_{key}"] = np.nan
                continue
            pair = piv[["Routine Sample", kind]].dropna()
            pair = pair[pair["Routine Sample"].between(vmin, vmax)
                        & pair[kind].between(vmin, vmax)]
            diff = (pair[kind] - pair["Routine Sample"]).abs()
            entry[f"N_{key}"] = len(diff)
            entry[f"MAD_{key}"] = round(diff.mean(), 4) if len(diff) else np.nan
            entry[f"Median_{key}"] = round(diff.median(), 4) if len(diff) else np.nan

        # Within-stream component: how much replicates add over duplicates.
        if entry["N_dup"] and entry["N_rep"]:
            entry["Stream_component_MAD"] = round(entry["MAD_rep"] - entry["MAD_dup"], 4)
            entry["Rep_over_dup_ratio"] = (round(entry["MAD_rep"] / entry["MAD_dup"], 2)
                                           if entry["MAD_dup"] else np.nan)
        else:
            entry["Stream_component_MAD"] = np.nan
            entry["Rep_over_dup_ratio"] = np.nan

        # Field blanks: known concentration zero, so this is an accuracy check.
        if "Field Blank" in piv.columns:
            blank = piv["Field Blank"].dropna()
            entry["N_blank"] = len(blank)
            entry["Blank_median"] = round(blank.median(), 4) if len(blank) else np.nan
            entry["Blank_max"] = round(blank.max(), 4) if len(blank) else np.nan
        else:
            entry["N_blank"] = 0
            entry["Blank_median"] = np.nan
            entry["Blank_max"] = np.nan

        results[param] = entry
        print(f"  {param}: duplicate n={entry['N_dup']} MAD={entry['MAD_dup']} | "
              f"replicate n={entry['N_rep']} MAD={entry['MAD_rep']} | "
              f"ratio={entry['Rep_over_dup_ratio']} | blanks n={entry['N_blank']} "
              f"median={entry['Blank_median']}")

    return results


# ---------------------------------------------------------------------------
# Part C: indoor QA precision (inter-volunteer SD from Kim's data)
# ---------------------------------------------------------------------------

def part_c_qa_precision():
    """
    Extract within-session SD and CV from Kim's indoor QA data.
    Each session has N volunteers reading the same known standard;
    SD of those readings = inter-volunteer precision.
    """
    xl = pd.ExcelFile(DATA_DIR / "raw" / "kim_qa_results.xlsx")
    rows = []
    for meta in SESSION_META:
        if meta["exclude"]:
            continue
        df = xl.parse(meta["sheet"])
        col = meta["col"]
        if col not in df.columns:
            matches = [c for c in df.columns if col.lower() in c.lower()]
            if not matches:
                continue
            col = matches[0]
        vals = pd.to_numeric(df[col], errors="coerce").dropna()
        vals = vals[vals > 0]
        if len(vals) < 2:
            continue
        known = meta["known"]
        sd = vals.std(ddof=1)
        cv = sd / vals.mean() * 100
        rows.append({
            "Session": meta["sheet"],
            "Parameter": meta["param"],
            "N": len(vals),
            "Known_std": known,
            "Mean_reading": round(vals.mean(), 4),
            "SD": round(sd, 4),
            "CV_%": round(cv, 2),
        })

    df_qa = pd.DataFrame(rows)
    # Summarize per parameter
    summary = df_qa.groupby("Parameter").agg(
        Sessions=("Session", "count"),
        N_total=("N", "sum"),
        Median_CV=("CV_%", "median"),
        Mean_CV=("CV_%", "mean"),
        SD_CV=("CV_%", "std"),
    ).round(2)
    return df_qa, summary


# ---------------------------------------------------------------------------
# Output: plot + report
# ---------------------------------------------------------------------------

def plot_temporal_cv(part_b):
    """
    Box plots of temporal CV: volunteer vs professional (full) vs professional
    (subsampled to volunteer N). Three boxes per parameter shows the comparison
    holds after equalizing sample size.
    """
    params = [p for p in part_b if "_cv_vol" in part_b[p]]
    if not params:
        return

    n = len(params)
    fig, axes = plt.subplots(1, n, figsize=(4 * n, 5), sharey=False)
    if n == 1:
        axes = [axes]

    fig.suptitle(
        "Temporal Field Precision: CV per Site (≥3 visits)\n"
        "Professional shown at full N and subsampled to volunteer N",
        fontsize=11, y=1.03,
    )

    for ax, param in zip(axes, params):
        cv_v   = part_b[param]["_cv_vol"].dropna()
        cv_p   = part_b[param]["_cv_pro"].dropna()
        cv_ps  = part_b[param]["_cv_pro_sub"].dropna()

        bp = ax.boxplot(
            [cv_v, cv_p, cv_ps],
            tick_labels=["Vol", "Pro\n(full)", "Pro\n(sub)"],
            patch_artist=True,
            medianprops=dict(color="black", linewidth=1.5),
            flierprops=dict(marker="o", markersize=2, alpha=0.3),
            widths=0.5,
        )
        colors = ["#7DB8C8", "#C89A7D", "#D4B896"]
        for box, color in zip(bp["boxes"], colors):
            box.set_facecolor(color)

        ax.set_title(param, fontsize=10, fontweight="bold")
        ax.set_ylabel("CV (%)")

        pf = part_b[param]["MW_p_full"]
        ps = part_b[param]["MW_p_subsampled"]
        sig_f = "***" if pf < 0.001 else ("**" if pf < 0.01 else ("*" if pf < 0.05 else "ns"))
        sig_s = "***" if ps < 0.001 else ("**" if ps < 0.01 else ("*" if ps < 0.05 else "ns"))
        ax.text(0.5, 0.97,
                f"full p={pf:.3f}{sig_f}\nsub p={ps:.3f}{sig_s}",
                ha="center", va="top", transform=ax.transAxes,
                fontsize=8, color="#333")

    plt.tight_layout()
    path = OUT_DIR / "temporal_cv_comparison.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


def write_report(part_a, part_b, part_c_detail, part_c_summary, part_d=None):
    path = OUT_DIR / "precision_report.txt"
    with open(path, "w") as f:
        f.write("OBJECTIVE 2: VOLUNTEER KIT PRECISION vs PROFESSIONAL FIELD PRECISION\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")

        f.write("=" * 70 + "\n")
        f.write("PART A: Within-Visit Replicate Precision (Volunteer Kits)\n")
        f.write("=" * 70 + "\n")
        f.write("Agreement statistics from within-visit replicate readings (volunteer kits).\n")
        f.write("All five parameters are included. Readings are taken from the per-range\n")
        f.write("*_Final columns and combined on each parameter's *_Range flag, so visits\n")
        f.write("run on a second test kit are not dropped. OP uses orthotest3/5 (their mg/L\n")
        f.write("equivalents), per R. Bond's 2026-08-24 correction that the orthophosphate\n")
        f.write("test is run twice like the others and orthotest1 is the background blank.\n")
        f.write("One kit step is the modal non-zero difference between paired readings.\n\n")
        for param, r in part_a.items():
            f.write(f"  {param} ({r['N_visits']} visits):\n")
            f.write(f"    Exact agreement: {r['Pct_exact_%']:.1f}%\n")
            f.write(f"    Within 1 kit step: {r['Pct_within_1step_%']:.1f}%\n")
            unit = "pH units" if param == "pH" else "mg/L"
            f.write(f"    Mean abs diff: {r['Mean_abs_diff_mgL']:.4f} {unit} "
                    f"({r['Mean_abs_diff_steps']:.2f} kit steps)\n")
            f.write(f"    Ranges combined: {r['Ranges']}\n")
            f.write(f"    Median CV (non-zero readings only): {r['Median_CV_%']:.1f}%  "
                    f"[Q1={r['Q1_CV_%']:.1f}%, Q3={r['Q3_CV_%']:.1f}%]\n")
        f.write("\n")

        f.write("=" * 70 + "\n")
        f.write("PART B: Temporal Field Precision — Volunteer vs Professional\n")
        f.write("=" * 70 + "\n")
        f.write("CV = SD(all visits) / mean(all visits) × 100 per site.\n")
        f.write("Sites with ≥3 visits only. Same truncation as GLMM.\n")
        f.write("Professional subsampled to volunteer N (1000 bootstrap draws) per\n")
        f.write("Joey's July 23 critique: unequal N inflates apparent precision.\n")
        f.write("Test: Mann-Whitney U (two-sided).\n\n")

        for param, r in part_b.items():
            if "_cv_vol" not in r:
                continue
            v  = r["Volunteer"]
            pf = r["Professional_full"]
            ps = r["Professional_subsampled"]
            f.write(f"  {param}:\n")
            f.write(f"    Volunteer       (N={v['N_sites']} sites): "
                    f"median CV {v['Median_CV']:.1f}% [IQR {v['Q1']:.1f}–{v['Q3']:.1f}%]\n")
            f.write(f"    Professional    (N={pf['N_sites']} sites, full): "
                    f"median CV {pf['Median_CV']:.1f}% [IQR {pf['Q1']:.1f}–{pf['Q3']:.1f}%]  "
                    f"MW p={r['MW_p_full']:.4f}\n")
            f.write(f"    Pro subsampled  (N={ps['N_sites']} sites, boot median): "
                    f"{ps['Boot_median_CV']:.1f}% [95% CI {ps['Boot_CI_lo']:.1f}–{ps['Boot_CI_hi']:.1f}%]  "
                    f"MW p={r['MW_p_subsampled']:.4f}\n\n")

        f.write("=" * 70 + "\n")
        f.write("PART C: Indoor QA Precision (inter-volunteer, Kim's data 2016–2026)\n")
        f.write("=" * 70 + "\n")
        f.write("SD and CV of N volunteers reading the same known standard per session.\n\n")
        f.write("Summary by parameter:\n")
        f.write(part_c_summary.to_string())
        f.write("\n\nBy session:\n")
        f.write(part_c_detail.to_string(index=False))
        f.write("\n")

        if part_d:
            f.write("\n" + "=" * 70 + "\n")
            f.write("PART D: Professional Test Precision vs Within-Stream Variability\n")
            f.write("=" * 70 + "\n")
            f.write("Rotating Basin QA file (J. Dyer, 2026-08-21): 550 SAMPLEIDs, each with\n")
            f.write("a Routine Sample, a Field Duplicate (same sample analysed twice, so test\n")
            f.write("variability alone), a Field Replicate (second sample from the stream, so\n")
            f.write("test + within-stream variability) and a Field Blank (known zero).\n")
            f.write("Per J. Dyer's 2026-08-28 annotation 10, Routine-vs-Duplicate is the\n")
            f.write("like-for-like contrast against the volunteer within-visit pairs above.\n\n")
            f.write(pd.DataFrame(part_d).T.to_string())
            f.write("\n\nObjective 2 headline, like-for-like test precision:\n")
            rows = []
            for prm, a in part_a.items():
                d = part_d.get(prm, {})
                ratio = np.nan
                if d.get("N_dup", 0) >= 30 and d.get("MAD_dup"):
                    ratio = round(a["Mean_abs_diff_mgL"] / d["MAD_dup"], 2)
                rows.append({"Parameter": prm,
                             "Vol_MAD": a["Mean_abs_diff_mgL"],
                             "Pro_test_MAD": d.get("MAD_dup", np.nan),
                             "Pro_test+stream_MAD": d.get("MAD_rep", np.nan),
                             "Vol_over_pro_test": ratio,
                             "Pro_N_dup": d.get("N_dup", 0)})
            f.write(pd.DataFrame(rows).to_string(index=False))
            f.write("\n\nDO and pH carry 1 and 0 Field Duplicates respectively, so no\n")
            f.write("like-for-like test-precision contrast is possible for the two\n")
            f.write("meter-read parameters. This mirrors the Objective 1 gap, where DO\n")
            f.write("also has no known-standard QA record.\n")
    print(f"  Saved: {path}")
    return path


def main():
    print("OBJECTIVE 2: PRECISION ANALYSIS")
    print("=" * 60)

    print("\n--- Part A: Within-visit replicate precision ---")
    part_a = part_a_replicate_precision()

    # Save Part A summary
    df_a = pd.DataFrame({p: {k: v for k, v in r.items() if not k.startswith("_")}
                          for p, r in part_a.items()}).T
    df_a.to_csv(OUT_DIR / "precision_summary_partA.csv")

    print("\n--- Part B: Temporal field precision (vol vs professional) ---")
    part_b = part_b_temporal_precision()

    # Save Part B summary
    b_rows = []
    for param, r in part_b.items():
        if "_cv_vol" not in r:
            continue
        b_rows.append({
            "Parameter": param,
            "Vol_N_sites":        r["Volunteer"]["N_sites"],
            "Vol_Median_CV":      r["Volunteer"]["Median_CV"],
            "Vol_Q1":             r["Volunteer"]["Q1"],
            "Vol_Q3":             r["Volunteer"]["Q3"],
            "Pro_N_full":         r["Professional_full"]["N_sites"],
            "Pro_Median_CV_full": r["Professional_full"]["Median_CV"],
            "Pro_Q1_full":        r["Professional_full"]["Q1"],
            "Pro_Q3_full":        r["Professional_full"]["Q3"],
            "Pro_Boot_median":    r["Professional_subsampled"]["Boot_median_CV"],
            "Pro_Boot_CI_lo":     r["Professional_subsampled"]["Boot_CI_lo"],
            "Pro_Boot_CI_hi":     r["Professional_subsampled"]["Boot_CI_hi"],
            "MW_p_full":          r["MW_p_full"],
            "MW_p_subsampled":    r["MW_p_subsampled"],
        })
    if b_rows:
        pd.DataFrame(b_rows).to_csv(OUT_DIR / "precision_summary_partB.csv", index=False)
        plot_temporal_cv(part_b)

    print("\n--- Part C: Indoor QA precision ---")
    part_c_detail, part_c_summary = part_c_qa_precision()
    print(part_c_summary.to_string())

    print("\n--- Part D: Professional test vs within-stream precision ---")
    part_d = part_d_professional_precision()
    if part_d:
        part_d_df = pd.DataFrame(part_d).T
        part_d_df.to_csv(OUT_DIR / "precision_summary_partD.csv")
        print(part_d_df.to_string())

        # Objective 2 headline: volunteer test precision against the
        # professional test-only precision (duplicates), which is the
        # like-for-like contrast per Joey's 2026-08-28 annotation 10.
        rows = []
        for param, a in part_a.items():
            d = part_d.get(param, {})
            rows.append({
                "Parameter": param,
                "Vol_MAD_mgL": a["Mean_abs_diff_mgL"],
                "Pro_test_MAD_mgL": d.get("MAD_dup", np.nan),
                "Pro_test+stream_MAD_mgL": d.get("MAD_rep", np.nan),
                "Vol_over_pro_test": (round(a["Mean_abs_diff_mgL"] / d["MAD_dup"], 2)
                                      if d.get("MAD_dup") not in (None, 0)
                                      and not pd.isna(d.get("MAD_dup", np.nan))
                                      and d.get("N_dup", 0) >= 30 else np.nan),
                "Pro_N_dup": d.get("N_dup", 0),
            })
        head = pd.DataFrame(rows)
        head.to_csv(OUT_DIR / "precision_headline_vol_vs_pro.csv", index=False)
        print("\n  Objective 2 headline (like-for-like test precision):")
        print(head.to_string(index=False))

    print("\n--- Writing report ---")
    write_report(part_a, part_b, part_c_detail, part_c_summary, part_d)

    print("\nObjective 2 complete.")


if __name__ == "__main__":
    main()
