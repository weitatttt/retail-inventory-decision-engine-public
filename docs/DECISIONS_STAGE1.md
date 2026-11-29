# Decision log addendum — Stage 1 (29 Nov 2026)

- D1: Stage 0B proves the official benchmark and transition mechanics; archive/data hashes retained. No published improvements claimed.
- D2: Six disjoint warmup + evaluation blocks; first three development, last three validation. Dates fixed before policy selection. Final official episode excluded. See config.
- D3: Select by cost in integer ticks on observed-sales development episodes. Freeze settings before evaluating validation; no validation tuning in this run.
- D4: Historical initial states unavailable, so a fixed common warmup is used. Demand proxy sensitivity is not real ground truth.
- D5: No additional libraries; reuse validated pinned NumPy and pandas. Forecast families selected for interpretability and intermittent series. Arrival-aware policies deferred to next stage.
- D6: Do not redistribute third-party materials. Local source archive only. User's project root is the existing OneDrive Desktop Project directory; no relocation in this stage.
