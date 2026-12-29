#!/usr/bin/env python3
"""
Statewide LME Analysis - Joey Dyer Redesign (August 2026)
==========================================================
Implements the redesigned statistical framework per Joey's August 11 instructions:

  Research question: Does citizen-scientist collected data have the accuracy
  and precision to be used in conjunction with professionally collected data
  in a landscape-scale study?

  Objective 2: Determine and compare the precision of volunteer and
               professionally measured water chemistry data.
  Objective 3: Identify any biases between volunteer and professionally
               collected data.

Key design changes from phase2_lme_analysis.py:
  - Data pulled from ArcGIS FeatureServer (volunteer) and WQP (professional),
    NOT from Joey's north-central QA window
  - No geographic filter - statewide coverage
  - Temporal truncation: intersection of years where both networks have data
  - Longitudinal truncation: professional trimmed to volunteer lon range
  - Year random effect added: (1|Site) + (1|Year)
  - StreamStage linear fixed effect added where available
  - Subsampling direction reversed: professional data subsampled DOWN to
    match volunteer N (not volunteer down to professional)
  - Multi-parameter: script runs per-parameter; chloride is the prototype

Inputs:
  data/raw/arcgis_volunteer_all_params.csv     (Blue Thumb, ArcGIS)
  data/processed/professional_chloride.csv     (WQP statewide)
  [future] data/raw/oklahoma_ph.csv            (WQP statewide, pending download)
  [future] data/raw/oklahoma_dissolved_oxygen_do.csv
  [future] data/raw/oklahoma_nitrate.csv
  [future] data/raw/oklahoma_phosphorus.csv

Output:
  data/outputs/statewide_lme/{parameter}/
"""

import warnings
warnings.filterwarnings("ignore", category=FutureWarning)

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from scipy import stats
import statsmodels.formula.api as smf
from datetime import datetime
import argparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

# ---------------------------------------------------------------------------
# Parameter configuration
# Maps parameter name → volunteer field, professional WQP characteristic name,
# units, and expected value range for basic sanity filtering.
# ---------------------------------------------------------------------------
# Degrees of freedom for the natural-spline longitude control. 5 was chosen
# against 1 (linear), 2 and 3: the estimate stabilises by 3 and is flat from
# there (chloride +0.390 linear, +0.309 quadratic, +0.301 cubic, +0.293 spline).
LONGITUDE_SPLINE_DF = 5

PARAM_CONFIG = {
    "chloride": {
        "label": "Chloride",
        "units": "mg/L",
        "vol_field": "Chloride_Low1_Final",
        # Volunteers switch kits by concentration; each kit writes its own
        # field. Reading only the low-range field dropped 545 visits, all at
        # the high end, and capped volunteer chloride at 180 mg/L when the
        # high-range kit reaches 1,440. See vol_range_fields.
        "vol_range_field": "Chloride_Range",
        "vol_range_fields": [
            ("Low Range", "Chloride_Low1_Final"),
            ("High Range", "Chloride_High1_Final"),
        ],
        "pro_characteristic": "Chloride",
        "pro_file": "raw/oklahoma_chloride.csv",
        "valid_min": 1,
        "valid_max": 2000,
        "log_transform": True,
    },
    "do": {
        "label": "Dissolved Oxygen",
        "units": "mg/L",
        "vol_field": "DO_High1_Final",
        # 96 low-range visits were dropped by reading only the high-range field.
        "vol_range_field": "DO_Range",
        "vol_range_fields": [
            ("High Range", "DO_High1_Final"),
            ("Low Range", "DO_Low1_Final"),
        ],
        "pro_characteristic": "Dissolved oxygen (DO)",
        "pro_file": "raw/oklahoma_dissolved_oxygen_do.csv",
        "valid_min": 0,
        "valid_max": 25,
        "log_transform": False,
        # Volunteer ArcGIS stores sampling time in the 'time' column (HH:MM).
        # Rotating Basin WQP records have ActivityStartTime/Time 100% populated.
        # TimeSin + TimeCos control for diurnal DO fluctuation in the model.
        "time_covariates": True,
        # Water temperature (°C) from volunteer WaterTemp1 (ArcGIS) and
        # professional "Temperature, Water" (QA file). Joey Dyer (Aug 28 2026):
        # underground drain pipes in urban areas lower temperature and raise DO.
        "temp_covariate": True,
    },
    "ph": {
        "label": "pH",
        "units": "pH units",
        "vol_field": "pH1",       # use first reading; average with pH2 in prep
        "pro_characteristic": "pH",
        "pro_file": "raw/oklahoma_ph.csv",
        "valid_min": 4,
        "valid_max": 12,
        "log_transform": False,
    },
    "nitrate": {
        "label": "Nitrate",
        "units": "mg/L as N",
        "vol_field": "nitratetest1",  # first reading; average with nitratetest2 in prep
        "pro_characteristic": "Nitrate",
        "pro_file": "raw/oklahoma_nitrate.csv",
        "valid_min": 0,
        "valid_max": 100,
        "log_transform": True,
        # DETECTION FLOOR - applied to BOTH observer groups.
        #
        # The volunteer nitrate strip reads in 0.5 mg/L steps and records 0
        # below its resolution: 55.4% of raw volunteer nitrate readings are
        # zero. The log transform drops every one of those. Rotating Basin
        # instruments resolve to 0.02 mg/L, and 51% of professional readings
        # fall below 0.5, so they survive.
        #
        # Without a common floor the model therefore compares volunteer
        # DETECTIONS ONLY against the professional full range including a low
        # half the volunteer method cannot report. That produced a spurious
        # 6.19x volunteer-high result. Imposing the volunteer method's own
        # floor on both arms gives 1.29x; at a 1.0 floor the effect is absent
        # (0.93x, p=0.25).
        #
        # Both speciations are "as N": the professional WQP records carry
        # MethodSpeciationName "as N", and Kim's QA standards are prepared in
        # mg/L N. This is a resolution artifact, not a NO3 vs NO3-N mismatch.
        #
        # The difference in detection rate is itself a real finding about the
        # method and is reported separately rather than folded into the bias.
        "detection_floor": 0.5,
    },
    "phosphorus": {
        "label": "Phosphorus (Orthophosphate)",
        "units": "mg/L as P",
        "vol_field": "Orthophosphate_Low1_Final",
        # Three kits, not two. 165 mid/high-range visits were dropped by
        # reading only the low-range field.
        "vol_range_field": "Ortho_Range",
        "vol_range_fields": [
            ("Low Range", "Orthophosphate_Low1_Final"),
            ("Mid Range", "Orthophosphate_Mid1_Final"),
            ("High Range", "Orthophosphate_High1_Final"),
        ],
        # ANALYTE CORRECTION, September 2026.
        # This previously used WQP characteristic "Phosphorus", which for the
        # Rotating Basin is TOTAL phosphorus: 7,786 records flagged Total,
        # 12,565 with no fraction given, and no orthophosphate at all. Blue
        # Thumb measures ORTHOphosphate. Total P includes the particulate and
        # organic fractions, so it exceeds orthophosphate by definition and the
        # volunteer arm was forced low no matter how the kit performed. Medians:
        # volunteer 0.033, professional total P 0.065, professional ortho 0.031.
        # The mismatch reversed the sign of the result (-36.8% -> +27.2%) and
        # produced a spurious detection-rate gap (odds ratio 0.263; against the
        # correct analyte it is 0.926, n.s.).
        # The old unit note below was true and beside the point: both sides
        # report as P, but they were not the same analyte.
        "pro_characteristic": "Orthophosphate",
        "pro_file": "raw/oklahoma_orthophosphate.csv",
        "valid_min": 0,
        "valid_max": 10,
        "log_transform": True,
        # Units: volunteer Hach PhosVer3 kit reports mg/L as P (confirmed from Kim's
        # QA standard concentrations). WQP Orthophosphate for these organizations is
        # ascorbic acid colorimetry, SM 4500-P-F and EPA 365.1, reported as P.
    },
}


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_volunteer(param_key):
    """
    Load Blue Thumb volunteer data for a given parameter from ArcGIS pull.

    For parameters with two replicate readings (pH, nitrate), averages them.
    Returns a dataframe with columns: Site, Date, Value, Longitude, Latitude,
    StreamStage, Year, ObserverType.
    """
    cfg = PARAM_CONFIG[param_key]
    path = DATA_DIR / "raw" / "arcgis_volunteer_all_params.csv"
    df = pd.read_csv(path, low_memory=False)

    df["day"] = pd.to_datetime(df["day"], errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")

    # Resolve the measurement value, averaging replicates where applicable
    vol_field = cfg["vol_field"]
    df[vol_field] = pd.to_numeric(df[vol_field], errors="coerce")

    if param_key == "ph" and "pH2" in df.columns:
        df["pH2"] = pd.to_numeric(df["pH2"], errors="coerce")
        df["_value"] = df[["pH1", "pH2"]].mean(axis=1)
    elif param_key == "nitrate" and "nitratetest2" in df.columns:
        df["nitratetest2"] = pd.to_numeric(df["nitratetest2"], errors="coerce")
        df["_value"] = df[["nitratetest1", "nitratetest2"]].mean(axis=1)
    elif cfg.get("vol_range_fields"):
        # Combine across test kits. Volunteers switch kit when a reading leaves
        # a kit's range, and each kit writes only its own field, so taking one
        # field drops whole visits and does so non-randomly by concentration.
        rng = cfg["vol_range_field"]
        if rng not in df.columns:
            raise ValueError(
                f"{path.name} has no '{rng}' column, so volunteer {param_key} "
                f"readings from other test kits cannot be recovered and would be "
                f"silently dropped. Re-run src/extract.py to repull the layer "
                f"with the current ARCGIS_ALL_PARAM_FIELDS."
            )
        val = pd.Series(np.nan, index=df.index)
        counts = {}
        for label, fld in cfg["vol_range_fields"]:
            if fld not in df.columns:
                raise ValueError(f"{path.name} is missing kit field '{fld}'")
            v = pd.to_numeric(df[fld], errors="coerce")
            m = (df[rng] == label) & v.notna() & val.isna()
            val[m] = v[m]
            counts[label] = int(m.sum())
        df["_value"] = val
        primary = cfg["vol_range_fields"][0][1]
        n_primary = int(pd.to_numeric(df[primary], errors="coerce").notna().sum())
        print(f"  Volunteer kits combined {counts} = {int(val.notna().sum()):,} "
              f"records ({int(val.notna().sum()) - n_primary:+d} vs {primary} alone)")
    else:
        df["_value"] = df[vol_field]

    df = df.dropna(subset=["_value", "day", "lat", "lon"])
    df = df[df["_value"].between(cfg["valid_min"], cfg["valid_max"])].copy()

    df = df.rename(columns={
        "WBIDName": "Site",
        "day": "Date",
        "lon": "Longitude",
        "lat": "Latitude",
    })
    df["Value"] = df["_value"]
    df["Year"] = df["Date"].dt.year
    df["ObserverType"] = "Volunteer"

    # StreamStage: encode as numeric (0=dry/trace, 1=low, 2=normal, 3=above normal, 4=flood)
    stage_map = {
        "Dry": 0, "Trace": 0, "Low Flow": 1, "Normal": 2,
        "Above Normal": 3, "Flood": 4,
    }
    if "streamstage" in df.columns:
        df["StreamStage"] = df["streamstage"].map(stage_map)
    else:
        df["StreamStage"] = np.nan

    # Time of day: ArcGIS stores as "HH:MM" string in the 'time' column.
    if "time" in df.columns:
        def parse_hhmm(t):
            try:
                parts = str(t).strip().split(":")
                return int(parts[0]) + int(parts[1]) / 60.0
            except Exception:
                return np.nan
        df["TimeDecimalHour"] = df["time"].apply(parse_hhmm)
    else:
        df["TimeDecimalHour"] = np.nan

    # Water temperature: ArcGIS field WaterTemp1 (°C), added Aug 2026.
    # Sanity-filter to physically plausible stream temperatures; a handful of
    # volunteer records carry values below freezing or above 35 °C that are
    # almost certainly transcription errors (e.g. air temperature entered here).
    if "WaterTemp1" in df.columns:
        df["WaterTemp"] = pd.to_numeric(df["WaterTemp1"], errors="coerce")
        implausible = ~df["WaterTemp"].between(0, 35)
        n_bad = (implausible & df["WaterTemp"].notna()).sum()
        if n_bad:
            print(f"  Dropped {n_bad} implausible WaterTemp values (outside 0-35 °C).")
        df.loc[implausible, "WaterTemp"] = np.nan
    else:
        df["WaterTemp"] = np.nan

    keep = ["Site", "Date", "Value", "Longitude", "Latitude", "StreamStage",
            "Year", "ObserverType", "TimeDecimalHour", "WaterTemp"]
    return df[keep].copy()


def load_qa_covariates():
    """
    Load StreamStage and water temperature from the OCC Rotating Basin QA dataset
    (5 most recent basin cycles, delivered by Karla Spinner / Joey Dyer Aug 21 2026).

    Returns a dict keyed by (bare_wbid, date) -> {"StreamStage": float, "WaterTemp": float}.
    bare_wbid is the site ID without the org prefix for matching against WQP
    MonitoringLocationIdentifier.
    """
    qa_path = DATA_DIR / "raw" / "qa_rotating_basin_4.4-3.5.xlsx"
    if not qa_path.exists():
        return {}
    df = pd.read_excel(qa_path)
    routine = df[df["Type"] == "Routine Sample"].copy()
    routine["DateActivityStart"] = pd.to_datetime(
        routine["DateActivityStart"], errors="coerce"
    ).dt.date
    routine = routine.dropna(subset=["WBID", "DateActivityStart", "StreamStage"])
    routine["WBID"] = routine["WBID"].astype(str)

    temp_col = "Temperature, Water"
    lookup = {}
    for _, row in routine.iterrows():
        key = (row["WBID"], row["DateActivityStart"])
        lookup[key] = {
            "StreamStage": float(row["StreamStage"]),
            "WaterTemp": float(row[temp_col]) if pd.notna(row.get(temp_col)) else np.nan,
        }

    n_temp = sum(1 for v in lookup.values() if not np.isnan(v["WaterTemp"]))
    print(f"  QA covariate lookup: {len(lookup)} site-date entries "
          f"({routine['WBID'].nunique()} sites), "
          f"{n_temp} with WaterTemp")
    return lookup


def load_professional(param_key):
    """
    Load WQP professional data for a given parameter.

    Filters to the organizations listed in config.yaml (professional orgs only).
    Joins StreamStage from the OCC QA dataset where available.
    Returns same column schema as load_volunteer().
    """
    import yaml
    with open(PROJECT_ROOT / "config" / "config.yaml") as f:
        config = yaml.safe_load(f)
    # Joey directive (Aug 13 2026): Objective 3 compares Blue Thumb to Rotating Basin.
    pro_orgs = set(config.get("organizations", {}).get("rotating_basin", []))

    cfg = PARAM_CONFIG[param_key]
    pro_path = DATA_DIR / cfg["pro_file"]

    if not pro_path.exists():
        raise FileNotFoundError(
            f"Professional data not yet downloaded for '{param_key}'.\n"
            f"  Expected: {pro_path}\n"
            f"  Run: from src.extract import download_oklahoma_param, load_config; "
            f"download_oklahoma_param(load_config(), '{cfg['pro_characteristic']}')"
        )

    df = pd.read_csv(pro_path, low_memory=False)

    # WQP API delivers lat/lon under two different schemas depending on when
    # the file was downloaded. Normalize to LatitudeMeasure / LongitudeMeasure.
    if "ActivityLocation/LatitudeMeasure" in df.columns:
        df = df.rename(columns={
            "ActivityLocation/LatitudeMeasure": "LatitudeMeasure",
            "ActivityLocation/LongitudeMeasure": "LongitudeMeasure",
        })

    df["ActivityStartDate"] = pd.to_datetime(df["ActivityStartDate"], errors="coerce")
    df["ResultMeasureValue"] = pd.to_numeric(df["ResultMeasureValue"], errors="coerce")
    df["LatitudeMeasure"] = pd.to_numeric(df["LatitudeMeasure"], errors="coerce")
    df["LongitudeMeasure"] = pd.to_numeric(df["LongitudeMeasure"], errors="coerce")

    # Filter to professional orgs only
    if pro_orgs and "OrganizationIdentifier" in df.columns:
        df = df[df["OrganizationIdentifier"].isin(pro_orgs)].copy()


    df = df.dropna(subset=["ResultMeasureValue", "ActivityStartDate",
                            "LatitudeMeasure", "LongitudeMeasure"])
    df = df[df["ResultMeasureValue"].between(cfg["valid_min"], cfg["valid_max"])].copy()

    df = df.rename(columns={
        "MonitoringLocationIdentifier": "Site",
        "ActivityStartDate": "Date",
        "ResultMeasureValue": "Value",
        "LongitudeMeasure": "Longitude",
        "LatitudeMeasure": "Latitude",
    })
    df["Year"] = df["Date"].dt.year
    df["ObserverType"] = "Professional"

    # Join StreamStage and WaterTemp from the OCC QA dataset (5 most recent basin
    # cycles). WQP MonitoringLocationIdentifier is "{ORG}-{WBID}"; strip the org
    # prefix to get the bare WBID that matches the QA file.
    qa_lookup = load_qa_covariates()
    if qa_lookup:
        bare_wbid = df["Site"].str.replace(
            r"^(CONSERVATION_COMMISSION|OKCONCOM_WQX)-", "", regex=True
        )
        dates = [d.date() if hasattr(d, "date") else d for d in df["Date"]]
        df["StreamStage"] = [
            qa_lookup.get((wbid, date), {}).get("StreamStage", np.nan)
            for wbid, date in zip(bare_wbid, dates)
        ]
        df["WaterTemp"] = [
            qa_lookup.get((wbid, date), {}).get("WaterTemp", np.nan)
            for wbid, date in zip(bare_wbid, dates)
        ]
        n_stage = df["StreamStage"].notna().sum()
        n_temp = df["WaterTemp"].notna().sum()
        print(f"  QA join: {n_stage:,} records matched StreamStage, "
              f"{n_temp:,} matched WaterTemp")
    else:
        df["StreamStage"] = np.nan
        df["WaterTemp"] = np.nan

    # Time of day: WQP ActivityStartTime/Time is "HH:MM:SS" string.
    time_col = "ActivityStartTime/Time"
    if time_col in df.columns:
        def parse_hhmmss(t):
            try:
                parts = str(t).strip().split(":")
                return int(parts[0]) + int(parts[1]) / 60.0
            except Exception:
                return np.nan
        df["TimeDecimalHour"] = df[time_col].apply(parse_hhmmss)
    else:
        df["TimeDecimalHour"] = np.nan

    keep = ["Site", "Date", "Value", "Longitude", "Latitude", "StreamStage",
            "Year", "ObserverType", "TimeDecimalHour", "WaterTemp"]
    return df[keep].copy()


# ---------------------------------------------------------------------------
# Data preparation: truncation and covariates
# ---------------------------------------------------------------------------

def find_overlap_window(vol, pro):
    """
    Find years where BOTH networks have records.
    Returns (start_year, end_year).
    """
    vol_years = set(vol["Year"].unique())
    pro_years = set(pro["Year"].unique())
    overlap = sorted(vol_years & pro_years)
    if not overlap:
        raise ValueError("No temporal overlap between volunteer and professional data.")
    return overlap[0], overlap[-1]


def truncate_to_overlap(vol, pro):
    """
    Apply Joey's truncation rules:
      1. Temporal: keep only years present in BOTH datasets.
      2. Longitudinal: trim professional to volunteer longitude range.
         (Volunteer is a subset of professional range; no vol trimming needed.)
    """
    start, end = find_overlap_window(vol, pro)
    vol = vol[vol["Year"].between(start, end)].copy()
    pro = pro[pro["Year"].between(start, end)].copy()

    # Longitudinal: trim professional to volunteer range
    vol_lon_min = vol["Longitude"].min()
    vol_lon_max = vol["Longitude"].max()
    pro = pro[pro["Longitude"].between(vol_lon_min, vol_lon_max)].copy()

    print(f"  Overlap window: {start}-{end}")
    print(f"  Volunteer lon range: {vol_lon_min:.3f} to {vol_lon_max:.3f}")
    print(f"  Professional after lon truncation: {len(pro):,} records, "
          f"{pro['Site'].nunique()} sites")

    return vol, pro, start, end


def add_covariates(df):
    """Add Julian sine/cosine for seasonality, and time-of-day sin/cos if available."""
    julian = df["Date"].dt.dayofyear
    df["JulianSin"] = np.sin(2 * np.pi * julian / 365.25)
    df["JulianCos"] = np.cos(2 * np.pi * julian / 365.25)
    if "TimeDecimalHour" in df.columns:
        df["TimeSin"] = np.sin(2 * np.pi * df["TimeDecimalHour"] / 24.0)
        df["TimeCos"] = np.cos(2 * np.pi * df["TimeDecimalHour"] / 24.0)
    return df


def build_analysis_df(vol, pro, param_key=None):
    """
    Combine volunteer and professional into a single analysis dataframe.

    param_key is REQUIRED in practice: it is what applies the detection floor
    (see PARAM_CONFIG["nitrate"]). The floor used to live in run_parameter(),
    which meant any other caller building data through this function silently
    got unfloored data and reproduced the censoring artifact. It lives here now
    so it cannot be bypassed. Omitting param_key for a parameter that defines a
    floor raises rather than quietly returning the wrong dataset.

    Returns (combined, detection_stats) where detection_stats is None unless a
    floor was applied.
    """
    combined = pd.concat([vol, pro], ignore_index=True)
    combined = combined.dropna(subset=["Value", "Longitude", "Date"]).copy()
    # Count non-detects BEFORE they are removed. For a censored parameter this
    # is the larger of the two exclusions and it happens here, silently, via
    # the log transform's positivity requirement rather than via the floor.
    _isvol = combined["ObserverType"] == "Volunteer"
    zero_counts = {
        "vol_zero": int(((combined["Value"] <= 0) & _isvol).sum()),
        "vol_raw": int(_isvol.sum()),
        "pro_zero": int(((combined["Value"] <= 0) & ~_isvol).sum()),
        "pro_raw": int((~_isvol).sum()),
    }
    combined = combined[combined["Value"] > 0].copy()
    combined = add_covariates(combined)
    combined["IsVolunteer"] = (combined["ObserverType"] == "Volunteer").astype(int)
    combined["Site_Year"] = combined["Site"] + "_" + combined["Year"].astype(str)

    floored = {k for k, c in PARAM_CONFIG.items() if c.get("detection_floor")}
    if param_key is None:
        if floored:
            raise ValueError(
                "build_analysis_df() requires param_key: "
                f"{sorted(floored)} define a detection floor that would "
                "otherwise be skipped, reproducing the censoring artifact."
            )
        return combined, None

    floor = PARAM_CONFIG[param_key].get("detection_floor")
    if not floor:
        return combined, None

    below = combined["Value"] < floor
    stats_ = {
        "floor": floor,
        **zero_counts,
        "vol_below": int((below & (combined["IsVolunteer"] == 1)).sum()),
        "vol_total": int((combined["IsVolunteer"] == 1).sum()),
        "pro_below": int((below & (combined["IsVolunteer"] == 0)).sum()),
        "pro_total": int((combined["IsVolunteer"] == 0).sum()),
    }
    return combined[~below].copy(), stats_


# ---------------------------------------------------------------------------
# Subsampling: professional down to volunteer N
# ---------------------------------------------------------------------------

def subsample_professional(df, seed=42):
    """
    Joey's instruction: randomly subsample professional data to match the
    sample size of Blue Thumb data. This ensures the effect size is the same
    for comparing the two methods.

    Subsamples professional records so N_pro == N_vol. If N_pro < N_vol,
    no subsampling is needed.

    Returns the combined dataframe with the subsampled professional set.
    """
    rng = np.random.default_rng(seed)
    vol = df[df["IsVolunteer"] == 1]
    pro = df[df["IsVolunteer"] == 0]

    n_vol = len(vol)
    n_pro = len(pro)

    if n_pro <= n_vol:
        print(f"  Professional N ({n_pro:,}) ≤ Volunteer N ({n_vol:,}); no subsampling.")
        return df

    idx = rng.choice(pro.index, size=n_vol, replace=False)
    pro_sub = pro.loc[idx]
    result = pd.concat([vol, pro_sub], ignore_index=True)
    print(f"  Subsampled professional: {n_pro:,} → {len(pro_sub):,} (matched to volunteer N={n_vol:,})")
    return result


# ---------------------------------------------------------------------------
# LME model
# ---------------------------------------------------------------------------

def fit_lme(df, param_key, use_stream_stage=False):
    """
    Fit the redesigned LME model per Joey's August 11 instructions:

      log(Value) ~ IsVolunteer + JulianSin + JulianCos + Longitude
                   [+ StreamStage]
                   + (1|Site) + (1|Year)

    StreamStage is included only when use_stream_stage=True AND the column
    is sufficiently populated (>50% non-null in volunteer records).

    Returns (result, df_used).
    """
    cfg = PARAM_CONFIG[param_key]
    df = df.copy()

    if cfg["log_transform"]:
        df = df[df["Value"] > 0].copy()
        df["TransValue"] = np.log(df["Value"])
        value_label = f"log({cfg['label']})"
    else:
        df["TransValue"] = df["Value"]
        value_label = cfg["label"]

    # Include StreamStage only when all professional rows in df have it.
    # The pipeline pre-filters to QA-matched records before subsampling when
    # use_stream_stage=True, so by the time fit_lme() is called the professional
    # side should have 100% StreamStage coverage. If it doesn't (fallback path),
    # exclude StreamStage to avoid silently dropping most professional rows.
    pro_mask = df["IsVolunteer"] == 0
    pro_stage_frac = (
        df.loc[pro_mask, "StreamStage"].notna().mean()
        if pro_mask.any() else 0.0
    )
    stage_available = (
        use_stream_stage
        and "StreamStage" in df.columns
        and pro_stage_frac >= 0.90
    )

    # Longitude enters as a spline, not a straight line. Oklahoma has a steep
    # west-east salinity gradient: professional chloride runs from a median of
    # 131 mg/L west of -99 to 7.9 mg/L east of -96, a seventeen-fold range with
    # Spearman -0.72, and the steepest part sits where volunteer sites cluster.
    # A single linear term cannot fit that, and the misfit lands on IsVolunteer.
    # Switching to a spline moves every parameter, in different directions and
    # by different amounts: chloride -0.097, DO +0.113, pH -0.041, nitrate
    # +0.097, phosphorus -0.106. This is the West-East gradient Joey Dyer
    # flagged on Feb 23 2026; the control for it was simply too rigid.
    fixed = f"IsVolunteer + JulianSin + JulianCos + bs(Longitude, df={LONGITUDE_SPLINE_DF})"
    if stage_available:
        # Z-score StreamStage within each observer group before entering the model.
        # Volunteer records use a 0-4 ordinal scale; professional QA records use a
        # 2-9 scale. The two scales are not directly comparable, so standardizing
        # within each group (mean=0, sd=1) aligns the ordering information without
        # requiring knowledge of the between-scale mapping.
        for grp_val in [0, 1]:
            mask = df["IsVolunteer"] == grp_val
            mu = df.loc[mask, "StreamStage"].mean()
            sd = df.loc[mask, "StreamStage"].std()
            if sd > 0:
                df.loc[mask, "StreamStage"] = (df.loc[mask, "StreamStage"] - mu) / sd
            else:
                df.loc[mask, "StreamStage"] = 0.0
        print("  NOTE: StreamStage within-group z-scored (volunteer 0-4 and "
              "professional 2-9 scales are not directly comparable).")
        fixed += " + StreamStage"
    else:
        print("  NOTE: StreamStage excluded - not available for professional records.")

    # Add time-of-day covariates for DO (diurnal correction).
    use_time = (
        cfg.get("time_covariates", False)
        and "TimeSin" in df.columns
        and "TimeCos" in df.columns
        and df["TimeSin"].notna().mean() > 0.8
    )
    if use_time:
        fixed += " + TimeSin + TimeCos"
        print("  NOTE: TimeSin + TimeCos added for diurnal DO correction.")
    elif cfg.get("time_covariates", False):
        print("  NOTE: time_covariates requested but TimeSin/TimeCos not sufficiently populated.")

    # Water temperature covariate for DO (same Celsius scale for both groups).
    use_temp = (
        cfg.get("temp_covariate", False)
        and "WaterTemp" in df.columns
        and df["WaterTemp"].notna().mean() > 0.80
    )
    if use_temp:
        fixed += " + WaterTemp"
        print("  NOTE: WaterTemp added (°C, same scale for volunteer and professional).")
    elif cfg.get("temp_covariate", False):
        print("  NOTE: WaterTemp requested but coverage insufficient "
              f"({df['WaterTemp'].notna().mean():.1%}).")

    formula = f"TransValue ~ {fixed}"

    print(f"\n  Formula: {formula}")
    print(f"  Random effects: (1|Site) + (1|Year)")
    print(f"  N = {len(df):,}, {df['Site'].nunique()} sites, {df['Year'].nunique()} years")
    print(f"  Professional: {(df['IsVolunteer']==0).sum():,} records, "
          f"{df[df['IsVolunteer']==0]['Site'].nunique()} sites")
    print(f"  Volunteer: {(df['IsVolunteer']==1).sum():,} records, "
          f"{df[df['IsVolunteer']==1]['Site'].nunique()} sites")

    # Drop any rows with NaN in formula variables before reset_index.
    # Statsmodels drops NaN rows internally but uses the external groups vector
    # at its original length, causing an index out-of-bounds error.
    formula_vars = ["TransValue", "IsVolunteer", "JulianSin", "JulianCos", "Longitude"]
    if stage_available:
        formula_vars.append("StreamStage")
    if use_time:
        formula_vars += ["TimeSin", "TimeCos"]
    if use_temp:
        formula_vars.append("WaterTemp")
    df = df.dropna(subset=formula_vars).copy()

    # Reset index so statsmodels matrix alignment is clean after subsampling
    df = df.reset_index(drop=True)

    # Random effects: (1|Site) + (1|Year), crossed.
    #
    # IMPORTANT: passing vc_formula with groups=Site and no re_formula yields
    # k_re=0 - statsmodels fits NO site random intercept, and the Year component
    # is nested within Site rather than crossed with it. That misspecification
    # pushes all between-site variance into the residual and the fixed effects,
    # which materially biases the IsVolunteer estimate (site variance is 26-84%
    # of total here). Specify the crossed structure explicitly instead.
    #
    # Crossed form: a single constant group with Site and Year both entered as
    # variance components.
    df["_const"] = 1
    specs = [
        (
            "crossed (1|Site) + (1|Year)",
            dict(groups=df["_const"],
                 vc_formula={"Site": "0 + C(Site)", "Year": "0 + C(Year)"}),
        ),
        (
            "nested (1|Site) + (1|Site:Year)",
            dict(groups=df["Site"], re_formula="1",
                 vc_formula={"Year": "0 + C(Year)"}),
        ),
        (
            "site only (1|Site)",
            dict(groups=df["Site"], re_formula="1"),
        ),
    ]

    # Take the BEST converged fit, not the first. The crossed likelihood surface
    # here is not well behaved: different optimizers (and even different row
    # orderings) land on different local optima while all reporting
    # "Converged: Yes". Phosphorus The QA subset was fit at log-likelihood -2542.8
    # by first-converged selection when -2536.1 was reachable, which changed the
    # standard error enough to move p from 0.025 to 0.010. Compare llf across
    # optimizers and keep the maximum.
    result, spec_label = None, None
    for label, kwargs in specs:
        candidates = []
        for method in ("lbfgs", "bfgs", "cg", "powell"):
            try:
                model = smf.mixedlm(formula, data=df, **kwargs)
                candidate = model.fit(reml=True, method=method)
            except Exception:
                continue
            if candidate.converged and np.isfinite(candidate.llf):
                candidates.append((candidate.llf, method, candidate))
        if candidates:
            candidates.sort(key=lambda t: t[0], reverse=True)
            best_llf, best_method, result = candidates[0]
            spec_label = f"{label} [{best_method}]"
            if len(candidates) > 1:
                spread = best_llf - candidates[-1][0]
                if spread > 0.01:
                    others = ", ".join(f"{m}={l:.2f}" for l, m, _ in candidates[1:])
                    print(f"  NOTE: optimizers disagreed by {spread:.2f} log-likelihood; "
                          f"kept {best_method}={best_llf:.2f} (others: {others}).")
            break
        print(f"  NOTE: {label} did not converge; trying next specification.")

    if result is None:
        raise RuntimeError("No random-effects specification converged.")

    print(f"  Random effects fitted: {spec_label}")

    coef = result.fe_params.get("IsVolunteer", np.nan)
    pval = result.pvalues.get("IsVolunteer", np.nan)
    ci = result.conf_int().loc["IsVolunteer"] if "IsVolunteer" in result.conf_int().index else None

    print(f"\n  IsVolunteer coefficient: {coef:+.4f}")
    print(f"  p-value: {pval:.6f}")
    if ci is not None:
        print(f"  95% CI: [{ci.iloc[0]:+.4f}, {ci.iloc[1]:+.4f}]")

    if cfg["log_transform"]:
        mult = np.exp(coef)
        print(f"  Back-transformed: volunteers read {mult:.3f}× professional "
              f"({(mult-1)*100:+.1f}%)")

    return result, df, spec_label


# ---------------------------------------------------------------------------
# Model diagnostics
# ---------------------------------------------------------------------------

def model_diagnostics(result, df):
    """
    Assemble model-quality diagnostics for reporting.

    Joey Dyer (Aug 28 2026): "we need to be able to evaluate the quality of the
    model as well." Returns a dict of fit statistics, the variance partition
    (which fraction of unexplained variance sits at site vs year vs residual),
    and residual distribution checks.
    """
    d = {}

    # Fit statistics. statsmodels can return nan for AIC/BIC on some crossed
    # specifications, so compute from the log-likelihood when that happens.
    n_params = len(result.fe_params) + len(np.atleast_1d(result.vcomp)) + 1
    llf = result.llf
    d["llf"] = llf
    d["aic"] = result.aic if np.isfinite(result.aic) else -2 * llf + 2 * n_params
    d["bic"] = (result.bic if np.isfinite(result.bic)
                else -2 * llf + n_params * np.log(result.nobs))
    d["converged"] = result.converged
    d["nobs"] = int(result.nobs)
    d["n_params"] = n_params
    # REML log-likelihoods are only comparable across models with identical
    # fixed effects, so AIC/BIC here are descriptive, not for model selection.
    d["reml_caveat"] = True

    # Variance partition. Site and Year may live in cov_re or vcomp depending on
    # which specification converged.
    comps = {}
    if getattr(result, "cov_re", None) is not None and result.cov_re.size:
        comps["Site"] = float(np.atleast_2d(result.cov_re.values)[0, 0])
    vc_names = list(getattr(result.model, "exog_vc", None).names) \
        if getattr(getattr(result.model, "exog_vc", None), "names", None) else []
    for name, val in zip(vc_names, np.atleast_1d(result.vcomp)):
        comps[name] = float(val)
    comps["Residual"] = float(result.scale)
    total = sum(comps.values())
    d["variance"] = {k: (v, v / total if total else np.nan) for k, v in comps.items()}
    d["total_variance"] = total
    # ICC: share of variance attributable to site (repeat-visit clustering).
    d["icc_site"] = comps.get("Site", np.nan) / total if total else np.nan

    # Residual diagnostics.
    resid = np.asarray(result.resid, dtype=float)
    fitted = np.asarray(result.fittedvalues, dtype=float)
    d["resid_mean"] = float(np.mean(resid))
    d["resid_sd"] = float(np.std(resid, ddof=1))
    d["resid_skew"] = float(stats.skew(resid))
    d["resid_kurtosis"] = float(stats.kurtosis(resid))
    # D'Agostino-Pearson rather than Shapiro-Wilk: valid at these sample sizes.
    try:
        d["normality_stat"], d["normality_p"] = stats.normaltest(resid)
    except Exception:
        d["normality_stat"], d["normality_p"] = np.nan, np.nan
    # Heteroscedasticity: correlation of |residual| with fitted value.
    try:
        d["hetero_r"], d["hetero_p"] = stats.spearmanr(fitted, np.abs(resid))
    except Exception:
        d["hetero_r"], d["hetero_p"] = np.nan, np.nan

    # Residual balance by observer group - is the model fitting one group better?
    for grp_val, grp_name in [(0, "professional"), (1, "volunteer")]:
        mask = np.asarray(df["IsVolunteer"] == grp_val)
        if mask.sum():
            d[f"resid_mean_{grp_name}"] = float(np.mean(resid[mask]))
            d[f"resid_sd_{grp_name}"] = float(np.std(resid[mask], ddof=1))

    return d


def format_diagnostics(d):
    """Render the diagnostics dict as a text block for the summary file."""
    lines = []
    lines.append("MODEL FIT")
    lines.append(f"  Converged:              {d['converged']}")
    lines.append(f"  Observations:           {d['nobs']:,}")
    lines.append(f"  Estimated parameters:   {d['n_params']}")
    lines.append(f"  Log-Likelihood (REML):  {d['llf']:.4f}")
    lines.append(f"  AIC:                    {d['aic']:.2f}")
    lines.append(f"  BIC:                    {d['bic']:.2f}")
    lines.append("  NOTE: REML AIC/BIC are comparable only across models with")
    lines.append("        identical fixed effects. Descriptive here.")
    lines.append("")
    lines.append("VARIANCE PARTITION")
    for name, (val, frac) in d["variance"].items():
        lines.append(f"  {name:<22} {val:>10.4f}   {frac:>6.1%}")
    lines.append(f"  {'Total':<22} {d['total_variance']:>10.4f}")
    lines.append(f"  ICC (site):             {d['icc_site']:.3f}")
    lines.append("")
    lines.append("RESIDUAL DIAGNOSTICS")
    lines.append(f"  Mean:                   {d['resid_mean']:+.5f}")
    lines.append(f"  SD:                     {d['resid_sd']:.4f}")
    lines.append(f"  Skewness:               {d['resid_skew']:+.4f}")
    lines.append(f"  Excess kurtosis:        {d['resid_kurtosis']:+.4f}")
    lines.append(f"  Normality (D'Agostino): stat={d['normality_stat']:.1f}, "
                 f"p={d['normality_p']:.3g}")
    lines.append(f"  Heteroscedasticity:     Spearman r={d['hetero_r']:+.3f}, "
                 f"p={d['hetero_p']:.3g}")
    lines.append("                          (|residual| vs fitted; r near 0 is good)")
    if "resid_mean_volunteer" in d:
        lines.append("  By observer group:")
        lines.append(f"    Volunteer:            mean={d['resid_mean_volunteer']:+.4f}, "
                     f"sd={d['resid_sd_volunteer']:.4f}")
        lines.append(f"    Professional:         mean={d['resid_mean_professional']:+.4f}, "
                     f"sd={d['resid_sd_professional']:.4f}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run_parameter(param_key, seed=42, use_stream_stage=True):
    """
    Run the full statewide LME pipeline for one parameter.

    Two variants are produced, written to separate files so both survive:
      use_stream_stage=False -> full statewide professional pool, no StreamStage.
          Maximum N and geographic coverage; the original August 2026 design.
          Files: lme_summary_full_statewide.txt, analysis_df_full_statewide.csv
      use_stream_stage=True  -> professional side restricted to the OCC QA
          site-date matches so StreamStage (and WaterTemp for DO) can be fitted.
          Files: lme_summary.txt, analysis_df.csv
    """
    cfg = PARAM_CONFIG[param_key]
    output_dir = DATA_DIR / "outputs" / "statewide_lme" / param_key
    output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "" if use_stream_stage else "_full_statewide"
    variant = ("QA subset with StreamStage" if use_stream_stage
               else "full statewide, no StreamStage")

    print("\n" + "=" * 70)
    print(f"STATEWIDE LME: {cfg['label']} ({cfg['units']})")
    print("=" * 70)

    print("\nLoading volunteer data...")
    vol = load_volunteer(param_key)
    print(f"  Volunteer: {len(vol):,} records, {vol['Site'].nunique()} sites")

    print("\nLoading professional data...")
    try:
        pro = load_professional(param_key)
        print(f"  Professional: {len(pro):,} records, {pro['Site'].nunique()} sites")
    except FileNotFoundError as e:
        print(f"  {e}")
        print("  Skipping this parameter until data is available.")
        return None

    print("\nTruncating to overlap window...")
    vol, pro, win_start, win_end = truncate_to_overlap(vol, pro)

    print("\nBuilding analysis dataframe...")
    df, detection_stats = build_analysis_df(vol, pro, param_key)
    print(f"  Combined: {len(df):,} records")

    if detection_stats:
        d = detection_stats
        print(f"  Detection floor {d['floor']} {cfg['units']} applied to both groups:")
        print(f"    volunteer below floor:    {d['vol_below']:,} of {d['vol_total']:,} "
              f"({d['vol_below']/max(d['vol_total'],1):.1%})")
        print(f"    professional below floor: {d['pro_below']:,} of {d['pro_total']:,} "
              f"({d['pro_below']/max(d['pro_total'],1):.1%})")
        print(f"    retained: {len(df):,} records")

    # When StreamStage is requested, restrict to records where professional
    # StreamStage is available (the QA site-date matches) before subsampling.
    # This keeps the subsampled professional set 100% StreamStage-covered rather
    # than letting random subsampling dilute the ~1% QA-match rate in the full pool.
    if use_stream_stage and "StreamStage" in df.columns:
        pro_has_stage = df["StreamStage"].notna() | (df["IsVolunteer"] == 1)
        n_before = len(df)
        df = df[pro_has_stage].copy()
        n_dropped = n_before - len(df)
        if n_dropped > 0:
            pro_kept = (df["IsVolunteer"] == 0).sum()
            pro_sites = df.loc[df["IsVolunteer"] == 0, "Site"].nunique()
            print(f"  StreamStage filter: dropped {n_dropped:,} professional rows "
                  f"without StreamStage; {pro_kept:,} professional rows retained "
                  f"({pro_sites} sites).")

    print("\nSubsampling professional to match volunteer N...")
    df = subsample_professional(df, seed=seed)

    # Save analysis dataframe
    df_path = output_dir / f"analysis_df{suffix}.csv"
    df.to_csv(df_path, index=False)
    print(f"  Saved: {df_path}")

    print("\nFitting LME model...")
    result, df_used, spec_label = fit_lme(df, param_key,
                                          use_stream_stage=use_stream_stage)

    diag = model_diagnostics(result, df_used)

    n_vol = int((df_used["IsVolunteer"] == 1).sum())
    n_pro = int((df_used["IsVolunteer"] == 0).sum())
    s_vol = df_used.loc[df_used["IsVolunteer"] == 1, "Site"].nunique()
    s_pro = df_used.loc[df_used["IsVolunteer"] == 0, "Site"].nunique()

    # Save summary
    summary_path = output_dir / f"lme_summary{suffix}.txt"
    with open(summary_path, "w") as f:
        f.write(f"STATEWIDE LME: {cfg['label']} ({cfg['units']})\n")
        f.write(f"Sample: {variant}\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Analysis window: {win_start}-{win_end}\n")
        f.write(f"N = {len(df_used):,}, {df_used['Site'].nunique()} sites, "
                f"{df_used['Year'].nunique()} years\n")
        f.write(f"  Volunteer:    {n_vol:,} records, {s_vol} sites\n")
        f.write(f"  Professional: {n_pro:,} records, {s_pro} sites\n")
        f.write(f"Random effects: {spec_label}\n")
        if cfg["log_transform"]:
            f.write("Response: natural log transformed\n")
        f.write("\n")
        f.write(str(result.summary()))
        f.write("\n\n")
        f.write("=" * 60 + "\n")
        f.write("MODEL QUALITY DIAGNOSTICS\n")
        f.write("=" * 60 + "\n")
        f.write(format_diagnostics(diag))
        f.write("\n")

        coef = result.fe_params.get("IsVolunteer", np.nan)
        if cfg["log_transform"] and np.isfinite(coef):
            mult = np.exp(coef)
            f.write("\nBACK-TRANSFORMED EFFECT\n")
            f.write(f"  Volunteers read {mult:.3f}x professional "
                    f"({(mult - 1) * 100:+.1f}%)\n")

        if detection_stats:
            d = detection_stats
            f.write("\nDETECTION FLOOR\n")
            f.write(f"  A floor of {d['floor']} {cfg['units']} was applied to BOTH observer\n")
            f.write("  groups before fitting. The volunteer method cannot report below it\n")
            f.write("  and records zero instead; the professional instruments can and do.\n")
            f.write("  Without the floor the model compares volunteer detections against\n")
            f.write("  the professional full range, which is not a like-for-like contrast.\n\n")
            f.write("  TWO SEPARATE EXCLUSIONS APPLY, AND THE FIRST IS THE LARGER:\n")
            f.write("   1. Volunteer non-detects, recorded as 0, are removed by the log\n")
            f.write("      transform before any of this:\n")
            f.write(f"      Volunteer:    {d['vol_zero']:,} of {d['vol_raw']:,} "
                    f"({d['vol_zero']/max(d['vol_raw'],1):.1%}) recorded as non-detect\n")
            f.write(f"      Professional: {d['pro_zero']:,} of {d['pro_raw']:,} "
                    f"({d['pro_zero']/max(d['pro_raw'],1):.1%})\n")
            f.write(f"   2. The floor then removes values below {d['floor']} from what remains.\n")
            f.write(f"      Volunteer:    {d['vol_below']:,} of {d['vol_total']:,} "
                    f"({d['vol_below']/max(d['vol_total'],1):.1%}) - small, because step 1\n")
            f.write("                    already took the low end.\n")
            f.write(f"      Professional: {d['pro_below']:,} of {d['pro_total']:,} "
                    f"({d['pro_below']/max(d['pro_total'],1):.1%})\n\n")
            f.write("  So the reported coefficient describes the volunteer-professional\n")
            f.write("  difference AMONG VISITS WHERE BOTH METHODS DETECT. It is not a bias\n")
            f.write("  estimate for the volunteer nitrate record as a whole, because more\n")
            f.write("  than half of that record is non-detects the strip cannot resolve.\n")
            f.write("  The detection-rate difference is a real property of the method and\n")
            f.write("  is reported separately, not folded into the bias estimate.\n")

        f.write("\nSPECIFICATION NOTES\n")
        if use_stream_stage:
            f.write("  StreamStage is z-scored within observer group: volunteer\n")
            f.write("  records use a 0-4 ordinal scale, OCC QA records a 2-9 scale.\n")
            f.write("  The scales are not directly comparable and the mapping between\n")
            f.write("  them is unconfirmed. Within-group standardization preserves\n")
            f.write("  ordering but assumes equal mean flow condition across groups.\n")
            f.write("  Professional records are limited to site-date matches in the\n")
            f.write("  OCC QA dataset (5 most recent basin cycles), which is what\n")
            f.write("  constrains professional N and site count above.\n")
        else:
            f.write("  Full statewide professional pool: WQP organization identifiers\n")
            f.write("  OKCONCOM_WQX and CONSERVATION_COMMISSION (Oklahoma Conservation\n")
            f.write("  Commission, Rotating Basin). Truncated to the volunteer longitude\n")
            f.write("  range and to the years both networks have data, then randomly\n")
            f.write("  subsampled to match volunteer N. No hydrologic covariate; see\n")
            f.write("  section 4g, which shows none of them move the volunteer effect.\n")
        f.write("\n  See section 2 for how to read 'No. Groups: 1', the optimizer\n")
        f.write("  tag, 'TransValue', and why the analysis window differs by\n")
        f.write("  parameter.\n")
    print(f"  Saved: {summary_path}")

    return result


def main():
    parser = argparse.ArgumentParser(description="Statewide LME analysis")
    parser.add_argument(
        "--param",
        choices=list(PARAM_CONFIG.keys()) + ["all"],
        default="chloride",
        help="Parameter to analyze (default: chloride)",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-stream-stage", action="store_true",
                        help="Omit StreamStage fixed effect")
    args = parser.parse_args()

    params = list(PARAM_CONFIG.keys()) if args.param == "all" else [args.param]
    for p in params:
        try:
            run_parameter(p, seed=args.seed,
                          use_stream_stage=not args.no_stream_stage)
        except Exception as e:
            print(f"\nERROR running {p}: {e}")


if __name__ == "__main__":
    main()
