# TEST storage and25-BP recovery,2026-11-27

This directory archives the exact sources reviewed for the authorized TEST-host recovery. Runtime receipts and final status are in [the dated operation](../../../operations/20261127-testnet-storage-and-25bp). These are case-bound operational controllers, not installation entrypoints.

**Do not replay completed creation, format, migration, registration or financial stages.** Inspect the original case state and immutable transaction IDs first. Keys, signed packets and finalizer safety binaries stay on the server. The ordinary automatic replacement source and budgets remain in `../testnet-auto-replacement-20261119`.

- `cold_migrate_worker.py`: original bounded migration; stopped during a read-only source hash. Its first completed tree remains valid.
- `cold_migrate_worker_r2.py`: resumed only after positive reconciliation; preserves original paths with verified bind mounts. Sparse content uses canonical nonzero1MiB chunk SHA256 bound to offset and file length, alongside full file metadata and internal hardlinks.
- `restore25_worker.py`: original wait-only controller, stopped before any case reservation. `restore25_worker_r2.py`: explicit four-identity one-off, max56004AIC existing TEST bank. Sequential fresh jobs retain the existing per-stage CPU PSI90/native21-15/19strong checks plus a30second observation. Normal automatic CPU80/hourly/daily/lifetime limits remain unchanged. R2 begins once14 fully verified cold bind mounts provide30GiB root reserve; its complete financial state-machine suffix is byte-identical to R1, and the remaining archive continues at its existing bounded priority.
- `audit25_worker.py`: public read-only receipts, health and actual irreversible producer rotation.
- `peak_tps.py`: qualified statistics query changes and30second refresh, with unchanged canonical receipt definitions. `peak_tps.before.py` provides the exact reference.
- `optimize_peak_index.py` and `optimize_peak_queries_r3.py`: historical index creation/qualification controllers. The initial index-plan assertion and two PID-selection refusals are retained in case evidence; source/service changes occurred only in the final qualified attempt.

The explicit restore service used `ExecStopPost=/usr/bin/systemctl start pureeos-auto-replacement-20261119.timer` so the ordinary timer returns after the one-off exits. Neither native binaries nor contracts or quorum/ban rules are changed by this case.

Offline checks: `python3 test_restore25_scope.py`, `python3 test_sparse_content.py`, `python3 test_peak_summary.py`. The source and before-image require only the standard library; scope checks import the reviewed neighboring replacement policy/store modules.

R3 resumes the same four persisted jobs, skips completed jobs and uses a raw CPU PSI read with30second sleep during overload. Active progression polls every15seconds; original financial helpers and all per-stage trust/health checks remain unchanged. This fixes the R2 waiting loop whose full trust/systemd polling every5seconds consumed measurable CPU. R2 was stopped under the shared native-operation lock with the last jobFUNDED and no register packet, before any source change.

`history_refresh.py` is an explicitly ongoing idempotent configuration helper, scheduled every15minutes at5percent of one CPU core. It retains5second search refresh on this pinned TEST Elasticsearch cluster/chain, current indices and templates. No data, shards, replicas, native service or consensus parameter is changed. Existing credentials are used only inside the host and never exported. `install_history_refresh_timer.py` is the completed one-time installation controller and must not be replayed.

`close_restore25_readonly.py` is the completed original-ID reconciliation controller: the final registration was already irreversible and the worker CPU gate delayed only its receipt. Under the shared operation lock it stops the waiting worker, checks the exact original transaction on both sources, updates only receipts/roster and closes the same four jobs. It contains no financial entrypoint call and must never be replayed.

The remaining dated launchers, cloud/blank-volume guards, banned-data cleanup and read-only probes are archived to make the complete authorized TEST operation reviewable. They depend on the operator case and its original markers. All mutation launchers in this completed case are historical only; the `history_refresh.py` recurring helper is the explicit exception. Never replay cloud creation, format, deletion, migration, funding, registration or read-only closure controllers. No credential file, key, signed packet, full private configuration or safety binary is present.
