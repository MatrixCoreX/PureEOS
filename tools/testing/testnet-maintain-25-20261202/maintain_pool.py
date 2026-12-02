"""Maintain the owned TEST pool with the existing replacement steps and journals."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import socket
import sys
import time
import urllib.error

ROOT = Path("/opt/pureeos-testnet-cpu-stability-20261119-r1")
GUARD = Path("/opt/pureeos-testnet-stall-recovery-20261116-r1")
CASE = Path("/opt/pureeos-testnet-maintain-25-20261202-r1")
sys.path.insert(0, str(ROOT))

from auto_replacement import now, progress, spending
from replacement_chain import ChainAdapter, guard
from replacement_policy import (
    FUND_UNITS, MAX_TOTAL_UNITS, RAM_UNITS, admission, job_id, similar_name, validate_job,
)
from replacement_store import load, save

REQUESTED_BANS = {
    "parisinriaai": "0033522dc4df3fb05f8d0699d3b730d29c8921d548164bcda2ed0f93f1633ff5",
    "seoulkaistai": "0036ad65c094db82e2ded2bf2a7022f54bb40fe340f62d5147f5df0f59e487f6",
    "mistralcloud": "003c7a29d8c3850056e53a411906710981387810f69caba9bbc2b716a901efcf",
}
NEXT_STAGE = {
    "PREPARED": ("create", "ACCOUNT_CREATED"),
    "ACCOUNT_CREATED": ("fund", "FUNDED"),
    "SYNCHRONIZED": ("register", "REGISTERED"),
}
MAX_CPU = 90.0


@contextlib.contextmanager
def operation_lock():
    with (GUARD / "native-operation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def job_states():
    jobs = [load(path) for path in sorted((ROOT / "jobs").glob("*/STATE.json"))]
    for job in jobs:
        validate_job(job)
    return jobs


def result(status, context=None, **extra):
    value = {"status":status, "utc":now(), **extra}
    if context:
        value.update(eligible=context["eligible"], CPU_pressure_avg60=context["cpu_pressure60"],
                     root_free_GiB=round(context["disk"] / 1024**3, 3),
                     bank_units=context["bank_units"], fresh_strong_votes=context["recent"])
    return value


def healthy(context):
    return (
        21 <= context["eligible"] < 25
        and context["policy_count"] == 21 and context["threshold"] == 15
        and context["recent"] >= 19 and context["all_running"]
        and context["head_age"] <= 2 and context["LIB_age"] <= 5
        and context["cpu_pressure60"] <= MAX_CPU
        and context["RAM"] >= 1024**3 and context["swap_free"] >= 8 * 1024**3
        and context["disk"] >= 25 * 1024**3
    )


def qualified_window():
    # Full roster checks bracket this window. The intermediate samples avoid
    # repeatedly querying every systemd process while CPU headroom is scarce.
    samples = []
    with ChainAdapter(ROOT) as adapter:
        baseline, _ = adapter.context()
    for sample in range(7):
        info = guard.rpc("get_info", port=8890)
        policy_info = guard.rpc("get_finalizer_info")
        policy = policy_info["active_finalizer_policy"]
        votes = {v["description"] for v in policy_info["last_tracked_votes"]
                 if v["is_vote_strong"] and guard.age(v["voted_for_block_timestamp"]) < 12}
        cpu = Path("/proc/pressure/cpu").read_text().splitlines()[0].split()
        pressure = float(next(part.split("=")[1] for part in cpu if part.startswith("avg60=")))
        disk = os.statvfs("/")
        memory = {line.split(":")[0]:int(line.split()[1])*1024
                  for line in Path("/proc/meminfo").read_text().splitlines()
                  if line.startswith(("MemAvailable:", "SwapFree:"))}
        context = {**baseline, "policy_count":len(policy["finalizers"]), "threshold":policy["threshold"],
                   "recent":len(votes), "head_age":guard.age(info["head_block_time"]),
                   "LIB_age":guard.age(info["last_irreversible_block_time"]), "cpu_pressure60":pressure,
                   "disk":disk.f_bavail*disk.f_frsize, "RAM":memory["MemAvailable"],
                   "swap_free":memory["SwapFree"]}
        samples.append(result("HEALTH_SAMPLE", context, head_age=context["head_age"], LIB_age=context["LIB_age"]))
        if info["chain_id"] != guard.CHAIN or not healthy(context):
            save(CASE / "LATEST_REJECTED_WINDOW.json", samples)
            return False
        if sample < 6:
            time.sleep(5)
    save(CASE / "LATEST_ADMISSION_WINDOW.json", samples)
    return True


def reconcile_existing(adapter, job):
    """Read only the already-issued ID, even if new signalling is gated."""
    step = NEXT_STAGE.get(job["stage"])
    if step is None:
        return None
    action, next_stage = step
    transaction_path = ROOT / "private" / job["id"] / "transactions" / action / "STATE.json"
    transaction = load(transaction_path)
    if transaction is None:
        return None
    if not transaction.get("transaction_id"):
        raise RuntimeError("HOLD_INTERRUPTED_SIGNING: no automatic re-sign")
    adapter.verify_original_ban(job)
    receipt = transaction.get("receipt")
    if receipt is None:
        receipt, cursor = adapter.reconcile(transaction)
        transaction["cursor"] = cursor
    if receipt is None:
        save(transaction_path, transaction)
        return result("WAIT_ORIGINAL_TRANSACTION_IRREVERSIBILITY", job=job["id"], stage=action)
    adapter.verify_receipt(receipt)
    assert receipt["transaction_id"] == transaction["transaction_id"]
    confirm = guard.rpc("get_info", port=8890)
    assert confirm["chain_id"] == guard.CHAIN and confirm["last_irreversible_block_num"] >= receipt["block_num"]
    block = guard.rpc("get_block", {"block_num_or_id":receipt["block_num"]}, port=8890)
    assert block["id"] == receipt["block_id"]
    transaction.update(status="IRREVERSIBLE", receipt=receipt)
    save(transaction_path, transaction)
    job.update(stage=next_stage)
    job[action + "_receipt"] = receipt
    save(ROOT / "jobs" / job["id"] / "STATE.json", job)
    if next_stage == "REGISTERED":
        adapter.commit_roster(job)
        job.update(stage="COMPLETE", completed_utc=now())
        save(ROOT / "jobs" / job["id"] / "STATE.json", job)
        return result("PASS_ONE_AUTOMATIC_OWNED_REPLACEMENT", job=job["id"], old=job["replaces"], new=job["name"])
    return result("RECONCILED_ORIGINAL_ID", job=job["id"], stage=next_stage)


def reserve(adapter, retired, jobs):
    owner = retired["owner"]
    if owner == "gptgenesisbp":
        raise RuntimeError("Shared founder requires reviewed role handoff")
    used_names = {job["name"] for job in jobs}
    for index in range(31**2):
        name = similar_name(owner, index)
        if name not in used_names and adapter.account_absent(name):
            break
    else:
        raise RuntimeError("No unused similar name")
    identifier = job_id(owner, retired["ban_block_id"])
    job = {
        "id":identifier, "name":name, "replaces":owner, "stage":"RESERVED",
        "created_utc":now(), "reserved_units":FUND_UNITS + RAM_UNITS,
        "ban_block_num":retired["ban_block_num"], "ban_block_id":retired["ban_block_id"],
        "ordinal":len(jobs), "cpu_units":1000100 + len(jobs),
    }
    validate_job(job)
    adapter.verify_original_ban(job)
    path = ROOT / "jobs" / identifier / "STATE.json"
    assert not path.exists()
    save(path, job)
    return result("RESERVED_ONE_OWNED_REPLACEMENT", job=identifier, old=owner, new=name)


def decide(adapter, allow_window=False):
    config = load(ROOT / "AUTO_REPLACEMENT_CONFIG.json")
    assert config["enabled"] is True and config["target_BPs"] == 25 and config["bank"] == "civicbankers"
    adapter.trust_checks()
    jobs = job_states()
    unfinished = [job for job in jobs if job["stage"] != "COMPLETE"]
    if len(unfinished) > 1:
        raise RuntimeError("Multiple unfinished replacements require reconciliation")
    if unfinished:
        job = unfinished[0]
        reconciliation = reconcile_existing(adapter, job)
        if reconciliation:
            return reconciliation
        # A prepared runtime is already running. The existing sync helper only
        # reads its canonical progress and writes its local proof in this path.
        # Keep those reads separate from the load gate for starting a new runtime.
        job_dir = ROOT / "jobs" / job["id"]
        if job["stage"] == "FUNDED" and (job_dir / "RUNTIME_PREPARED.json").is_file():
            adapter.verify_original_ban(job)
            if guard.rows().get(job["name"], {}).get("banned"):
                raise RuntimeError("Replacement itself is banned: preserve its job")
            if not adapter.start_and_sync(job):
                return result("WAIT_NEW_NODE_SYNC_NO_REGISTRATION", job=job["id"])
            job["stage"] = "SYNCHRONIZED"
            save(job_dir / "STATE.json", job)
            return result("SYNC_PROOF_READY_FOR_REGISTRATION", job=job["id"])
        return progress(adapter, ROOT, job)

    context, retired = adapter.context()
    known = {job["id"] for job in jobs}
    candidates = [r for r in retired if job_id(r["owner"], r["ban_block_id"]) not in known]
    initial = [r for r in candidates if REQUESTED_BANS.get(r["owner"]) == r["ban_block_id"]]
    budget = spending(jobs)
    if initial:
        # Scoped to the three already verified retirements in this restoration request.
        budget.update(daily_jobs=0, daily_units=0, since_last=1e9)
    decision = admission(context, budget)
    if decision in {"QUALIFIED_ONE", "WAIT_CPU_HEADROOM"}:
        if context["cpu_pressure60"] > MAX_CPU:
            return result("WAIT_CPU_HEADROOM", context)
        if not candidates:
            return result("WAIT_CONFIRMED_OWNED_RETIREMENT", context)
        if not allow_window:
            return result("NEEDS_HEALTH_WINDOW", context)
        if not healthy(context):
            return result("WAIT_NATIVE_HEALTH_WINDOW", context)
        assert len(jobs) < 10 and budget["total_units"] + FUND_UNITS + RAM_UNITS <= MAX_TOTAL_UNITS
        retired_node = min(initial or candidates, key=lambda r:(r["ban_block_num"], r["owner"]))
        return reserve(adapter, retired_node, jobs)
    return result(decision, context)


def main():
    os.umask(0o077)
    try:
        with operation_lock(), ChainAdapter(ROOT) as adapter:
            outcome = decide(adapter)
        if outcome["status"] == "NEEDS_HEALTH_WINDOW":
            if qualified_window():
                with operation_lock(), ChainAdapter(ROOT) as adapter:
                    outcome = decide(adapter, allow_window=True)
            else:
                outcome = result("WAIT_NATIVE_HEALTH_WINDOW")
    except BlockingIOError:
        outcome = result("SKIP_OTHER_NATIVE_OPERATION")
    except (urllib.error.URLError, socket.timeout, TimeoutError):
        outcome = result("WAIT_TRANSIENT_READ_OR_BOOTSTRAP")
    except RuntimeError as error:
        if not str(error).startswith(("WAIT_", "Fresh native quorum", "Preserve host resource headroom")):
            raise
        outcome = result("WAIT_PERSISTED_STAGE_SAFETY", reason=str(error))
    save(ROOT / "AUTO_REPLACEMENT_LATEST.json", outcome)
    print(json.dumps(outcome), flush=True)


if __name__ == "__main__":
    main()
