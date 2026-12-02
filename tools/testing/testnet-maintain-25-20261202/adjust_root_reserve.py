"""Keep a 2% root-only reserve while preserving the 25 GiB BP admission floor."""
from pathlib import Path
import json
import os
import re
import subprocess

CASE = Path("/opt/pureeos-testnet-maintain-25-20261202-r1")
DEVICE = "/dev/vda2"
UUID = "68966df0-e527-4f0a-a89e-ef9fa7afa3e1"


def read_superblock():
    output = subprocess.check_output(["tune2fs", "-l", DEVICE], text=True, timeout=12)
    names = ("Filesystem UUID", "Block count", "Reserved block count", "Block size")
    return {name:re.search(r"(?m)^" + re.escape(name) + r":\s*(\S+)", output).group(1)
            for name in names}


def available():
    state = os.statvfs("/")
    return state.f_bavail * state.f_frsize


def main():
    target = subprocess.check_output(["findmnt","-n","-o","SOURCE,FSTYPE","--target","/"], text=True, timeout=10)
    assert target.split() == [DEVICE, "ext4"]
    before = read_superblock()
    assert before["Filesystem UUID"] == UUID
    total = int(before["Block count"])
    old = int(before["Reserved block count"])
    size = int(before["Block size"])
    new = total * 2 // 100
    assert old == 1688602 and new < old and new * size >= 3 * 1024**3
    first = available()
    marker = CASE / "ROOT_RESERVE_BEFORE.json"
    with marker.open("x") as file:
        json.dump({"superblock":before,"available_bytes":first,
                   "rollback_reserved_block_count":old}, file, indent=2)
        file.flush()
        os.fsync(file.fileno())
    subprocess.run(["tune2fs","-r",str(new),DEVICE],check=True,timeout=15,capture_output=True)
    after = read_superblock()
    assert before["Filesystem UUID"] == after["Filesystem UUID"]
    assert int(after["Reserved block count"]) == new
    result = {"status":"PASS_ROOT_RESERVE_ADJUSTED", "before":before, "after":after,
              "before_available":first, "after_available":available(),
              "root_only_reserve_bytes":new * size, "bytes_reallocated_from_reserve":(old-new)*size}
    (CASE / "ROOT_RESERVE_RESULT.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result),flush=True)


if __name__=="__main__":
    main()
