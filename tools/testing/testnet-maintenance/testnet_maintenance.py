#!/usr/bin/env python3
"""Clean and restart the existing TEST host via its pinned SSH identity."""

import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import UUID

import remote

SSH_HOST = "root@66.245.194.132"
PUBLIC_SITE = "https://aic-test.matrixai.one"
WORKER = Path(remote.__file__).read_text()


def connect(args, action, boot_id=None):
    command = [
        "ssh", "-T", "-i", str(args.ssh_key), "-o", "IdentitiesOnly=yes",
        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={args.known_hosts}", "-o", "ConnectTimeout=8",
        "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3", SSH_HOST,
        "/usr/bin/python3", "-u", "-", action,
    ]
    if boot_id is not None:
        command.append(str(UUID(boot_id)))
    return subprocess.run(
        command, input=WORKER, capture_output=True, text=True,
        timeout=25 if action == "inspect" else 250,
    )


def read_host(args):
    result = connect(args, "inspect")
    if result.returncode:
        raise OSError((result.stdout or result.stderr).strip()[-600:])
    return json.loads(result.stdout)


def fresh(info, now, chain_id=remote.CHAIN_ID):
    if info.get("chain_id") != chain_id:
        return False
    head = datetime.datetime.fromisoformat(info["head_block_time"].replace("Z", "+00:00"))
    if head.tzinfo is None:
        head = head.replace(tzinfo=datetime.timezone.utc)
    return (
        -5 <= (now - head).total_seconds() <= 45
        and 0 < info["last_irreversible_block_num"] <= info["head_block_num"]
    )


def sample_advances(previous, current):
    return (
        current["head_block_num"] > previous["head_block_num"]
        and current["last_irreversible_block_num"] > previous["last_irreversible_block_num"]
    )


def public_status(chain_id):
    request = urllib.request.Request(PUBLIC_SITE + "/", headers={"User-Agent": remote.USER_AGENT})
    with urllib.request.urlopen(request, timeout=8) as page:
        if page.status != 200 or b"<html" not in page.read(8192).lower():
            raise ValueError("Public explorer did not return HTML")
    reader = remote.rpc(PUBLIC_SITE + "/api", chain_id)
    writer = remote.rpc(PUBLIC_SITE + "/rpc", chain_id)
    now = datetime.datetime.now(datetime.timezone.utc)
    if not (fresh(reader, now, chain_id) and fresh(writer, now, chain_id)):
        raise ValueError("A public RPC source is still stale")
    request = urllib.request.Request(
        PUBLIC_SITE + "/history/v2/health", headers={"User-Agent": remote.USER_AGENT}
    )
    result = {"home_http": 200, "reader": reader, "writer": writer}
    # History indexing is optional for the fresh one-producer network.
    try:
        with urllib.request.urlopen(request, timeout=8) as history:
            result["history_http"] = history.status
    except urllib.error.HTTPError as exc:
        result["history_http"] = exc.code
    except OSError as exc:
        result["history_error"] = str(exc)
    return result


def wait_for_network(args, previous_boot=None):
    deadline = time.monotonic() + args.wait_seconds
    last_progress = None
    reason = "waiting for the original TEST chain"
    last = {}
    while time.monotonic() < deadline:
        try:
            last = read_host(args)
            sources = last["interfaces"]
            chain_id = last["chain_id"]
            now = datetime.datetime.now(datetime.timezone.utc)
            if previous_boot is not None and last["boot_id"] == previous_boot:
                raise ValueError("The original boot is still running")
            if not all(fresh(sample, now, chain_id) for sample in sources.values()):
                raise ValueError("A native chain source is unavailable or stale")
            if last_progress and all(
                sample_advances(last_progress[role], sample) for role, sample in sources.items()
            ):
                return {"status": "VERIFIED", "host": last, "public": public_status(chain_id)}
            if last_progress is None:
                last_progress = sources
            reason = "waiting for head and irreversible blocks to advance on both sources"
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            last_progress = None
            reason = str(exc)
        time.sleep(min(8, max(0, deadline - time.monotonic())))
    return {"status": "RECOVERY_NOT_VERIFIED", "reason": reason, "host": last}


def emit(value):
    print(json.dumps(value, indent=2, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true", help="Clean and queue a graceful server reboot")
    modes.add_argument("--cleanup-only", action="store_true", help="Clean without a reboot")
    modes.add_argument("--verify", action="store_true", help="Wait for TEST network health without changes")
    parser.add_argument("--ssh-key", required=True, type=Path)
    parser.add_argument("--known-hosts", required=True, type=Path)
    parser.add_argument("--wait-seconds", type=int, default=600)
    args = parser.parse_args()
    if args.wait_seconds <= 0:
        parser.error("--wait-seconds must be positive")
    if not args.ssh_key.is_file() or not args.known_hosts.is_file():
        parser.error("The SSH key and pinned known_hosts file must already exist")

    try:
        if args.verify:
            result = wait_for_network(args)
            emit(result)
            return 0 if result["status"] == "VERIFIED" else 1
        before = read_host(args)
        emit({"status": "INSPECTED", **before})
        if not (args.apply or args.cleanup_only):
            return 0
        action = "clean-reboot" if args.apply else "clean"
        try:
            command = connect(args, action, before["boot_id"])
        except subprocess.TimeoutExpired:
            if not args.apply:
                raise
            command = None
        if args.apply and (command is None or command.returncode == 255):
            # The connection can disappear as shutdown begins. Never reissue
            # the remote mutation to resolve a missing receipt.
            emit({"status": "REBOOT_RECEIPT_UNAVAILABLE_CHECKING_BOOT"})
        else:
            result = json.loads(command.stdout)
            emit(result)
            expected = "CLEANED_REBOOT_QUEUED" if args.apply else "CLEANED"
            if command.returncode or result["status"] != expected:
                return 1
        if args.apply:
            result = wait_for_network(args, previous_boot=before["boot_id"])
            emit(result)
            return 0 if result["status"] == "VERIFIED" else 1
        return 0
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        emit({"status": "MAINTENANCE_FAILED", "error": str(exc)})
        return 1


if __name__ == "__main__":
    sys.exit(main())
