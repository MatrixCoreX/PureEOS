"""Drive the ongoing timer through this request's three owned replacements."""
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path("/opt/pureeos-testnet-cpu-stability-20261119-r1")
CASE = Path("/opt/pureeos-testnet-maintain-25-20261202-r1")
OWNERS = {"parisinriaai", "seoulkaistai", "mistralcloud"}
SERVICE = "pureeos-auto-replacement-20261119.service"


def cpu_pressure():
    s = Path("/proc/pressure/cpu").read_text().splitlines()[0]
    return float(next(part.split("=")[1] for part in s.split() if part.startswith("avg60=")))


def main():
    for _ in range(180):
        jobs = [json.loads(path.read_text()) for path in (ROOT / "jobs").glob("*/STATE.json")]
        selected = {j["replaces"]:j for j in jobs if j["replaces"] in OWNERS}
        if set(selected) == OWNERS and all(j["stage"] == "COMPLETE" for j in selected.values()):
            print(json.dumps({"status":"REQUESTED_THREE_COMPLETE",
                              "jobs":[{"name":j["name"], "stage":j["stage"]} for j in selected.values()]}), flush=True)
            return
        s = os.statvfs("/")
        in_flight = any(j["stage"] != "COMPLETE" for j in selected.values())
        if s.f_bavail * s.f_frsize >= 25 * 1024**3 and (cpu_pressure() <= 90 or in_flight):
            subprocess.run(["systemctl", "start", "--no-block", SERVICE], check=True, timeout=12)
        time.sleep(20)


if __name__ == "__main__":
    main()
