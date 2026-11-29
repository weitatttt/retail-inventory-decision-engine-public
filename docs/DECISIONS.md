# Decision log

1. Use VN2 to evaluate replenishment actions rather than forecast accuracy alone; inspect exact data contract before fitting. Stage 0A filename classification missed date-stamped filenames; Stage 0B corrected the data contract and sliced future flags.
2. Keep the raw archive and official scripts private; pin dependencies and verify source hashes. Original benchmark is run unchanged. No inferred redistribution rights.
3. Split chronological history into three development and three later diagnostic episodes; common simulated warmup, identical proxy demand. Report sensitivity rather than treating missing demand as known.
4. Start with 60 simple policies, then 20 arrival-aware variants. Select family parameters only on development; reused historical validation informs final family selection, not independent confirmation.
5. Freeze deterministic arrival projection (13-week seasonal masked, 1.5 multiplier). No post-final retuning; retain all comparators including a cheaper expected-arrival replay.
6. Private planner is offline, read-only, and includes valid weekly exports. Public demo uses aggregate results and fictional inputs only. No actual row-level screenshot, CSV, source data or official code in release tree.
7. Preserve frozen file bytes with Git attributes. Reproduce using Windows x64 Python 3.13 because the reviewed freeze includes Windows path separators and CSV line endings. Cross-platform full reproduction remains unverified.

Stage snapshots: [0B](STAGE0B.md), [1](DECISIONS_STAGE1.md), [2](DECISIONS_STAGE2.md), [3](DECISIONS_STAGE3.md), [4](DECISIONS_STAGE4.md), [5A](DECISIONS_STAGE5A.md). These describe decisions at the time of each experiment.
