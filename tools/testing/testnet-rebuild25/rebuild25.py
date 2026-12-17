#!/usr/bin/env python3
"""Build a new 25-BP TEST generation, then retire the previous one."""

import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from bootstrap import (
    all_bps_synchronized, get_rows, init_stage, open_signer, prepare_contracts,
    register_bps, staged_info, start_bps,
)
from layout import HOME, ROSTER, RUNS, UNITS, Network, checked, local_rpc, prepare, save, validate_environment, wait_until

NGINX = Path("/etc/nginx/sites-enabled/aic-test")
ACTIVE = HOME / "active.json"
TEMPORARY_CHAIN = "6c2c8e4a013bfa4846f43622b7c3bf83139050667401e1b39121b7908a2f54a7"
TEMPORARY_ROOT = Path("/opt/pureeos-testnet-20261217-v2")
OLD_RPC_RULE = re.compile(r"proxy_pass http://127\.0\.0\.1:(\d+)/v1/chain/;")


def report(event, **data):
    print(json.dumps({"status": event, **data}, ensure_ascii=False), flush=True)


def route_settings():
    text = NGINX.read_text()
    ports = [int(port) for port in OLD_RPC_RULE.findall(text)]
    if len(ports) != 2:
        raise ValueError("Expected exactly two explicit TEST chain routes")
    return ports[0], ports[1]


def previous_generation(expected):
    writer, reader = route_settings()
    ids = {local_rpc(port, "get_info")["chain_id"] for port in (writer, reader)}
    if ids != {expected}:
        raise ValueError("The chain currently served by TEST differs from --expect-chain")
    if ACTIVE.exists():
        state = json.loads(ACTIVE.read_text())
        old = Network.load(RUNS / state["tag"])
        if state["chain_id"] != expected or (writer, reader) != (old.bps[0].rpc, old.reader.rpc):
            raise ValueError("The current routing and deployment receipt differ")
        return {
            "root": str(old.path), "chain_id": expected, "writer": writer, "reader": reader,
            "bank": old.bank, "units": [old.unit(n) for n in (old.reader, *old.bps)],
            "retire_units": [old.unit(n) for n in (old.bootstrap, old.reader, *old.bps)],
        }
    if expected != TEMPORARY_CHAIN or (writer, reader) != (8888, 8890):
        raise ValueError("The initial temporary network does not match the reviewed handoff")
    units = ["pureeos-testnet-v2-producer.service", "pureeos-testnet-v2-reader.service"]
    return {
        "root": str(TEMPORARY_ROOT), "chain_id": expected, "writer": writer, "reader": reader,
        "bank": 0, "units": units, "retire_units": units,
    }


def policy_shape(network):
    payload = local_rpc(network.reader.rpc, "get_finalizer_info")
    policy = payload.get("active_finalizer_policy") or {}
    members = {node["description"] for node in policy.get("finalizers", [])}
    return members, policy.get("threshold")


def verify_roster(network, full=False):
    info = staged_info(network, network.reader.rpc)
    age = (datetime.datetime.now(datetime.timezone.utc) -
           datetime.datetime.fromisoformat(info["head_block_time"].rstrip("Z")).replace(
               tzinfo=datetime.timezone.utc
           )).total_seconds()
    names, threshold = policy_shape(network)
    active = local_rpc(network.reader.rpc, "get_producer_schedule")["active"]
    proposers = {entry["producer_name"] for entry in active["producers"]}
    return (
        -5 <= age <= 10 and 1 <= len(names) <= 21 and names <= set(ROSTER)
        and proposers == names and threshold == (2 * len(names)) // 3 + 1
        and (not full or len(names) == 21)
    )


def eligible_roster(network):
    wait_until(lambda: all_bps_synchronized(network), "all 25 BPs synchronized", seconds=120)
    candidates = get_rows(network, "rotcands")
    eligible = {row["owner"] for row in candidates if not row.get("banned") and not row.get("maintenance")}
    if eligible != set(ROSTER):
        raise ValueError(f"The eligible roster differs: {sorted(eligible ^ set(ROSTER))}")
    return eligible


def observe_rotations(network, seconds=7200):
    eligible = eligible_roster(network)
    chain = staged_info(network, network.reader.rpc)["chain_id"]
    started = time.monotonic()
    progress_file = network.path / "ROTATION_PROGRESS.json"
    progress = json.loads(progress_file.read_text()) if progress_file.is_file() else {}
    confirmed = progress.get("irreversible_production", {})
    versions = set(progress.get("round_versions", []))
    last_lib = progress.get("end_lib", 0)
    last_report = None
    while time.monotonic() - started < seconds:
        try:
            info = staged_info(network, network.reader.rpc)
            height = info["last_irreversible_block_num"]
            if height > last_lib:
                block = local_rpc(network.reader.rpc, "get_block_info", {"block_num": height})
                name = block["producer"]
                if name in eligible:
                    confirmed.setdefault(name, {"block_num": height, "block_id": block["id"]})
                versions.add(block["schedule_version"])
                last_lib = height
            if len(confirmed) == len(eligible) and verify_roster(network, full=True) and all_bps_synchronized(network):
                result = {"chain_id": chain, "eligible": sorted(eligible), "round_versions": sorted(versions),
                          "irreversible_production": confirmed, "end_lib": last_lib}
                save(network.path / "ROTATION_VERIFIED.json", result)
                report("ALL_25_PRODUCED", chain_id=chain, end_lib=last_lib, rounds=sorted(versions))
                return result
            active_names, threshold = policy_shape(network)
        except OSError:
            time.sleep(2.5)
            continue
        report_key = (len(confirmed), len(versions), len(active_names))
        if height and report_key != last_report:
            last_report = report_key
            snapshot = {"chain_id": chain, "eligible": sorted(eligible), "active": sorted(active_names),
                        "threshold": threshold, "round_versions": sorted(versions),
                        "irreversible_production": confirmed, "end_lib": last_lib}
            atomic_text(progress_file, json.dumps(snapshot, indent=2) + "\n", 0o600)
            report("OBSERVING_ROTATION", confirmed=len(confirmed), eligible=25,
                   active=len(active_names), threshold=threshold, lib=height)
        time.sleep(2.5)
    raise RuntimeError(f"Rotation proof timed out; still awaiting {sorted(eligible - set(confirmed))}")


def atomic_text(path, contents, permissions):
    temp = path.with_name(path.name + ".rebuild25.pending")
    with temp.open("x") as stream:
        stream.write(contents)
        stream.flush()
        os.fsync(stream.fileno())
    temp.chmod(permissions)
    temp.replace(path)


def local_https(path, data=None):
    args = ["curl", "-fsS", "--max-time", "10", "--resolve", "aic-test.matrixai.one:443:127.0.0.1",
            "https://aic-test.matrixai.one" + path]
    if data is not None:
        args.extend(("-H", "Content-Type: application/json", "--data", json.dumps(data)))
    return checked(*args)


def publish_routes(network, previous, rotation):
    config = NGINX.resolve()
    current = config.read_text()
    if route_settings() != (previous["writer"], previous["reader"]):
        raise ValueError("The previous public routes changed during staging")
    replacements = iter((network.bps[0].rpc, network.reader.rpc))
    updated = OLD_RPC_RULE.sub(lambda _: f"proxy_pass http://127.0.0.1:{next(replacements)}/v1/chain/;", current)
    backup = network.path / "nginx.before"
    if not backup.exists():
        backup.write_text(current)
    perms = config.stat().st_mode & 0o777
    atomic_text(config, updated, perms)
    try:
        checked("nginx", "-t")
        checked("systemctl", "reload", "nginx")

        def proof():
            reader = json.loads(local_https("/api/v1/chain/get_info", {}))
            writer = json.loads(local_https("/rpc/v1/chain/get_info", {}))
            return (
                {reader["chain_id"], writer["chain_id"]} == {rotation["chain_id"]}
                and min(reader["last_irreversible_block_num"], writer["last_irreversible_block_num"]) >= rotation["end_lib"]
                and "<html" in local_https("/").lower()
            )

        wait_until(proof, "HTTPS cutover to the new TEST ledger", seconds=45)
        checked("systemctl", "enable", *(network.unit(node) for node in (network.reader, *network.bps)))
        manifest = {
            "tag": network.tag, "chain_id": rotation["chain_id"], "writer": network.bps[0].rpc,
            "reader": network.reader.rpc, "producer_config": str(network.path / network.bps[0].name / "config/config.ini"),
        }
        atomic_text(ACTIVE, json.dumps(manifest, indent=2) + "\n", 0o644)
    except Exception:
        atomic_text(config, current, perms)
        checked("nginx", "-t")
        checked("systemctl", "reload", "nginx")
        raise
    report("NEW_TESTNET_PUBLISHED", chain_id=rotation["chain_id"], generation=network.tag)


def retire_previous(network, previous):
    old = Path(previous["root"])
    if old == TEMPORARY_ROOT:
        expected = {"pureeos-testnet-v2-producer.service", "pureeos-testnet-v2-reader.service"}
    else:
        old_net = Network.load(old)
        expected = {old_net.unit(node) for node in (old_net.bootstrap, old_net.reader, *old_net.bps)}
    if set(previous["retire_units"]) != expected or old.resolve() != old or old == network.path:
        raise ValueError("The retired runtime does not match its deployment manifest")
    if not verify_roster(network) or not all_bps_synchronized(network):
        raise ValueError("New TEST network is not ready for committed cleanup")
    run_units = previous["units"]
    checked("systemctl", "disable", "--now", *run_units, timeout=240)
    if expected - set(run_units):
        checked("systemctl", "stop", *sorted(expected-set(run_units)), timeout=180)
    for unit in expected:
        if checked("systemctl", "show", "-p", "MainPID", "--value", unit) != "0":
            raise ValueError(f"Retired service has a running process: {unit}")
    mounts = checked("findmnt", "-rn", "-o", "TARGET").splitlines()
    if any(Path(target).is_relative_to(old) for target in mounts if target.startswith("/")):
        raise ValueError("A filesystem is mounted inside the retired runtime")
    before = os.statvfs("/")
    shutil.rmtree(old)
    for unit in sorted(expected):
        path = UNITS / unit
        if path.is_file() and not path.is_symlink():
            path.unlink()
    checked("systemctl", "daemon-reload")
    after = os.statvfs("/")
    freed = after.f_bavail * after.f_frsize - before.f_bavail * before.f_frsize
    summary = {"former_chain_id": previous["chain_id"], "path": str(old), "available_delta_bytes": freed}
    save(network.path / "PREVIOUS_RETIRED.json", summary)
    report("PREVIOUS_TESTNET_RETIRED", **summary)


def finish(network, previous):
    eligible_roster(network)
    wait_until(lambda: verify_roster(network), "the original native committee handoff", seconds=400)
    ready = staged_info(network, network.reader.rpc)
    publish_routes(network, previous, {"chain_id": ready["chain_id"], "end_lib": ready["last_irreversible_block_num"]})
    wait_until(
        lambda: verify_roster(network) and len(policy_shape(network)[0]) >= 2,
        "the first joint finality handoff before removing the bootstrap peer",
        seconds=400,
    )
    lib_before = staged_info(network, network.reader.rpc)["last_irreversible_block_num"]
    checked("systemctl", "stop", network.unit(network.bootstrap), timeout=150)
    wait_until(
        lambda: (
            staged_info(network, network.reader.rpc)["last_irreversible_block_num"] >= lib_before + 6
            and verify_roster(network) and all_bps_synchronized(network)
        ),
        "irreversible blocks without the temporary signer",
    )
    retire_previous(network, previous)
    checked("systemctl", "start", "pureeos-stability-logs-20261116.service", timeout=180)
    report("REBUILD_RUNNING", chain_id=ready["chain_id"], eligible=len(ROSTER))
    rotation = observe_rotations(network)
    report("REBUILD_COMPLETE", chain_id=rotation["chain_id"], producers=len(ROSTER), active=21, standby=4)


def show_status():
    _, reader = route_settings()
    info = local_rpc(reader, "get_info")
    if not ACTIVE.is_file():
        report("RUNNING_TEMPORARY_TESTNET", chain_id=info["chain_id"],
               head=info["head_block_num"], lib=info["last_irreversible_block_num"])
        return
    active = json.loads(ACTIVE.read_text())
    network = Network.load(RUNS / active["tag"])
    if reader != network.reader.rpc or info["chain_id"] != active["chain_id"]:
        raise ValueError("Published endpoint and generation receipt disagree")
    members, threshold = policy_shape(network)
    eligible = [row["owner"] for row in get_rows(network, "rotcands")
                if not row.get("banned") and not row.get("maintenance")]
    progress_file = network.path / "ROTATION_PROGRESS.json"
    complete = network.path / "ROTATION_VERIFIED.json"
    progress = json.loads(complete.read_text()) if complete.is_file() else (
        json.loads(progress_file.read_text()) if progress_file.is_file() else {}
    )
    report("TESTNET_STATUS", chain_id=info["chain_id"], generation=network.tag,
           eligible=len(eligible), active=len(members), standby=len(eligible)-len(members),
           threshold=threshold, irreversible_producers=len(progress.get("irreversible_production", {})),
           head=info["head_block_num"], lib=info["last_irreversible_block_num"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--apply", action="store_true", help="Create a fresh test chain and delete the previous runtime after qualification")
    commands.add_argument("--finish", metavar="GENERATION", help="Finish an already registered staged generation")
    commands.add_argument("--status", action="store_true", help="Read the live rotation status")
    commands.add_argument("--watch", action="store_true", help="Resume observing the current generation")
    parser.add_argument("--expect-chain", help="Chain ID currently served by the TEST HTTPS routes")
    args = parser.parse_args()
    os.umask(0o077)
    if args.status:
        show_status()
        return
    if not args.expect_chain or not re.fullmatch("[a-f0-9]{64}", args.expect_chain):
        parser.error("--expect-chain requires the 64-character chain ID of the current TEST network")
    validate_environment()
    with (HOME / "rebuild.lock").open("a") as operation:
        fcntl.flock(operation, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = previous_generation(args.expect_chain)
        if args.watch:
            if not ACTIVE.is_file():
                raise ValueError("There is no published 25-BP generation to observe")
            manifest = json.loads(ACTIVE.read_text())
            network = Network.load(RUNS / manifest["tag"])
            verified = network.path / "ROTATION_VERIFIED.json"
            if verified.is_file():
                report("ROTATION_VERIFIED", **json.loads(verified.read_text()))
            else:
                observe_rotations(network)
            return
        if not (args.apply or args.finish):
            report("PLAN", previous_chain=previous["chain_id"], new_producers=list(ROSTER), active=21, standby=4)
            return
        if args.finish:
            if not re.fullmatch(r"[0-9]{8}t[0-9]{6}", args.finish):
                raise ValueError("Invalid staged generation ID")
            network = Network.load(RUNS / args.finish)
            finish(network, previous)
            return
        network = prepare(19000 if previous["bank"] == 18000 else 18000)
        paused = False
        try:
            init_stage(network)
            with open_signer(network) as ledger:
                prepare_contracts(ledger)
                if len(previous["units"]) > 8:
                    checked("systemctl", "stop", *previous["units"], timeout=240)
                    paused = True
                start_bps(network)
                register_bps(ledger)
            finish(network, previous)
        except Exception:
            # The previous runtime remains available until the new HTTPS route commits.
            if paused and route_settings() == (previous["writer"], previous["reader"]):
                checked("systemctl", "stop", *(network.unit(n) for n in network.bps), timeout=240)
                checked("systemctl", "start", *previous["units"], timeout=240)
            raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
