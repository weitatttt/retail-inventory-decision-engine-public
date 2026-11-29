# Evaluation summary

## Data and chronology

599 store-product pairs, 67 stores, 297 products, 157 weekly historical observations per pair (94,043 cells), 2021-04-12 through 2024-04-08. Zero share 43.19%; 11.18% false end-stock flags, all coincident with zero sales. End-stock flags do not prove full-week availability or the quantity of lost demand. The common sales history expands one week per decision. The final eight weeks run 2024-04-15 through 2024-06-03; scored weeks 3–8 only.

Historical episodes E1–E3 are development; E4–E6 reused validation for family selection. Parameters selected on development only. Final evaluation was reserved from model selection; official benchmark outcomes were known for protocol verification. See `config/stage1_protocol.json` for exact dates. Forecasts receive only the sales/flags prefix and prior inventory state. Future perturbation checks: 360 + 120 + 36 + 60 across stages (overlapping tests, not independent statistical samples).

## Final comparison

| Policy | Score | Holding | Lost units | Fill rate |
|---|---:|---:|---:|---:|
| Official benchmark | €4,334.00 | €3,256.00 | 1,078 | 89.75% |
| Frozen arrival projection | €3,793.60 | €2,221.60 | 1,572 | 85.05% |
| Official-style check | €4,334.00 | €3,256.00 | 1,078 | 89.75% |
| 3-week coverage | €3,901.00 | €1,755.00 | 2,146 | 79.59% |
| Net-demand quantile | €3,865.80 | €2,141.80 | 1,724 | 83.61% |
| Expected arrival | €3,750.20 | €1,818.20 | 1,932 | 81.63% |

All six policies had the same demand proxy (10,516 units scored) and €913.80 setup cost. Frozen primary saves €1,034.40 holding cost but incurs €494 additional shortage cost, net €540.40. Mean weekly ending stock declines 31.77%. The expected-arrival alternative is cheaper by €43.40 but has lower fill; it remains a comparator. Official-style reproduction exactly matches the benchmark. No post-test switching.

| Scored week | Benchmark | Primary | Primary − benchmark |
|---|---:|---:|---:|
| 2024-04-29 | €784.80 | €645.40 | €-139.40 |
| 2024-05-06 | €915.40 | €851.20 | €-64.20 |
| 2024-05-13 | €733.20 | €740.60 | €+7.40 |
| 2024-05-20 | €603.20 | €537.20 | €-66.00 |
| 2024-05-27 | €604.00 | €521.00 | €-83.00 |
| 2024-06-03 | €693.40 | €498.20 | €-195.20 |

Group 9 accounts for 752 of 1,572 frozen-policy lost units; group 12 has 66.82% fill. These anonymous group labels have no known product descriptions. Prioritise service review of these groups before any deployment, rather than changing this held-out policy.

## Robustness (historical, reused validation)

| Scenario | Benchmark-style cost | Primary cost |
|---|---:|---:|
| Observed sales | €17,445.20 | €15,747.40 |
| Adjusted demand proxy | €17,228.80 | €15,541.80 |
| Doubled adjustment | €17,214.40 | €15,660.60 |
| One-week lead | €15,056.20 | €14,001.20 |
| Three-week lead | €20,484.20 | €18,073.40 |
| 4-week warmup | €17,492.80 | €15,769.40 |
| 12-week warmup | €17,457.60 | €15,742.20 |

At €2 per lost unit (fixed-action repricing), historical observed-sales cost is €23,146.20 for benchmark-style versus €23,290.40 for the primary: the cost advantage reverses. This is not reoptimisation. Lead changes adapt the policy and number of orders; compare within each scenario, not across lead times. Demand stress is hypothetical, not a reconstruction of true lost demand. No uncertainty intervals for savings or causal claims are made. The nominal 80% empirical forecast intervals covered approximately 86–88% of observed sales across horizons on reused validation; true-demand calibration is not established.

## Evidence and reproducibility

Stage 4 freeze hash: `6b2aadf785d2173cfae64715fbd418f065661ef671c5019c99c66f28024be6ba`. Independent integer-tick transition checker agrees with every official state cell, repeated replay agrees, and the CSV orders rescore identically. Stage 5A checked 43 CSV hashes and six full 599-row exports. Source archive SHA is documented in the README. Stage 4 actual Windows execution used Python 3.13.14, NumPy 2.3.5, pandas 2.2.3. Results here are aggregate, manually scoped from the reviewed run; no raw records included.

## Limitations

This is a public-data retrospective held-out replay under a declared protocol, not a blind competition entry or prospective deployment. The €1 shortage penalty is not a measured real margin. Historical initial inventory is unavailable; eight-week simulated warmup is a modeling choice. The primary is a heuristic, not a globally optimal multi-period solution. Service targets, capacity, business margins, supplier reliability and new-demand monitoring would need live-business validation. The private planner's risk and alternative costs are empirical arrival-week estimates, not actual outcomes or full-horizon savings.
