"""Identify and remove only verified retired BP runtime data and logs."""
import argparse
import collections
from pathlib import Path
import os
import re
import stat
import sys

CASE = Path("/opt/pureeos-testnet-maintain-25-20261202-r1")
sys.path.insert(0,str(CASE))
from maintain_pool import ROOT, ChainAdapter, guard, load, operation_lock, save

PREFIXES = [
    Path("/opt") / name / leaf for name, leaf in [
        ("pureeos-devnet-20261105-r1", "bps"),
        ("pureeos-bp-demo-six-20261105-r1", "nodes"),
        ("pureeos-bp-add-two-stop-two-20261106-r1", "nodes"),
        ("pureeos-testnet-resilience-20261110-r1", "nodes"),
        ("pureeos-testnet-new-ban-20261111-r1", "nodes"),
        ("pureeos-testnet-stall-recovery-20261116-r1", "nodes"),
        ("pureeos-testnet-cpu-stability-20261119-r1", "nodes"),
    ]
]
LOG_ARCHIVES = [
    Path("/opt/pureeos-testnet-resilience-20261110-r1/log-archives"),
    Path("/opt/pureeos-testnet-new-ban-20261111-r1/log-archives"),
]
PROTECTED = {"private", "keys", "wallet", "finalizers", "safety"}


def fingerprint(s):
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_nlink]


def candidates(owners):
    files = {}
    bases = []
    skipped = []
    def add(path, base, owner):
        if path.is_symlink() or path.resolve() != path:
            return
        parts = path.relative_to(base).parts
        if any(p in PROTECTED or "safety" in p.lower() for p in parts):
            return
        s = path.lstat()
        if stat.S_ISREG(s.st_mode) and s.st_nlink == 1:
            files[str(path)] = {"owner":owner, "base":str(base), "identity":fingerprint(s), "allocated":s.st_blocks*512}
        elif stat.S_ISREG(s.st_mode):
            skipped.append({"owner":owner, "reason":"shared hardlink", "name":path.name})

    for prefix in PREFIXES:
        for owner in sorted(owners):
            base = prefix / owner
            if not base.is_dir() or base.resolve() != base:
                continue
            bases.append(str(base))
            for entry in base.iterdir():
                if entry.is_symlink():
                    continue
                if entry.is_file() and re.search(r"\.log(?:\.|$)", entry.name):
                    add(entry, base, owner)
                elif entry.is_file() and entry.name in ("bootstrap-snapshot.bin",):
                    add(entry, base, owner)
                elif entry.is_dir():
                    if entry.name.startswith("data"):
                        roots = [entry / child for child in ("blocks", "state", "state-history", "logs")]
                    elif entry.name in {"log", "logs"}:
                        roots = [entry]
                    else:
                        roots = []
                    for root in roots:
                        if not root.is_dir() or root.is_symlink():
                            continue
                        root_device = root.stat().st_dev
                        for directory, ds, fs in os.walk(root, followlinks=False):
                            d = Path(directory)
                            ds[:] = [name for name in ds if name not in PROTECTED
                                     and not (d/name).is_symlink() and (d/name).stat().st_dev==root_device
                                     and not (d/name).is_mount()]
                            for name in fs:
                                add(d/name, base, owner)
            for config in (base/"config"/"config.ini", base/"config"/"logging.json"):
                if config.is_file():
                    add(config,base,owner)
    for archive in LOG_ARCHIVES:
        if not archive.is_dir() or archive.resolve()!=archive:
            continue
        for file in archive.iterdir():
            if not file.is_file() or file.is_symlink() or file.suffix not in (".gz",".zst",".partial"):
                continue
            found = [owner for owner in owners if re.search(r"(^|[-_.])"+re.escape(owner)+r"([-_.]|$)",file.name)]
            if len(found)==1:
                add(file,archive,found[0])
    return files, bases, skipped


def active_references():
    opened = set()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            paths = list((proc/"fd").iterdir()) + [proc/"cwd", proc/"exe"]
            for link in paths:
                try:
                    opened.add(os.readlink(link).removesuffix(" (deleted)"))
                except OSError:
                    continue
            for line in (proc/"maps").read_text().splitlines():
                fields = line.split(None,5)
                if len(fields)==6:
                    opened.add(fields[5].removesuffix(" (deleted)"))
        except OSError:
            continue
    return opened


def node_state():
    left,right = [guard.rows(port) for port in (8888,8890)]
    banned = {n:r for n,r in left.items() if r["banned"]}
    assert set(banned) == {n for n,r in right.items() if r["banned"]}
    nodes = guard.load("GUARD_NODE_MAP.json")
    pids = {name:guard.state(n["unit"])["MainPID"] for name,n in nodes.items()}
    assert not [n for n in set(banned)&set(pids) if pids[n]!="0"]
    return banned, right, nodes, pids


def proof(owner, banned, other):
    r = banned[owner]
    height = r["ban_final_block"]
    assert r["zero_windows"] == other[owner]["zero_windows"] == 3
    assert height == other[owner]["ban_final_block"]
    records = []
    for port in (8888,8890):
        info = guard.rpc("get_info",port=port)
        assert info["chain_id"]==guard.CHAIN and info["last_irreversible_block_num"]>=height
        records.append(guard.rpc("get_block",{"block_num_or_id":height},port=port)["id"])
    assert records[0]==records[1]
    return {"height":height,"id":records[0]}


def plan_sweep():
    banned, other, _, pids = node_state()
    files, bases, skipped = candidates(set(banned))
    assert not set(files)&active_references(), "A candidate has a live file reference"
    owners = {v["owner"] for v in files.values()}
    proofs = {name:proof(name,banned,other) for name in sorted(owners)}
    per_owner = collections.Counter()
    for record in files.values():
        per_owner[record["owner"]] += record["allocated"]
    with ChainAdapter(ROOT) as adapter:
        context,_ = adapter.context()
        maintenance = [r["owner"] for r in adapter.table("bpmaint") if r["state"]==2]
    return {"utc":guard.now(), "files":files, "proofs":proofs, "bases":bases, "skipped":skipped,
            "banned_count":len(banned), "allocated_bytes_by_owner":dict(per_owner), "eligible":context["eligible"],
            "stopped_unbanned_mapped":[n for n,v in pids.items() if n not in banned and v=="0"],
            "maintenance_excluded":maintenance}


def apply(plan):
    assert not (CASE/"RETIRED_SWEEP_STARTED.json").exists()
    with operation_lock():
        banned, other, nodes, pids = node_state()
        assert all(proof(n,banned,other)==expected for n,expected in plan["proofs"].items())
        for raw,record in plan["files"].items():
            path=Path(raw)
            assert path.resolve()==path and Path(record["base"]) in path.parents
            assert fingerprint(path.lstat()) == record["identity"] and path.is_file()
        assert not set(plan["files"]) & active_references()
        save(CASE/"RETIRED_SWEEP_STARTED.json", {"utc":guard.now(),"paths":len(plan["files"]),"proofs":plan["proofs"]})
        pruned = set()
        root_bytes = external_bytes = 0
        root_device = Path("/").stat().st_dev
        for raw,record in plan["files"].items():
            path = Path(raw)
            assert fingerprint(path.lstat()) == record["identity"]
            path.unlink()
            if record["identity"][0]==root_device:
                root_bytes += record["allocated"]
            else:
                external_bytes += record["allocated"]
            for parent in path.parents:
                if parent == Path(record["base"]):
                    break
                pruned.add(parent)
        for path in sorted(pruned,key=lambda p:len(p.parts),reverse=True):
            if path.is_mount() or path.name in PROTECTED:
                continue
            try:
                path.rmdir()
            except OSError:
                continue
        unchanged = {name:guard.state(v["unit"])["MainPID"] for name,v in nodes.items()}==pids
        assert unchanged
        result = {"status":"PASS_RETIRED_SWEEP","utc":guard.now(),"deleted_files":len(plan["files"]),
                  "root_bytes":root_bytes,"external_bytes":external_bytes,
                  "banned_count":plan["banned_count"],"owners":plan["allocated_bytes_by_owner"],
                  "stopped_unbanned_mapped":plan["stopped_unbanned_mapped"],
                  "maintenance_excluded":plan["maintenance_excluded"],"active_pids_unchanged":unchanged}
        save(CASE/"RETIRED_SWEEP_RESULT.json",result)
        return result


if __name__=="__main__":
    import json
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("plan","apply"))
    args=parser.parse_args()
    journal=CASE/"RETIRED_SWEEP_PLAN.json"
    if args.action=="plan":
        assert not journal.exists()
        plan=plan_sweep()
        save(journal,plan)
        print(json.dumps({"files":len(plan["files"]),"roots_checked":len(plan["bases"]),
                          "eligible":plan["eligible"],"banned_count":plan["banned_count"],
                          "allocated_bytes_by_owner":plan["allocated_bytes_by_owner"],
                          "stopped_unbanned_mapped":plan["stopped_unbanned_mapped"],
                          "maintenance_excluded":plan["maintenance_excluded"],"shared_links":len(plan["skipped"])},indent=2))
    else:
        print(json.dumps(apply(load(journal)),indent=2))
