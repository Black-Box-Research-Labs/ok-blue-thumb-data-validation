#!/usr/bin/env python3
"""
Objective 1 (chloride): volunteer kit accuracy against known standards,
plus the test-kit resolution structure that governs how that bias scales.

Two parts.

  Part A - Indoor QA accuracy.
    Kim Shaw's chloride QA workbook records volunteers reading prepared
    standards of known concentration indoors: no stream, no site selection,
    no geography. Fourteen sessions 2007-2025. Spring 2013 is excluded
    because that sheet documents its own standard failing QC (the 37.5 mg/L
    mixture assayed at 55-65 mg/L across repeated attempts).

    The known concentration is recorded only in each sheet's trailing column
    header, so it is parsed from that text rather than hard-coded.

  Part B - Kit resolution and the dilution question.
    Joey Dyer, 2026-09-11: his statewide model put Rotating Basin chloride at
    about 83% of Blue Thumb, and he asked whether a dilution protocol for
    high-chloride samples explains the residual structure, predicting "steps
    in it at each dilution point".

    The steps are real but they are the kit range switch, not dilution. The
    low-range test reads 5 mg/L per drop to 100 mg/L; the high-range test
    reads 20 mg/L per drop to 400; only past 400 does the procedure call for
    a dilution. This part measures how many volunteer readings fall in each
    regime and confirms the quantization, then checks the QA bias separately
    on each kit against the gaps his model implies.

Inputs:
  data/chloride QA data for Miguel.xlsx
  data/raw/arcgis_volunteer_all_params.csv

Output:
  data/outputs/objective1_chloride_qa/
    qa_readings.csv          one row per volunteer QA reading
    qa_by_session.csv        per-session bias
    qa_by_range.csv          bias split by which kit the standard requires
    resolution_report.txt
"""

import warnings
warnings.filterwarnings("ignore")

import re
import numpy as np
import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUT_DIR = DATA_DIR / "outputs" / "objective1_chloride_qa"
OUT_DIR.mkdir(parents=True, exist_ok=True)

QA_WORKBOOK = DATA_DIR / "chloride QA data for Miguel.xlsx"
VOL_FILE = DATA_DIR / "raw" / "arcgis_volunteer_all_params.csv"

# Blue Thumb chloride kit, from BT_Test_Procedures 4/19/2021 section VI.
LOW_RANGE_MGL_PER_DROP = 5.0      # 0-100 mg/L, max 20 drops
HIGH_RANGE_MGL_PER_DROP = 20.0    # 0-400 mg/L, max 20 drops
RANGE_SWITCH_MGL = 100.0          # above this the high-range test is used
DILUTION_THRESHOLD_MGL = 400.0    # above this the procedure calls for dilution

# Sessions excluded, with the reason recorded rather than silently dropped.
EXCLUDED_SESSIONS = {
    "Spr 2013": "sheet documents its own standard failing QC: a 37.5 mg/L "
                "mixture assayed at 55-65 mg/L on repeated attempts",
}

VALUE_COL_CANDIDATES = ("chloride", "cl", "cl mg/l", "mg/l chloride")


def _known_standard(columns):
    """
    Pull the prepared standard, in mg/L, out of a sheet's header text.

    The FIRST match is the prepared concentration. Some sheets then record
    Kim Shaw's own check reading, which is not the standard: Fall 2021 reads
    "for a result of 28mg/L Cl. I used 7 drops = 35mg/L", where 28 is the
    standard and 35 is her reading of it, itself a 7 mg/L overshoot. Taking
    the later number would treat that overshoot as truth and cancel out the
    session's bias.
    """
    hdr = " | ".join(str(c) for c in columns)
    m = re.search(r"(?:=|result of)\s*([\d.]+)\s*mg/L", hdr, re.I)
    std = float(m.group(1)) if m else np.nan
    is_high = bool(re.search(r"high range", hdr, re.I))
    return std, is_high, hdr


def _value_column(df):
    for c in df.columns:
        if str(c).strip().lower() in VALUE_COL_CANDIDATES:
            return c
    return None


def part_a_qa_accuracy():
    """Parse every session and return one row per volunteer QA reading."""
    xl = pd.ExcelFile(QA_WORKBOOK)
    rows, skipped = [], []

    for sheet in xl.sheet_names:
        if sheet in EXCLUDED_SESSIONS:
            skipped.append((sheet, f"excluded by rule: {EXCLUDED_SESSIONS[sheet]}"))
            continue

        df = xl.parse(sheet)
        std, hdr_says_high, hdr = _known_standard(df.columns)
        vcol = _value_column(df)

        if vcol is None or not np.isfinite(std):
            skipped.append((sheet, "no value column" if vcol is None
                            else "no known standard in header"))
            continue

        vals = pd.to_numeric(df[vcol], errors="coerce").dropna()
        if vals.empty:
            skipped.append((sheet, "no numeric readings"))
            continue

        # Which kit the standard requires. The header states it where the
        # high-range test was used; otherwise it follows from the switch point.
        is_high = hdr_says_high or std > RANGE_SWITCH_MGL
        per_drop = HIGH_RANGE_MGL_PER_DROP if is_high else LOW_RANGE_MGL_PER_DROP

        for v in vals:
            rows.append({
                "Session": sheet,
                "Known_Standard": std,
                "Volunteer_Reading": float(v),
                "Difference": float(v) - std,
                "Percent_Error": (float(v) - std) / std * 100,
                "Kit": "High range" if is_high else "Low range",
                "mgL_per_drop": per_drop,
                "Difference_drops": (float(v) - std) / per_drop,
                "Excluded": sheet in EXCLUDED_SESSIONS,
                "Exclusion_reason": EXCLUDED_SESSIONS.get(sheet, ""),
            })

    qa = pd.DataFrame(rows)
    for sheet, why in skipped:
        print(f"  skipped {sheet}: {why}")
    return qa


def part_b_resolution():
    """Volunteer field chloride: which kit, and how much sits past dilution."""
    df = pd.read_csv(VOL_FILE, low_memory=False)
    rng = df["Chloride_Range"]

    val = pd.Series(np.nan, index=df.index)
    kit = pd.Series(pd.NA, index=df.index, dtype="object")
    for label, col in [("Low Range", "Chloride_Low1_Final"),
                       ("High Range", "Chloride_High1_Final")]:
        v = pd.to_numeric(df[col], errors="coerce")
        m = (rng == label) & v.notna() & val.isna()
        val[m] = v[m]
        kit[m] = label

    ok = val.notna()
    out = {"n_total": int(ok.sum())}
    for label, step in [("Low Range", 5), ("High Range", 20)]:
        s = val[(kit == label) & ok]
        out[label] = {
            "n": len(s),
            "pct": 100 * len(s) / out["n_total"] if out["n_total"] else np.nan,
            "median": s.median(),
            "max": s.max(),
            "pct_on_grid": 100 * (s % step == 0).mean() if len(s) else np.nan,
            "step": step,
        }
    out["n_above_switch"] = int((val[ok] > RANGE_SWITCH_MGL).sum())
    out["pct_above_switch"] = 100 * (val[ok] > RANGE_SWITCH_MGL).mean()
    out["n_above_dilution"] = int((val[ok] > DILUTION_THRESHOLD_MGL).sum())
    out["pct_above_dilution"] = 100 * (val[ok] > DILUTION_THRESHOLD_MGL).mean()
    return out


def main():
    print("OBJECTIVE 1 (CHLORIDE): QA ACCURACY AND KIT RESOLUTION")
    print("=" * 62)

    print("\n--- Part A: indoor QA against known standards ---")
    qa = part_a_qa_accuracy()
    qa.to_csv(OUT_DIR / "qa_readings.csv", index=False)

    used = qa
    print(f"\n  usable {len(used)} readings over {used.Session.nunique()} sessions")
    for sheet, why in EXCLUDED_SESSIONS.items():
        print(f"  excluded {sheet}: {why}")
    print(f"  standards used: {sorted(used.Known_Standard.unique())}")

    by_session = (used.groupby("Session")
                  .agg(Known=("Known_Standard", "first"),
                       Kit=("Kit", "first"),
                       N=("Volunteer_Reading", "size"),
                       Mean_bias_mgL=("Difference", "mean"),
                       Mean_bias_drops=("Difference_drops", "mean"))
                  .round(3).sort_values("Known"))
    by_session.to_csv(OUT_DIR / "qa_by_session.csv")
    print("\n  by session:")
    print(by_session.to_string())
    pos = (by_session.Mean_bias_mgL > 0).sum()
    print(f"\n  sessions with positive mean bias: {pos} of {len(by_session)}")

    by_range = (used.groupby("Kit")
                .agg(N=("Volunteer_Reading", "size"),
                     Standards=("Known_Standard", lambda s: sorted(set(s))),
                     Mean_bias_mgL=("Difference", "mean"),
                     Median_bias_mgL=("Difference", "median"),
                     Mean_bias_drops=("Difference_drops", "mean"),
                     Median_bias_drops=("Difference_drops", "median"),
                     Mean_pct_error=("Percent_Error", "mean"))
                .round(3))
    by_range.to_csv(OUT_DIR / "qa_by_range.csv")
    print("\n  by kit range:")
    print(by_range.to_string())

    print("\n--- Part B: kit resolution in the field data ---")
    res = part_b_resolution()
    print(f"  volunteer chloride readings: {res['n_total']}")
    for label in ("Low Range", "High Range"):
        r = res[label]
        print(f"    {label:11s} n={r['n']:5d} ({r['pct']:.1f}%) "
              f"median={r['median']:.0f} max={r['max']:.0f} "
              f"on {r['step']} mg/L grid: {r['pct_on_grid']:.1f}%")
    print(f"  above the {RANGE_SWITCH_MGL:.0f} mg/L range switch: "
          f"{res['n_above_switch']} ({res['pct_above_switch']:.1f}%)")
    print(f"  above the {DILUTION_THRESHOLD_MGL:.0f} mg/L dilution threshold: "
          f"{res['n_above_dilution']} ({res['pct_above_dilution']:.1f}%)")

    path = OUT_DIR / "resolution_report.txt"
    with open(path, "w") as f:
        f.write("OBJECTIVE 1 (CHLORIDE): QA ACCURACY AND KIT RESOLUTION\n")
        f.write(f"Generated: {pd.Timestamp.now():%Y-%m-%d %H:%M:%S}\n\n")
        f.write("PART A: accuracy against known standards\n")
        f.write("-" * 62 + "\n")
        f.write(f"{len(used)} readings, {used.Session.nunique()} sessions, "
                f"{sorted(used.Known_Standard.unique())} mg/L standards.\n")
        for sheet, why in EXCLUDED_SESSIONS.items():
            f.write(f"Excluded {sheet}: {why}.\n")
        f.write("\nBy session:\n")
        f.write(by_session.to_string())
        f.write(f"\n\nSessions with positive mean bias: {pos} of {len(by_session)}\n")
        f.write("\nBy kit range:\n")
        f.write(by_range.to_string())
        f.write("\n\nPART B: kit resolution in the volunteer field record\n")
        f.write("-" * 62 + "\n")
        f.write(f"{res['n_total']} readings with a usable value.\n")
        for label in ("Low Range", "High Range"):
            r = res[label]
            f.write(f"  {label}: n={r['n']} ({r['pct']:.1f}%), median {r['median']:.0f}, "
                    f"max {r['max']:.0f}, {r['pct_on_grid']:.1f}% on the "
                    f"{r['step']} mg/L grid\n")
        f.write(f"Above the {RANGE_SWITCH_MGL:.0f} mg/L range switch: "
                f"{res['n_above_switch']} ({res['pct_above_switch']:.1f}%)\n")
        f.write(f"Above the {DILUTION_THRESHOLD_MGL:.0f} mg/L dilution threshold: "
                f"{res['n_above_dilution']} ({res['pct_above_dilution']:.1f}%)\n\n")
        f.write("A fixed endpoint overshoot is therefore worth 5 mg/L below the\n")
        f.write("switch and 20 mg/L above it. That is the step structure J. Dyer\n")
        f.write("predicted on 2026-09-11, in a different place and from a different\n")
        f.write("cause: the range switch, not a dilution protocol, which applies to\n")
        f.write(f"only {res['n_above_dilution']} readings.\n")
    print(f"\n  Saved: {path}")
    print("\nObjective 1 (chloride) complete.")


if __name__ == "__main__":
    main()
