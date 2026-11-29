# Historical baseline protocol (v1)

## Evidence from Stage 0B (actual Windows report, 29 Nov 2026)

The archive hash and historical input hashes match the pinned source. All 13 CSVs have 599 unique rows and no missing cells. Sales prefix consistency, ordered keys and hierarchy checks passed. Official benchmark: EUR 4,334.0 in weeks 3–8; EUR 913.8 setup. Independent state/cost reconciliation and second official replay passed. Runtime for the official policy replay: 0.276 s (not full setup time). Use only with citation; public redistribution excluded. No final policy has been fitted.

## Predeclared experiment

`config/stage1_protocol.json` defines six non-overlapping 16-week blocks (8 warmup + 8 episode weeks), starting after 61 historical weeks. First three episodes select policy settings; last three evaluate them chronologically. For each episode start from zero stock and pipeline eight weeks earlier, apply a common fixed 13-week raw mean / 3-week coverage policy, then give all candidates identical initial state for a given demand scenario. Eight weeks is a pragmatic warmup, not observed inventory or a proof of stationarity. First two episode weeks are unscored; six decisions with arrivals two weeks later; no orders in the final two weeks. At each decision the forecast sees original historical sales and stock flags strictly before that week and its own state. The simulator receives that week's proxy demand separately. One cost tick = EUR 0.20; one lost unit = five ticks. No in-transit holding cost or terminal salvage. Aggregate costs by exact integer ticks.

Compare four forecasting families: raw trailing mean, flag-masked trailing mean, pooled ISO-week seasonal masked mean, and 52-week seasonal naive. The first three use 4, 13, or 26 weeks; all use coverage 2.5, 3, 3.5, 4, 4.5, or 5 weeks (fractional coverage weights the next forecast week). 60 configurations. Orders use rounded nonnegative target minus on-hand and pipeline. The historical official-style policy fixes seasonal masked mean at 13 weeks and 4 weeks coverage. It is an independent analogue, not the original benchmark code: neutral fallback for zero/missing seasonal factors; recent unmasked mean fallback when all flags in the window are false. Seasonal naive is a 52-week lag. None of these fallback choices uses final data.

Select the minimum total cost on the observed-sales development episodes, one winner per family, and overall winner; deterministic tie-break by smaller coverage then window then name. Lock inputs/config/code before selection; persist winning settings before scoring later episodes. No validation grid search. Report the frozen policies on both observed-sales and stress scenarios. The stress scenario replaces flagged weeks with at least a rounded mean of the preceding 13 weeks that were marked in stock (zero if none), while policy observations remain actual sales/flags. This is a hypothetical demand sensitivity, not an estimate of known lost demand. Since all false flags coincide with zero sales in this dataset, conditioning on flags can select away zero weeks; masked means are not guaranteed unbiased. True flags do not guarantee no intraperiod lost sales.

Report holding and shortage costs, lost units, demand-weighted fill rate (null if zero demand), total orders and mean weekly ending stock across scored weeks; orders are for the six decision rounds. Compare episode costs as well as totals; episodes share overlapping training prefixes and are not statistically independent. Do not claim realised savings or use a naive significance test.

The final official episode (15 Apr–3 Jun 2024) is not read by Stage 1. Historical validation will be used for diagnostics in subsequent development, so it is not a permanently untouched test set. Final benchmark outcomes are publicly known and must not guide tuning. The final policy will be locked before a separately controlled retrospective replay. Stage 1 tests altered-future and prefix invariance on all 60 candidates in the first development episode (360 cutoffs); more tests will be needed for future policy families and final replay.

## Research basis

- Hyndman and Athanasopoulos, *Forecasting: Principles and Practice*, time-series cross-validation: https://otexts.com/fpp3/tscv.html — rolling origins keep forecast information chronological.
- van Jaarsveld and Arts (2024), *Projected Inventory-Level Policies for Lost Sales Inventory Systems*, DOI 10.1287/opre.2021.0032 — motivates later testing of arrival-projected policies; their theoretical regimes do not establish optimality here.
- Vandeput (2025), VN2 Inventory Planning Challenge, https://supchains.com/vn2-inventory-competition/ — official data and protocol; original archive not included.

## Run

From project root run `.\.venv\Scripts\python.exe scripts/historical_baselines.py`. Uses existing pinned virtual environment; no new dependencies. Outputs `outputs/private/stage1_report.json` plus selection lock, development grid and episode metrics in `outputs/private/stage1/`. If a lock differs, stop rather than overwriting. Do not share original data or third-party code.
