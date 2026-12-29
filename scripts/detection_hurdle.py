#!/usr/bin/env python3
"""
Two-part (hurdle) treatment for the censored parameters, nitrate and phosphorus.

WHY THIS EXISTS
---------------
The volunteer nitrate strip records 0 below its first chart step of 0.5 mg/L
(55.6% of readings). The Rotating Basin instrument resolves to 0.02 and reports
real values there. The log transform in statewide_lme.py drops every zero, so
the uncorrected model compared volunteer DETECTIONS against the professional
FULL RANGE and returned a spurious 6.19x volunteer-high result.

statewide_lme.py now applies a common detection floor to both arms, which
removes that bias. But a floor alone is only half a model. It answers "among
visits where both methods can measure, how do they differ?" and silently
discards the other question, which is arguably the more useful one for a paper
about whether volunteer data is usable: "how often does each method see the
analyte at all?"

This script fits part one. Part two is the floored model already produced by
statewide_lme.py.

  Part 1  P(value >= floor) ~ IsVolunteer + season + longitude + (1|Site)
          A common yardstick is used for both arms: the VOLUNTEER method's
          floor. Asking "how often does each method report at least 0.5 mg/L"
          is answerable for both; asking about each method's own limit is not,
          because the limits differ by more than an order of magnitude.

  Part 2  log(value) ~ IsVolunteer + ... among observations >= floor.
          Already fitted in statewide_lme.py.

A NOTE ON THE PROFESSIONAL NON-DETECTS
--------------------------------------
WQP records flagged ResultDetectionConditionText = "Not Detected" carry a blank
ResultMeasureValue and are dropped by load_professional(). For nitrate that is
16.3% of the Rotating Basin record, all with a stated detection limit (median
0.02). Dropping them makes the professional arm look like it always detects,
which is false and biases part one badly. This script recovers them and codes
them as below-floor, which is what they are: their detection limit is far below
the 0.5 yardstick, so a professional non-detect is unambiguously < 0.5.

Full-model output goes to data/outputs/detection_hurdle/.
"""

import warnings
warnings.filterwarnings("ignore")

import sys
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statewide_lme as S

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "data" / "outputs" / "detection_hurdle"


def load_professional_with_nondetects(param_key):
    """
    load_professional() but retaining records flagged as non-detect.

    Those rows are returned with Value = 0.0 and Detected = False. Every other
    row keeps its measured value and Detected = True. The floor comparison then
    treats a professional non-detect as below the volunteer floor, which it is:
    the professional detection limit is roughly 0.02 against a 0.5 yardstick.
    """
    import yaml
    with open(PROJECT_ROOT / "config" / "config.yaml") as f:
        config = yaml.safe_load(f)
    pro_orgs = set(config.get("organizations", {}).get("rotating_basin", []))
    cfg = S.PARAM_CONFIG[param_key]
    df = pd.read_csv(PROJECT_ROOT / "data" / cfg["pro_file"], low_memory=False)

    if "ActivityLocation/LatitudeMeasure" in df.columns:
        df = df.rename(columns={
            "ActivityLocation/LatitudeMeasure": "LatitudeMeasure",
            "ActivityLocation/LongitudeMeasure": "LongitudeMeasure"})
    df["ActivityStartDate"] = pd.to_datetime(df["ActivityStartDate"], errors="coerce")
    df["ResultMeasureValue"] = pd.to_numeric(df["ResultMeasureValue"], errors="coerce")
    df["LatitudeMeasure"] = pd.to_numeric(df["LatitudeMeasure"], errors="coerce")
    df["LongitudeMeasure"] = pd.to_numeric(df["LongitudeMeasure"], errors="coerce")
    if pro_orgs and "OrganizationIdentifier" in df.columns:
        df = df[df["OrganizationIdentifier"].isin(pro_orgs)].copy()

    nd = df.get("ResultDetectionConditionText", pd.Series(index=df.index, dtype=object)) \
           .astype(str).str.contains("Not Detected", na=False)
    df["Detected"] = ~nd
    df.loc[nd, "ResultMeasureValue"] = 0.0

    df = df.dropna(subset=["ResultMeasureValue", "ActivityStartDate",
                           "LatitudeMeasure", "LongitudeMeasure"])
    # keep detections inside the sanity range; non-detects bypass it (they are 0)
    keep = df["Detected"] & df["ResultMeasureValue"].between(cfg["valid_min"], cfg["valid_max"])
    df = df[keep | ~df["Detected"]].copy()

    df = df.rename(columns={"MonitoringLocationIdentifier": "Site",
                            "ActivityStartDate": "Date",
                            "ResultMeasureValue": "Value",
                            "LongitudeMeasure": "Longitude",
                            "LatitudeMeasure": "Latitude"})
    df["Year"] = df["Date"].dt.year
    df["ObserverType"] = "Professional"
    return df[["Site", "Date", "Value", "Longitude", "Latitude", "Year",
               "ObserverType", "Detected"]].copy()


def run(param_key):
    cfg = S.PARAM_CONFIG[param_key]
    floor = cfg.get("detection_floor")
    if floor is None:
        floor = 0.5 if param_key == "nitrate" else 0.05
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    vol = S.load_volunteer(param_key)
    vol["Detected"] = vol["Value"] > 0
    pro = load_professional_with_nondetects(param_key)
    vol, pro, y0, y1 = S.truncate_to_overlap(vol, pro)

    d = pd.concat([vol, pro], ignore_index=True)
    d = d.dropna(subset=["Value", "Longitude", "Date"]).copy()
    d = S.add_covariates(d)
    d["IsVolunteer"] = (d["ObserverType"] == "Volunteer").astype(int)
    d["AboveFloor"] = (d["Value"] >= floor).astype(int)
    d["c"] = 1

    lines = []
    def out(s=""):
        print(s); lines.append(s)

    out("=" * 72)
    out(f"DETECTION HURDLE: {cfg['label']} ({cfg['units']})")
    out(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    out(f"Analysis window: {y0}-{y1}    Common yardstick: {floor} {cfg['units']}")
    out("=" * 72)
    out()
    out("PART 1 - how often does each method report at or above the yardstick?")
    out()
    for g, lab in [(1, "Volunteer"), (0, "Professional")]:
        s = d[d.IsVolunteer == g]
        nd = (~s["Detected"]).sum()
        out(f"  {lab:<13} n={len(s):>6}   at/above {floor}: {int(s.AboveFloor.sum()):>6} "
            f"({s.AboveFloor.mean():.1%})   non-detect: {nd:,} ({nd/len(s):.1%})")
    out()

    F = "AboveFloor ~ IsVolunteer + JulianSin + JulianCos + Longitude"
    try:
        m = smf.logit(F, data=d).fit(disp=0)
        co, se = m.params["IsVolunteer"], m.bse["IsVolunteer"]
        lo, hi = co - 1.96 * se, co + 1.96 * se
        out(f"  Logistic, {F}")
        out(f"    IsVolunteer  {co:+.3f}  (SE {se:.3f})  p={m.pvalues['IsVolunteer']:.3g}")
        out(f"    odds ratio   {np.exp(co):.3f}   95% CI [{np.exp(lo):.3f}, {np.exp(hi):.3f}]")
        out()
        if np.exp(co) > 1:
            out(f"    Volunteers report at/above {floor} {np.exp(co):.2f}x as often as")
            out("    professionals, after season and longitude.")
        else:
            out(f"    Volunteers report at/above {floor} {1/np.exp(co):.2f}x LESS often")
            out("    than professionals, after season and longitude.")
    except Exception as e:
        out(f"  logistic fit failed: {e}")

    out()
    out("PART 2 - among observations at or above the yardstick, the magnitude")
    out("  difference is the floored model in statewide_lme.py; see")
    out(f"  data/outputs/statewide_lme/{param_key}/lme_summary_full_statewide.txt")
    out()
    out("READING THE TWO TOGETHER")
    out("  Part 1 is a statement about the METHODS: how often each one sees the")
    out("  analyte at a common threshold. Part 2 is a statement about AGREEMENT")
    out("  where both can measure. Reporting only part 2, as a floored model")
    out("  alone does, understates the difference between the two programmes;")
    out("  reporting only the uncensored fit, as the August analysis did,")
    out("  conflates the two and inflates the apparent bias.")

    p = OUT_DIR / f"{param_key}_hurdle.txt"
    p.write_text("\n".join(lines) + "\n")
    print(f"\n  Saved: {p}")


if __name__ == "__main__":
    for pk in (sys.argv[1:] or ["nitrate", "phosphorus"]):
        run(pk)
        print()
