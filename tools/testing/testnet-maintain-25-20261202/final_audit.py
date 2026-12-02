"""Read-only pool, on-chain receipt, and replacement budget verification."""
from pathlib import Path
import json
import sys

ROOT = Path("/opt/pureeos-testnet-cpu-stability-20261119-r1")
sys.path.insert(0, str(ROOT))
from replacement_chain import ChainAdapter, guard
from replacement_policy import MAX_TOTAL_UNITS, FUND_UNITS, RAM_UNITS
from replacement_store import load

which = {"parisinriaai", "seoulkaistai", "mistralcloud"}
jobs = [load(p) for p in sorted((ROOT / "jobs").glob("*/STATE.json"))]
selected = [job for job in jobs if job["replaces"] in which]
assert len(selected)==3 and all(job["stage"] == "COMPLETE" for job in selected)
receipts = []
with ChainAdapter(ROOT) as adapter:
    adapter.trust_checks(retire=False)
    context, _ = adapter.context()
    producers = adapter.table("producersv2")
    maintenance = [row["owner"] for row in adapter.table("bpmaint") if row["state"]==2]
    assert context["eligible"]==25 and context["all_running"] and context["recent"]>=19
    assert context["threshold"]==15 and context["policy_count"]==21
    primary, independent = [guard.rows(port) for port in (8888,8890)]
    assert {n for n,v in primary.items() if v["banned"]} == {n for n,v in independent.items() if v["banned"]}
    for job in selected:
        adapter.verify_original_ban(job)
        assert not primary[job["name"]]["banned"] and primary[job["name"]]["zero_windows"]==0
        for stage in ("create","fund","register"):
            r = job[stage+"_receipt"]
            adapter.verify_receipt(r)
            head = guard.rpc("get_info",port=8890)
            assert head["last_irreversible_block_num"]>=r["block_num"] and head["chain_id"]==guard.CHAIN
            assert guard.rpc("get_block",{"block_num_or_id":r["block_num"]},port=8890)["id"]==r["block_id"]
            receipts.append({"replaces":job["replaces"],"name":job["name"],"stage":stage,**r})
assert len({r["transaction_id"] for r in receipts})==9
spent = sum(job["reserved_units"] for job in jobs)
assert sum(job["reserved_units"] for job in selected) == 3*(FUND_UNITS+RAM_UNITS)
print(json.dumps({"utc":guard.now(),"context":context,"registered":len(producers),
                  "banned":sum(bool(row["banned"]) for row in primary.values()),"maintenance":maintenance,
                  "jobs_completed":sum(job["stage"]=="COMPLETE" for job in jobs),
                  "remaining_lifetime_replacements":(MAX_TOTAL_UNITS-spent)//(FUND_UNITS+RAM_UNITS),
                  "debited_units_for_three_replacements":sum(job["reserved_units"]for job in selected),"receipts":receipts},
                 indent=2))
