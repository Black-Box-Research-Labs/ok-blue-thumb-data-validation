#!/usr/bin/env python3
"""
Objective 1: Volunteer Kit Accuracy Against Known Standards
===========================================================
Analyzes Kim Shaw's indoor QA spreadsheet (2016-2026) for OP, pH, nitrate,
and ammonia. Each session tests volunteer kits against a prepared standard
solution of known concentration. Error = volunteer reading - known standard.

Input:  data/raw/kim_qa_results.xlsx
Output: data/outputs/objective1_accuracy/
"""

import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from datetime import datetime
from scipy import stats

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUT_DIR = DATA_DIR / "outputs" / "objective1_accuracy"
OUT_DIR.mkdir(parents=True, exist_ok=True)

QA_FILE = DATA_DIR / "raw" / "kim_qa_results.xlsx"

# ---------------------------------------------------------------------------
# Session metadata: known standard concentration per session/parameter.
# Concentrations parsed from Kim's column header notes.
# Spr 2020-pH,OP is flagged: Kim's own note documents a wheel-read anomaly
# on the OP comparator (read 12 physically vs 9 mathematically), analogous
# to the excluded Spring 2013 chloride session in the existing paper.
# ---------------------------------------------------------------------------
SESSION_META = [
    # Orthophosphate (mg/L as P) — Hach PhosVer3 low-range kit
    {"sheet": "Spr 2026-OP",           "param": "OP",      "known": 0.120, "col": "Orthophosphate", "exclude": False},
    {"sheet": "Spr 2024-pH,OP",        "param": "OP",      "known": 0.060, "col": "OP",             "exclude": False},
    {"sheet": "Fall 2022-Ammonia, OP", "param": "OP",      "known": 0.120, "col": "Orthophosphate", "exclude": False},
    {"sheet": "Spr 2020-pH, OP",       "param": "OP",      "known": 0.060, "col": "OP",             "exclude": True},
    {"sheet": "Spr 2019-OP",           "param": "OP",      "known": 0.088, "col": "OP",             "exclude": False},
    {"sheet": "Spr 2017-OP",           "param": "OP",      "known": 0.100, "col": "OP",             "exclude": False},
    # pH
    {"sheet": "Fall 2025-pH, Nitrate", "param": "pH",      "known": 5.5,   "col": "pH",             "exclude": False},
    {"sheet": "Spr 2024-pH,OP",        "param": "pH",      "known": 10.0,  "col": "pH",             "exclude": False},
    {"sheet": "Spr 2022-pH, Nitrate",  "param": "pH",      "known": 6.0,   "col": "pH",             "exclude": False},
    {"sheet": "Spr 2020-pH, OP",       "param": "pH",      "known": 10.0,  "col": "pH",             "exclude": False},
    {"sheet": "Fall 2018-Ammonia,pH",  "param": "pH",      "known": 6.0,   "col": "pH",             "exclude": False},
    {"sheet": "Fall 2016-pH,Ammonia",  "param": "pH",      "known": 6.0,   "col": "pH",             "exclude": False},
    # Nitrate (mg/L N)
    {"sheet": "Fall 2025-pH, Nitrate", "param": "Nitrate", "known": 8.0,   "col": "NO3-N mg/L",     "exclude": False},
    {"sheet": "Fall 2023-Nitrate",     "param": "Nitrate", "known": 8.0,   "col": "NO3-N mg/L",     "exclude": False},
    {"sheet": "Spr 2022-pH, Nitrate",  "param": "Nitrate", "known": 16.0,  "col": "Nitrate",        "exclude": False},
    {"sheet": "Fall 2019-Nitrate",     "param": "Nitrate", "known": 12.5,  "col": "Nitrate",        "exclude": False},
    {"sheet": "Fall 2017-Nitrate",     "param": "Nitrate", "known": 8.0,   "col": "NO3-N mg/L",     "exclude": False},
    # Ammonia (mg/L N)
    {"sheet": "Fall 2024-Ammonia",     "param": "Ammonia", "known": 0.6,   "col": "Ammonia mg/L",   "exclude": False},
    {"sheet": "Fall 2022-Ammonia, OP", "param": "Ammonia", "known": 0.4,   "col": "Ammonia",        "exclude": False},
    {"sheet": "Fall 2020-Ammonia",     "param": "Ammonia", "known": 0.6,   "col": "Ammonia",        "exclude": False},
    {"sheet": "Fall 2018-Ammonia,pH",  "param": "Ammonia", "known": 0.4,   "col": "NH3-N mg/L",     "exclude": False},
    {"sheet": "Fall 2016-pH,Ammonia",  "param": "Ammonia", "known": 0.6,   "col": "Ammonia mg/L N", "exclude": False},
]

PARAM_UNITS = {
    "OP":      "mg/L as P",
    "pH":      "pH units",
    "Nitrate": "mg/L N",
    "Ammonia": "mg/L N",
}


def load_records():
    xl = pd.ExcelFile(QA_FILE)
    records = []
    for meta in SESSION_META:
        df = xl.parse(meta["sheet"])
        col = meta["col"]
        if col not in df.columns:
            matches = [c for c in df.columns if col.lower() in c.lower()]
            if not matches:
                print(f"  WARNING: col {col!r} not found in {meta['sheet']}")
                continue
            col = matches[0]
        vals = pd.to_numeric(df[col], errors="coerce").dropna()
        vals = vals[vals > 0]
        for v in vals:
            records.append({
                "session": meta["sheet"],
                "param": meta["param"],
                "known": meta["known"],
                "reading": float(v),
                "error": float(v) - meta["known"],
                "pct_error": (float(v) - meta["known"]) / meta["known"] * 100,
                "excluded": meta["exclude"],
            })
    return pd.DataFrame(records)


def summarize(df):
    """Return per-parameter summary (excluding flagged sessions)."""
    rows = []
    for param, grp in df[~df["excluded"]].groupby("param"):
        n = len(grp)
        n_sess = grp["session"].nunique()
        me = grp["error"].mean()
        med = grp["error"].median()
        sd = grp["error"].std()
        se = sd / np.sqrt(n)
        ci95 = se * 1.96
        pct = grp["pct_error"].mean()
        direction = "HIGH" if me > 0 else ("LOW" if me < 0 else "EXACT")
        units = PARAM_UNITS[param]
        rows.append({
            "Parameter": param,
            "Units": units,
            "N": n,
            "Sessions": n_sess,
            "Mean error": round(me, 4),
            "±95% CI": round(ci95, 4),
            "Median error": round(med, 4),
            "SD": round(sd, 4),
            "Mean % error": round(pct, 2),
            "Direction": direction,
        })
    return pd.DataFrame(rows).set_index("Parameter")


def session_table(df):
    return df[~df["excluded"]].groupby(["param", "session", "known"]).agg(
        N=("reading", "count"),
        mean_reading=("reading", "mean"),
        mean_error=("error", "mean"),
        sd=("error", "std"),
    ).round(4)


def plot_accuracy(df, summary):
    params = ["OP", "pH", "Nitrate", "Ammonia"]
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    fig.suptitle("Volunteer Kit Accuracy Against Known Standards\n(Indoor QA sessions, 2016–2026)", fontsize=13)

    for ax, param in zip(axes.flat, params):
        grp = df[(df["param"] == param) & (~df["excluded"])]
        units = PARAM_UNITS[param]
        me = summary.loc[param, "Mean error"]
        ci = summary.loc[param, "±95% CI"]

        ax.hist(grp["error"], bins=30, color="#4C78A8", edgecolor="white", linewidth=0.5)
        ax.axvline(0, color="red", linestyle="--", linewidth=1.5, label="Perfect accuracy")
        ax.axvline(me, color="orange", linestyle="-", linewidth=1.5,
                   label=f"Mean error {me:+.4f}")
        ax.set_title(f"{param} (N={len(grp)}, {grp['session'].nunique()} sessions)")
        ax.set_xlabel(f"Error ({units})")
        ax.set_ylabel("Count")
        ax.legend(fontsize=8)

    plt.tight_layout()
    path = OUT_DIR / "accuracy_by_parameter.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"  Saved: {path}")


def write_report(df, summary, sess_tbl):
    path = OUT_DIR / "accuracy_report.txt"
    excluded = df[df["excluded"]]
    with open(path, "w") as f:
        f.write("OBJECTIVE 1: VOLUNTEER KIT ACCURACY AGAINST KNOWN STANDARDS\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Source: {QA_FILE.name}\n")
        f.write(f"Sessions: 2016–2026  |  Parameters: OP, pH, Nitrate, Ammonia\n")
        f.write(f"Note: DO not present in QA dataset (gap for Objective 1)\n\n")

        if len(excluded) > 0:
            sess_excl = excluded["session"].unique()
            f.write("EXCLUDED SESSIONS (analogous to Spring 2013 chloride exclusion):\n")
            for s in sess_excl:
                param = excluded[excluded["session"] == s]["param"].iloc[0]
                f.write(f"  {s} ({param}): wheel-read anomaly documented in Kim's notes\n")
            f.write("\n")

        f.write("SUMMARY BY PARAMETER\n")
        f.write("=" * 70 + "\n")
        f.write(summary.to_string())
        f.write("\n\n")

        f.write("BY SESSION\n")
        f.write("=" * 70 + "\n")
        f.write(sess_tbl.to_string())
        f.write("\n")

    print(f"  Saved: {path}")
    return path


def main():
    print("Loading Kim's QA data...")
    df = load_records()
    print(f"  {len(df):,} readings across {df['session'].nunique()} sessions")
    print(f"  Excluded sessions: {df[df['excluded']]['session'].nunique()}")
    active = df[~df["excluded"]]
    print(f"  Active: {len(active):,} readings, {active['session'].nunique()} sessions\n")

    summary = summarize(df)
    sess_tbl = session_table(df)

    print("=== ACCURACY SUMMARY (excluded sessions removed) ===")
    print(summary.to_string())
    print()

    print("Building outputs...")
    plot_accuracy(df, summary)
    write_report(df, summary, sess_tbl)
    summary.to_csv(OUT_DIR / "accuracy_summary.csv")
    print("\nObjective 1 complete.")


if __name__ == "__main__":
    main()
