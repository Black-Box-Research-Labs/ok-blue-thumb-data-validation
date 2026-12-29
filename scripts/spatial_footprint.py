#!/usr/bin/env python3
"""
Statewide Spatial and Temporal Footprint Analysis
==================================================
Compares the Blue Thumb volunteer monitoring network (from OCC ArcGIS FeatureServer)
against the professional monitoring network (from WQP) to determine:

  1. Site count and geographic distribution of each network
  2. Temporal range and year-by-year coverage of each network
  3. The analysis window: years where BOTH networks have data and the
     longitudinal ranges overlap

This is the preliminary deliverable before the GLMM redesign. It answers Joey's
instruction to "truncate the data to ensure that each year is represented by both
data sources, and that the data completely overlap longitudinally."

Inputs:
  data/raw/arcgis_volunteer_all_params.csv   (Blue Thumb, ArcGIS pull)
  data/processed/professional_chloride.csv   (WQP statewide professional)

Output:
  data/outputs/spatial_footprint/footprint_report.txt
  data/outputs/spatial_footprint/site_coverage.csv
  data/outputs/spatial_footprint/year_coverage.csv
"""

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = DATA_DIR / "outputs" / "spatial_footprint"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------

def load_volunteer():
    path = DATA_DIR / "raw" / "arcgis_volunteer_all_params.csv"
    df = pd.read_csv(path, low_memory=False)
    df["day"] = pd.to_datetime(df["day"], errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    df = df.dropna(subset=["day", "lat", "lon"])
    df["Year"] = df["day"].dt.year
    df["ObserverType"] = "Volunteer"
    return df


def load_professional():
    path = DATA_DIR / "processed" / "professional_chloride.csv"
    df = pd.read_csv(path, low_memory=False)
    df["ActivityStartDate"] = pd.to_datetime(df["ActivityStartDate"], errors="coerce")
    df = df.dropna(subset=["ActivityStartDate", "LatitudeMeasure", "LongitudeMeasure"])
    df = df.rename(columns={
        "ActivityStartDate": "day",
        "LatitudeMeasure": "lat",
        "LongitudeMeasure": "lon",
        "MonitoringLocationIdentifier": "SiteID",
    })
    df["Year"] = df["day"].dt.year
    df["ObserverType"] = "Professional"
    return df


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def site_summary(vol, pro):
    """Per-site summary: first visit, last visit, record count, lat/lon."""
    def summarize(df, site_col):
        return (
            df.groupby(site_col)
            .agg(
                lat=("lat", "first"),
                lon=("lon", "first"),
                first_visit=("day", "min"),
                last_visit=("day", "max"),
                n_records=("day", "count"),
            )
            .reset_index()
        )

    vol_sites = summarize(vol, "WBIDName")
    vol_sites["ObserverType"] = "Volunteer"
    vol_sites = vol_sites.rename(columns={"WBIDName": "SiteID"})

    pro_sites = summarize(pro, "SiteID")
    pro_sites["ObserverType"] = "Professional"

    return pd.concat([vol_sites, pro_sites], ignore_index=True)


def year_coverage(vol, pro):
    """Records per year for each network."""
    vol_yr = vol.groupby("Year").agg(
        vol_records=("day", "count"),
        vol_sites=("WBIDName", "nunique"),
    )
    pro_yr = pro.groupby("Year").agg(
        pro_records=("day", "count"),
        pro_sites=("SiteID", "nunique"),
    )
    combined = vol_yr.join(pro_yr, how="outer").fillna(0).astype(int)
    combined["both_present"] = (combined["vol_records"] > 0) & (combined["pro_records"] > 0)
    return combined


def longitudinal_overlap(vol, pro):
    """Compute the longitudinal range of each network and their intersection."""
    vol_lon = (vol["lon"].min(), vol["lon"].max())
    pro_lon = (pro["lon"].min(), pro["lon"].max())
    overlap = (max(vol_lon[0], pro_lon[0]), min(vol_lon[1], pro_lon[1]))
    overlap_valid = overlap[0] < overlap[1]
    return vol_lon, pro_lon, overlap if overlap_valid else None


def recommend_window(yr_cov):
    """
    Recommend the analysis window: years where both networks have data.
    Also flags the longitudinal truncation needed.
    """
    both = yr_cov[yr_cov["both_present"]]
    if both.empty:
        return None, None
    return int(both.index.min()), int(both.index.max())


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------

def plot_site_map(sites_df):
    """Scatter map of all volunteer and professional monitoring sites."""
    fig, ax = plt.subplots(figsize=(12, 7))

    pro = sites_df[sites_df["ObserverType"] == "Professional"]
    vol = sites_df[sites_df["ObserverType"] == "Volunteer"]

    ax.scatter(pro["lon"], pro["lat"], c="#4CAF50", s=12, alpha=0.5,
               label=f"Professional ({len(pro):,} sites)", edgecolors="none", zorder=2)
    ax.scatter(vol["lon"], vol["lat"], c="#2196F3", s=30, alpha=0.8,
               label=f"Blue Thumb Volunteer ({len(vol):,} sites)", edgecolors="black",
               linewidths=0.3, zorder=3)

    ax.set_xlabel("Longitude", fontsize=11)
    ax.set_ylabel("Latitude", fontsize=11)
    ax.set_title("Oklahoma Stream Monitoring Networks: Site Footprint\n"
                 "Blue Thumb (volunteer) vs. WQP Professional", fontsize=13, fontweight="bold")
    ax.legend(fontsize=10)
    ax.set_xlim(-103.5, -93.5)
    ax.set_ylim(33.0, 37.5)
    ax.grid(True, alpha=0.3, linewidth=0.5)

    path = OUTPUT_DIR / "site_map.png"
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved: {path}")
    return path


def plot_year_coverage(yr_cov):
    """Bar chart showing records per year for each network."""
    fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharex=True)

    years = yr_cov.index
    width = 0.6

    ax = axes[0]
    bars = ax.bar(years, yr_cov["vol_records"], color="#2196F3", alpha=0.8, width=width)
    ax.set_ylabel("Volunteer Records", fontsize=10)
    ax.set_title("Blue Thumb Volunteer Records per Year (ArcGIS FeatureServer)",
                 fontsize=11, fontweight="bold")
    ax.grid(axis="y", alpha=0.3)
    # Mark years with no professional data
    no_pro = yr_cov[yr_cov["pro_records"] == 0].index
    for y in no_pro:
        if y in years:
            ax.axvspan(y - 0.5, y + 0.5, color="red", alpha=0.08)

    ax2 = axes[1]
    ax2.bar(years, yr_cov["pro_records"], color="#4CAF50", alpha=0.8, width=width)
    ax2.set_ylabel("Professional Records", fontsize=10)
    ax2.set_xlabel("Year", fontsize=10)
    ax2.set_title("Professional Records per Year (WQP Oklahoma Chloride)",
                  fontsize=11, fontweight="bold")
    ax2.grid(axis="y", alpha=0.3)

    # Shade overlap window
    overlap_years = yr_cov[yr_cov["both_present"]].index
    if len(overlap_years):
        for ax_ in axes:
            ax_.axvspan(overlap_years.min() - 0.5, overlap_years.max() + 0.5,
                        color="#FFF9C4", alpha=0.5, zorder=0, label="Both present")

    fig.suptitle("Temporal Coverage: Volunteer vs. Professional Networks",
                 fontsize=13, fontweight="bold")
    plt.tight_layout()
    path = OUTPUT_DIR / "year_coverage.png"
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved: {path}")
    return path


def plot_longitude_distribution(vol, pro):
    """Histogram of site longitudes for each network."""
    fig, ax = plt.subplots(figsize=(12, 5))

    vol_lons = vol.groupby("WBIDName")["lon"].first()
    pro_lons = pro.groupby("SiteID")["lon"].first()

    bins = np.arange(-103.5, -93.5, 0.5)
    ax.hist(pro_lons, bins=bins, alpha=0.6, color="#4CAF50",
            label=f"Professional ({len(pro_lons):,} sites)", density=True)
    ax.hist(vol_lons, bins=bins, alpha=0.7, color="#2196F3",
            label=f"Volunteer ({len(vol_lons):,} sites)", density=True)

    ax.set_xlabel("Longitude", fontsize=11)
    ax.set_ylabel("Site Density", fontsize=11)
    ax.set_title("West-East Longitude Distribution of Monitoring Sites",
                 fontsize=13, fontweight="bold")
    ax.legend(fontsize=10)
    ax.grid(axis="y", alpha=0.3)

    # Mark the volunteer lon range
    ax.axvline(vol_lons.min(), color="#2196F3", linestyle="--", linewidth=1, alpha=0.7)
    ax.axvline(vol_lons.max(), color="#2196F3", linestyle="--", linewidth=1, alpha=0.7)

    path = OUTPUT_DIR / "longitude_distribution.png"
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved: {path}")
    return path


# ---------------------------------------------------------------------------
# Text report
# ---------------------------------------------------------------------------

def write_report(vol, pro, sites_df, yr_cov, vol_lon, pro_lon, overlap_lon,
                 window_start, window_end):
    path = OUTPUT_DIR / "footprint_report.txt"
    with open(path, "w") as f:
        def w(line=""):
            f.write(line + "\n")

        w("=" * 70)
        w("STATEWIDE SPATIAL AND TEMPORAL FOOTPRINT REPORT")
        w("Inputs: ArcGIS FeatureServer (volunteer) | WQP (professional)")
        w("=" * 70)

        w()
        w("1. NETWORK OVERVIEW")
        w("-" * 40)
        vol_sites = sites_df[sites_df["ObserverType"] == "Volunteer"]
        pro_sites = sites_df[sites_df["ObserverType"] == "Professional"]

        w(f"  Blue Thumb Volunteer (ArcGIS FeatureServer):")
        w(f"    Sites:        {len(vol_sites):,}")
        w(f"    Records:      {len(vol):,}")
        w(f"    Date range:   {vol['day'].min().date()} to {vol['day'].max().date()}")
        w(f"    Lon range:    {vol_lon[0]:.3f} to {vol_lon[1]:.3f}")
        w(f"    Lat range:    {vol['lat'].min():.3f} to {vol['lat'].max():.3f}")

        w()
        w(f"  Professional (WQP Oklahoma Chloride):")
        w(f"    Sites:        {len(pro_sites):,}")
        w(f"    Records:      {len(pro):,}")
        w(f"    Date range:   {pro['day'].min().date()} to {pro['day'].max().date()}")
        w(f"    Lon range:    {pro_lon[0]:.3f} to {pro_lon[1]:.3f}")
        w(f"    Lat range:    {pro['lat'].min():.3f} to {pro['lat'].max():.3f}")

        w()
        w("2. TEMPORAL OVERLAP")
        w("-" * 40)
        w()
        w("  Year   Vol_Records  Vol_Sites  Pro_Records  Pro_Sites  Both?")
        for yr, row in yr_cov.iterrows():
            marker = "  <--" if row["both_present"] else ""
            w(f"  {yr}   {row['vol_records']:>11,}  {row['vol_sites']:>9,}  "
              f"{row['pro_records']:>11,}  {row['pro_sites']:>9,}  "
              f"{'YES' if row['both_present'] else 'no'}{marker}")

        w()
        if window_start:
            w(f"  RECOMMENDED ANALYSIS WINDOW: {window_start} – {window_end}")
            window_vol = vol[vol["Year"].between(window_start, window_end)]
            window_pro = pro[pro["Year"].between(window_start, window_end)]
            w(f"    Volunteer in window: {len(window_vol):,} records, "
              f"{window_vol['WBIDName'].nunique()} sites")
            w(f"    Professional in window: {len(window_pro):,} records, "
              f"{window_pro['SiteID'].nunique()} sites")
        else:
            w("  WARNING: No years have data from both networks.")

        w()
        w("3. LONGITUDINAL OVERLAP")
        w("-" * 40)
        w(f"  Volunteer lon range: {vol_lon[0]:.3f} to {vol_lon[1]:.3f}")
        w(f"  Professional lon range: {pro_lon[0]:.3f} to {pro_lon[1]:.3f}")
        if overlap_lon:
            w(f"  Overlap: {overlap_lon[0]:.3f} to {overlap_lon[1]:.3f}")
            # Sites in overlap
            vol_in = vol[vol["lon"].between(overlap_lon[0], overlap_lon[1])]
            pro_in = pro[pro["lon"].between(overlap_lon[0], overlap_lon[1])]
            w(f"  Volunteer sites in lon overlap: {vol_in['WBIDName'].nunique()}")
            w(f"  Professional sites in lon overlap: {pro_in['SiteID'].nunique()}")
        else:
            w("  WARNING: Networks do not overlap longitudinally.")

        w()
        w("4. NOTES FOR REDESIGN")
        w("-" * 40)
        w("  - Professional data thins sharply after 2021 in the current WQP pull.")
        w("    Joey is supplying a full statewide QA cycle — that may change this.")
        w("  - Volunteer network is concentrated in eastern OK (urban/suburban streams).")
        w("  - Professional network covers the full state including western OK.")
        w("  - Joey's instruction: truncate so both sources overlap temporally AND")
        w("    longitudinally; subsample professional down to match Blue Thumb N.")

    print(f"  Saved: {path}")
    return path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 70)
    print("STATEWIDE SPATIAL FOOTPRINT ANALYSIS")
    print("=" * 70)

    print("\nLoading data...")
    vol = load_volunteer()
    pro = load_professional()
    print(f"  Volunteer: {len(vol):,} records, {vol['WBIDName'].nunique()} sites")
    print(f"  Professional: {len(pro):,} records, {pro['SiteID'].nunique()} sites")

    print("\nBuilding site summary...")
    sites_df = site_summary(vol, pro)
    sites_df.to_csv(OUTPUT_DIR / "site_coverage.csv", index=False)
    print(f"  Saved: {OUTPUT_DIR}/site_coverage.csv")

    print("\nBuilding year coverage table...")
    yr_cov = year_coverage(vol, pro)
    yr_cov.to_csv(OUTPUT_DIR / "year_coverage.csv")
    print(f"  Saved: {OUTPUT_DIR}/year_coverage.csv")

    vol_lon, pro_lon, overlap_lon = longitudinal_overlap(vol, pro)
    window_start, window_end = recommend_window(yr_cov)

    print("\nPlotting...")
    plot_site_map(sites_df)
    plot_year_coverage(yr_cov)
    plot_longitude_distribution(vol, pro)

    print("\nWriting report...")
    write_report(vol, pro, sites_df, yr_cov, vol_lon, pro_lon, overlap_lon,
                 window_start, window_end)

    print("\n" + "=" * 70)
    print(f"Recommended analysis window: {window_start} – {window_end}")
    if overlap_lon:
        print(f"Longitudinal overlap: {overlap_lon[0]:.3f} to {overlap_lon[1]:.3f}")
    print(f"All outputs: {OUTPUT_DIR}")
    print("=" * 70)


if __name__ == "__main__":
    main()
