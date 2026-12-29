# Precision audit, 2026-11-10

## Verified findings for drafting

Independent reconstruction of the current Part A and D pair-selection rules confirms the absolute-difference and exact-agreement statistics in their existing CSVs. All new work is in this audit directory; no source data, analysis script, or previous output was overwritten. `audit.py` is executable with the repository Python environment. `summary.csv`, `retained_pairs.csv`, and `within_site_summary.csv` preserve aggregate, observation-level, and site-specific results; `provenance.json` records input SHA-256 hashes.

The October 6 outline's statement that BT chloride 2.31 mg/L falls between RB duplicate 1.53 and RB replicate 2.00 mg/L is arithmetically false. The actual unrounded values are 2.309719, 1.527787, and 2.001762 mg/L, respectively. Describe each program separately. Neither the arithmetic ordering nor a pooled comparison establishes method superiority: cohorts, concentrations, site distributions, ranges and analytical resolution differ.

The older manuscript/CLAIMS.md values (BT 2,566 pairs, 1.53 mg/L, 73.2% exact, 97.3% within 5 mg/L) independently reproduce from `arcgis_volunteer_chloride.csv` with nonmissing chloridetest3, chloridetest5 and Chloride_Low1_Final and difference = 5 * abs(test3-test5). They belong to an older low-range cohort, not the current all-parameter/all-range cohort. Current low-range chloride alone is 2,873 pairs and 1.562826 mg/L; high-range is 543 pairs and 6.261510 mg/L; the weighted combined mean is 2.309719 mg/L. Do not replace just one number while retaining old counts or 5 mg/L-only wording. The legacy professional counts 113/114 use a different workbook, `data/2.5 QA Data.xlsx`, rather than the current 550-event workbook.

## Methods suitable for draft

BT: retain each source record with two numeric valid readings for the same parameter. Select the low/high chloride and DO and low/mid/high orthophosphate final concentration columns using the recorded range flag. OP uses the finals corresponding to orthotest3/5, not orthotest1 (background blank). Use pH1/pH2 and nitratetest1/nitratetest2 directly. Reproduce existing inclusive screening ranges: chloride 1–2,000; DO 0–25; nitrate 0–100; OP 0–10 mg/L; pH 4–12. Report pair count, site count, mean and median absolute difference and exact agreement, with range-specific chloride results. The unit is the retained record containing a reading pair, not necessarily an independently verified unique visit. Site is WBIDName. Data span March 23, 2006 through August 31, 2026.

RB: use `qa_rotating_basin_4.4-3.5.xlsx`, pair Routine Sample separately with Field Duplicate and Field Replicate by SAMPLEID, retain complete numeric pairs and apply the same existing parameter screens. Each SAMPLEID maps to one WBID. Provide two independent sets of descriptive results, duplicates as same-sample repeat measurement and replicates as same-site spatial sampling variation that also includes measurement variation, consistent with the supplied study interpretation. The workbook itself gives Type labels, not distance or laboratory handling details; verify protocol descriptions from QAPP/correspondence before claiming exact distance or pure analytical error. Site is WBID. Data span June 11, 2019–April 15, 2025.

Do not call subtraction of mean absolute differences a variance decomposition or isolated stream variance. MAD is not an additive variance component. Routine and repeat measurements share sampling structure, and repeated events at a site are not independent sites. No inferential BT-versus-RB comparison was performed in this audit.

## Results

BT retained pairs; sites; mean absolute difference; exact agreement:
- Chloride: 3,416; 166; 2.309719 mg/L; 72.3068%.
- DO: 3,424; 166; 0.540012 mg/L; 56.7465%.
- OP: 3,421; 166; 0.005259 mg/L; 64.8933%.
- pH: 3,273; 166; 0.025319 pH units; 85.4262%.
- Nitrate: 3,425; 166; 0.033737 mg/L; 96.6423%.
All five median absolute differences are zero. This is descriptive agreement at recorded resolution, not proof of accuracy or regulatory fitness. Per-site pair counts range from 1 to 74 (nitrate maximum 73; pH maximum 71).

RB duplicate pairs; sites; mean and median absolute difference:
- Chloride: 531; 76; 1.527787 and 0.081 mg/L.
- Nitrate: 536; 78; 0.005578 and 0 mg/L.
- OP: 536; 78; 0.000899 and 0.001 mg/L.
- DO: 1; 1; 1.13 and 1.13 mg/L. Insufficient replication for a general precision claim.
- pH: 0; no same-sample duplicate estimate.

RB spatial replicate pairs; sites; mean and median absolute difference:
- Chloride: 533; 76; 2.001762 and 0.100 mg/L.
- DO: 494; 76; 0.346215 and 0.170 mg/L.
- pH: 527; 77; 0.059636 and 0.030 pH units.
- Nitrate: 538; 78; 0.011639 and 0.001 mg/L.
- OP: 538; 78; 0.002424 and 0.001 mg/L.
Site-level retained events range from 1 to 20, or 1–19 for DO spatial replicates. `within_site_summary.csv` supplies each site's result so high-frequency sites need not silently dominate a site-focused analysis.

## Issues to resolve or disclose

1. The RB workbook contains 2,194 rows, 550 unique SAMPLEIDs and 80 WBIDs: 551 Routine Sample rows, 550 Replicates, 548 Duplicates, and 545 Blanks. Not every event has all four types. SAMPLEID 67887 has two Routine Sample rows; target analyte values are identical and only Flow differs (0.26 vs missing). Existing first-value pivot is harmless for these five analytes, but should be disclosed.
2. Chloride filtering drops three complete RB pairs per comparison because values exceed 2,000 mg/L (SAMPLEIDs 62284, 62583, 63135). This shared kit-oriented ceiling is not established here as an RB validity criterion. Unfiltered complete RB chloride duplicates: n=534, MAD=1.875009; spatial replicates: n=536, MAD=2.158468. Treat screened results as reproductions of the existing analysis and disclose this sensitivity; choose the final scientifically justified screening rule before final publication.
3. BT has 29 extra source rows sharing WBIDName/day. Retained pairs still have five extra site/date rows per analyte except pH (four). Two chloride, two DO, three nitrate, one OP and one pH retained rows additionally share identical pair values. Same-day records may be legitimate visits or duplicates; do not silently deduplicate without record-level provenance. Current counts are retained records, not proven unique visits.
4. The existing strict `diff/step <= 1` threshold has floating-point boundary errors. With a 1e-10 tolerance, within-one-modal-step results are chloride 97.3946%, DO 91.6180%, OP 88.5121%, pH 93.6755%, nitrate 99.6204%, not stored DO 91.2%, OP 83.6%, pH 90.4%. Chloride 5/20 mg/L steps are clear, but data-derived modal differences are not independent validation of kit resolution; OP rounded conversions/nonuniform nitrate scale require care. Prefer concentration differences and exact agreement; do not present the modal step as a universal acceptance criterion.
5. CV excludes zero-mean pairs: 1 DO, 673 OP and 1,900 nitrate pairs. This strongly changes the denominator for nitrate. pH is logarithmic and CV has limited interpretability; prefer pH-unit absolute differences. Precision_report's 'non-zero readings only' is inaccurate: positive pair mean is the actual criterion and one member can be zero.
6. Part B is unsuitable evidence for measurement precision: across-time variation includes real environmental changes. It also uses outdated mappings (chloride low-range only, DO high-range only, OP orthotest1 blank) and counts records as visits. Do not use its temporal CV figures, Mann–Whitney tests or volunteer/professional comparisons in the requested three-test manuscript.
7. RB values may encode reporting/detection limits; the workbook does not provide corresponding censor flags. Blanks at 0.25 chloride, 0.01 nitrate and 0.0025 OP cannot automatically be interpreted as measured contamination. Do not claim known-zero accuracy from numeric blanks without reporting-limit metadata.
8. Known-standard QA is a separate test, audited elsewhere. This precision audit does not verify any known-standard accuracy claim. Existing Part C drops zero readings and must not be accepted without its own audit.

## Field-blank correction requested during review

The October 6 claim '545 field blanks, 531 with chloride, all at reporting limit' is false for this workbook. There are indeed 545 Field Blank rows and 531 nonmissing chloride entries. Exactly 528 entries are 0.25 mg/L and three are above both 0.25 and 0.5 mg/L: SAMPLEID 63294, WBID OK311500-01-0110F, March 10 2020, 0.7 mg/L; SAMPLEID 66334, WBID OK121600-03-0510D, January 11 2022, 7.3 mg/L; SAMPLEID 66758, same WBID, February 15 2022, 6.4 mg/L. Median is 0.25 and maximum 7.3 mg/L. See `chloride_blanks_above_025.csv`. The workbook's 29 columns consist of Task, SiteName, WBID, IR_WBID, Latitude, Longitude, SAMPLEID, DateActivityStart, Type, analyte columns, Flow and StreamStage; there is no censor qualifier, reporting-limit or detection-limit column. Without laboratory metadata, 0.25 cannot be declared a reporting limit from this sheet alone; use '528 of 531 recorded values were 0.25 mg/L; three were 0.7–7.3 mg/L.' This is separate from the older 2.5 QA workbook.
