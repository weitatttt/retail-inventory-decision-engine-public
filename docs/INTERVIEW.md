# Two-minute walkthrough and interview preparation

## Walkthrough

1. Explain the decision: a weekly order for each store-product pair arrives two weeks later. A lower forecast error is not necessarily a lower inventory cost.
2. Show the official benchmark (€4,334), frozen result (€3,793.60), and service trade-off (89.75% to 85.05%). These are simulated costs.
3. Open the public demo and vary on-hand stock or an incoming shipment; explain why the order changes. The example is fictional, not a record from the data.
4. Explain how parameters were chosen on three historical development episodes, family choice on reused historical validation, then locked for final replay. Mention the cheaper comparator was not promoted after seeing the score.
5. Explain business recommendation: a cost-sensitive pilot only if service targets are met; examine groups 9 and 12 and test real shortage penalties.

## Worked fictional example

On hand 4, arrival next week 2, arrival in two weeks 1. Forecasts 5, 3, 4. After week 1: max(0, 4+2−5)=1. After week 2: max(0, 1+1−3)=0. Target 1.5×4=6. Order 6 now; arrives before week 3 demand. Lost sales in earlier weeks are not backordered.

## Be ready to explain

- Why did you mask stock flags? They indicate potentially censored sales, not observed lost demand. Compare raw and masked means and report sensitivity.
- Why not select the €3,750.20 comparator? Final results are for evaluation, not model selection. Switching would invalidate the frozen-primary result.
- Why not use ML? The simple seasonal forecast and arrival-aware heuristic were competitive; complexity must earn its place through validation.
- Why not deploy directly? No true-demand observations, real service-level constraints, cost calibration or live supplier data.
- What did you verify? Official score, independent state transitions, date prefixes, future perturbation checks, deterministic replays, order CSV validity and private planner build.

## Resume wording (use only if you can explain the work and your own contribution)

- Developed an AI-assisted, reproducible retail inventory-planning case study covering 599 store-product pairs; evaluated 80 policy configurations and achieved 12.47% lower simulated cost versus the official VN2 benchmark in a frozen retrospective replay, documenting a 4.70 pp fill-rate trade-off.
- Implemented chronological backtesting, independent inventory-state reconciliation, robustness tests and a local decision explorer with 599-row weekly replenishment exports using Python, NumPy and pandas.

Be transparent about AI assistance and distinguish your own review, execution, interpretation and decisions from generated implementation work.
