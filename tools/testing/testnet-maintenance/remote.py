"""Host-side commands for the PureEOS TEST maintenance client."""

import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

HOST = "pureeos-test45-20261102-ac0414"
CHAIN_ID = "6c2c8e4a013bfa4846f43622b7c3bf83139050667401e1b39121b7908a2f54a7"
VOLUME = "/srv/pureeos-testnet-storage"
VOLUME_UUID = "70ea6543-39d3-4a8e-a453-5cb8a0f39bae"
LOG_SERVICE = "pureeos-stability-logs-20261116.service"
PRODUCER_CONFIG = Path("/opt/pureeos-testnet-20261217-v2/producer/config/config.ini")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
REBUILD_ROOT = Path("/opt/pureeos-rebuild25")
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


def command(*args, timeout=20):
    return subprocess.run(
        args, check=True, capture_output=True, text=True, timeout=timeout
    ).stdout.strip()


def active_chain():
    path = REBUILD_ROOT / "active.json"
    if not path.exists():
        return {"chain_id": CHAIN_ID, "writer": 8888, "reader": 8890,
                "producer_config": str(PRODUCER_CONFIG)}
    active = json.loads(path.read_text())
    config = REBUILD_ROOT / "runs" / active["tag"] / "gptgenesisbp/config/config.ini"
    if (
        not re.fullmatch(r"[0-9]{8}t[0-9]{6}", active["tag"])
        or not re.fullmatch(r"[a-f0-9]{64}", active["chain_id"])
        or (active["writer"], active["reader"]) not in ((18100, 18081), (19100, 19081))
        or Path(active["producer_config"]) != config
    ):
        raise ValueError("Unexpected managed TEST generation")
    return active


def validate_host():
    if os.geteuid() != 0 or os.uname().nodename != HOST:
        raise ValueError("Expected the existing TEST host and root SSH user")
    if command("findmnt", "-n", "-M", VOLUME, "-o", "UUID") != VOLUME_UUID:
        raise ValueError("Expected TEST storage volume is not mounted")


def space(path):
    info = os.statvfs(path)
    return {
        "available": info.f_bavail * info.f_frsize,
        "capacity": info.f_blocks * info.f_frsize,
    }


def usage_threshold():
    # The native default applies when the producer configuration has no override.
    for line in Path(active_chain()["producer_config"]).read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "resource-monitor-space-threshold":
            return int(value.split("#")[0].strip())
    return 90


def disk_allows_restart(root, threshold):
    return 100 * root["available"] > (100 - threshold) * root["capacity"]


def disk_snapshot():
    return {"root": space("/"), "volume": space(VOLUME)}


def rpc(base, chain_id=CHAIN_ID):
    request = urllib.request.Request(
        base + "/v1/chain/get_info",
        data=b"{}",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        raw = json.load(response)
    if raw["chain_id"] != chain_id:
        raise ValueError("Unexpected chain ID at " + base)
    keys = ("chain_id", "head_block_num", "head_block_time", "last_irreversible_block_num")
    return {key: raw[key] for key in keys}


def get_status():
    active = active_chain()
    result = {**disk_snapshot(), "boot_id": BOOT_ID.read_text().strip(), "chain_id": active["chain_id"]}
    result["reported_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    result["interfaces"] = {}
    for role, port in (("producer", active["writer"]), ("reader", active["reader"])):
        try:
            state = rpc(f"http://127.0.0.1:{port}", active["chain_id"])
        except (OSError, ValueError, KeyError) as exc:
            state = {"error": str(exc)}
        result["interfaces"][role] = state
    return result


def clean(expected_boot, reboot):
    # The lock covers both cleanup and scheduling. The fixed transient unit
    # prevents a concurrent invocation from scheduling a second reboot.
    shared = REBUILD_ROOT / "rebuild.lock"
    path = shared if REBUILD_ROOT.is_dir() else Path("/run/pureeos-testnet-maintenance.lock")
    with path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if BOOT_ID.read_text().strip() != expected_boot:
            raise ValueError("The server boot changed since preflight")
        before = disk_snapshot()
        command("systemctl", "start", LOG_SERVICE, timeout=180)
        command("apt-get", "clean", timeout=45)
        after = disk_snapshot()
        result = {
            "status": "CLEANED",
            "before": before,
            "after": after,
            "root_delta_bytes": after["root"]["available"] - before["root"]["available"],
        }
        if reboot:
            threshold = usage_threshold()
            if not disk_allows_restart(after["root"], threshold):
                return {**result, "status": "CLEANED_DISK_TOO_FULL_FOR_RESTART",
                        "configured_usage_threshold_percent": threshold}
            command(
                "systemd-run", "--unit=pureeos-testnet-maintenance-reboot",
                "--on-active=8s", "/usr/bin/systemctl", "reboot",
            )
            result["status"] = "CLEANED_REBOOT_QUEUED"
        return result


def main():
    try:
        validate_host()
        action = sys.argv[1]
        if action == "inspect":
            result = get_status()
        elif action in ("clean", "clean-reboot"):
            result = clean(sys.argv[2], reboot=(action == "clean-reboot"))
        else:
            raise ValueError("Unknown TEST maintenance command")
        print(json.dumps(result), flush=True)
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "HOST_COMMAND_FAILED", "error": str(exc)}), flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
