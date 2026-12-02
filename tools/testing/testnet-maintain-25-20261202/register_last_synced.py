"""Complete the already running final owned BP without creating another process."""
from pathlib import Path
import json
import os
import socket
import sys
import time
import urllib.error

CASE = Path("/opt/pureeos-testnet-maintain-25-20261202-r1")
sys.path.insert(0, str(CASE))
from maintain_pool import ROOT, MAX_CPU, ChainAdapter, guard, healthy, load, operation_lock, result, save
from replacement_policy import job_id, validate_job

OWNER = "mistralcloud"
NAME = "mistralclo11"
BAN = "003c7a29d8c3850056e53a411906710981387810f69caba9bbc2b716a901efcf"
JOB = job_id(OWNER, BAN)
JOB_DIR = ROOT / "jobs" / JOB
JOB_STATE = JOB_DIR / "STATE.json"
REGISTER_STATE = ROOT / "private" / JOB / "transactions/register/STATE.json"
MAX_REGISTER_PSI = 94.0


def check(job, baseline):
    if job["stage"] == "COMPLETE" or REGISTER_STATE.exists():
        return None
    validate_job(job)
    assert job["name"] == NAME and job["replaces"] == OWNER and job["ban_block_id"] == BAN
    assert job["stage"] == "SYNCHRONIZED"
    runtime = load(JOB_DIR / "RUNTIME_PREPARED.json")
    node = load(JOB_DIR / "NODE.json")
    assert runtime and node["name"] == NAME and guard.state(node["unit"])["MainPID"] != "0"
    sync = load(Path(node["data_dir"]).parent / "sync-proof.json")
    assert len(sync["samples"]) == 3
    reader = guard.rpc("get_info", port=8890)
    target = guard.rpc("get_info", port=node["rpc_port"])
    finalizers = guard.rpc("get_finalizer_info")
    active = finalizers["active_finalizer_policy"]
    fresh = len({v["description"] for v in finalizers["last_tracked_votes"]
                 if v["is_vote_strong"] and guard.age(v["voted_for_block_timestamp"]) < 12})
    pressures = {part.split("=")[0]:float(part.split("=")[1])
                 for part in Path("/proc/pressure/cpu").read_text().splitlines()[0].split()[1:]
                 if part.startswith(("avg10=", "avg60="))}
    root = os.statvfs("/")
    qualifies = (
        baseline["eligible"] == 24 and baseline["all_running"]
        and reader["chain_id"] == target["chain_id"] == guard.CHAIN
        and len(active["finalizers"]) == 21 and active["threshold"] == 15 and fresh == 21
        and guard.age(reader["head_block_time"]) <= 2
        and guard.age(reader["last_irreversible_block_time"]) <= 5
        and guard.age(target["head_block_time"]) <= 2
        and reader["last_irreversible_block_num"] - target["last_irreversible_block_num"] <= 4
        and root.f_bavail * root.f_frsize >= 25 * 1024**3
        and baseline["RAM"] >= 1024**3 and baseline["swap_free"] >= 8 * 1024**3
        and pressures["avg60"] <= MAX_REGISTER_PSI and pressures["avg10"] <= 96
    )
    if not qualifies:
        return False
    block = guard.rpc("get_block", {"block_num_or_id":target["last_irreversible_block_num"]}, port=8890)
    assert block["id"] == target["last_irreversible_block_id"]
    return {"utc":guard.now(),"CPU_avg60":pressures["avg60"],"CPU_avg10":pressures["avg10"],"recent":fresh,
            "reader_LIB":reader["last_irreversible_block_num"],"target_LIB":target["last_irreversible_block_num"]}


def main():
    os.umask(0o077)
    for _ in range(15):
        try:
            with ChainAdapter(ROOT) as adapter:
                baseline, _ = adapter.context()
            samples = []
            for i in range(13):
                sample = check(load(JOB_STATE), baseline)
                if sample is None:
                    return
                if sample is False:
                    break
                samples.append(sample)
                if i < 12:
                    time.sleep(5)
            if len(samples) == 13:
                with operation_lock(), ChainAdapter(ROOT) as adapter:
                    job = load(JOB_STATE)
                    adapter.trust_checks(retire=False)
                    adapter.verify_original_ban(job)
                    current, _ = adapter.context()
                    last = check(job, current)
                    if last is None:
                        return
                    if last:
                        keys = load(ROOT / "private" / JOB / "keys.json")
                        expected = {"threshold":1,"keys":[{"key":keys["account"]["Public key"], "weight":1}],
                                    "accounts":[], "waits":[]}
                        account = guard.rpc("get_account", {"account_name":NAME}, port=8890)
                        authorities = {p["perm_name"]:p["required_auth"] for p in account["permissions"]}
                        assert authorities["owner"] == authorities["active"] == expected
                        bond = next(row for row in adapter.table("bpbonds") if row["owner"] == NAME)
                        assert bond["balance"] == 100000000 and bond["forfeited"] == 0
                        assert not REGISTER_STATE.exists()
                        save(CASE / "LAST_SYNCED_REGISTRATION_QUALIFICATION.json", {
                            "samples":samples+[last], "job":JOB, "native_BP_process_running":True,
                            "cpu_ceilings_avg60":MAX_REGISTER_PSI,
                            "scope":"Only the one remaining already-synchronized BP registration",
                        })
                        receipt = adapter.transaction(job, "register")
                        print(json.dumps(result("LAST_SYNCED_REGISTRATION_ORIGINAL_ID_RECORDED",
                                                receipt_already_irreversible=bool(receipt))),flush=True)
                        # The persistent service reconciles the recorded original ID.
                        return
        except (BlockingIOError, urllib.error.URLError, socket.timeout, TimeoutError):
            pass
        time.sleep(12)
    raise RuntimeError("No complete healthy window for the last scoped registration")


if __name__ == "__main__":
    main()
