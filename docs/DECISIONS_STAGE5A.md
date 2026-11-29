# Stage 5A — private decision explorer

The Stage 4 frozen primary scored €3,793.60 vs €4,334.00 (12.47% less), with a 4.70 percentage-point fill-rate reduction. Expected-arrival comparator scored €3,750.20 but is not promoted after viewing the final episode. The original winner scored €3,763.20; this is not an official entry or leaderboard placement. No model changes are permitted.

The interface is a generated offline HTML file, chosen to avoid installing a web framework. It contains verified private row-level outputs, uses no external resources, and exports the exact verified order-file content for the selected round irrespective of filters. It must remain in `outputs/private/`. Do not publish it, its exports, or identifiable row-level screenshots. The public repo will contain generator/template and aggregate documentation, not original data, original scripts, or private reports. Publication QA and clean-clone testing are separate from this step.

The planner is a read-only historical explorer: it cannot calculate new orders, accept current inventory, or execute purchasing. The 50% risk filter is a display-only heuristic; empirical risk is not calibrated true-demand probability. Same-state alternative cost estimates refer only to the arrival week. No new policy selection occurs here.
