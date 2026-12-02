"""Move old emulator and replay artifacts to the existing TEST volume."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess

CASE = Path("/opt/pureeos-testnet-maintain-25-20261202-r1")
GUARD = Path("/opt/pureeos-testnet-stall-recovery-20261116-r1")
ARCHIVE = Path("/srv/pureeos-testnet-storage/cold-20261202")
ANDROID = Path("/opt/pureeos-android-wallet-20261104-r1")
REPLAY = Path("/opt/pureeos-testnet-resilience-20261110-r1")
PROOF_SOURCE = Path("/opt/pureeos-storage-recovery-20261127-r1/cold_migrate_worker_r2.py")


def fsync_directory(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def main():
    os.umask(0o077)
    expected = (CASE / "cold-proof-source.sha256").read_text().strip()
    assert hashlib.sha256(PROOF_SOURCE.read_bytes()).hexdigest() == expected
    spec = importlib.util.spec_from_file_location("verified_cold_proof", PROOF_SOURCE)
    proof = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proof)
    proof.check_volume()
    ARCHIVE.mkdir(mode=0o700, exist_ok=True)
    root_device = Path("/").stat().st_dev
    fstab = Path("/etc/fstab")
    mapped = json.loads((GUARD / "GUARD_NODE_MAP.json").read_text())
    protected = [Path(row[key]) for row in mapped.values() for key in ("data_dir", "config_dir")]
    candidates = [ANDROID / "emulator-home", REPLAY / "replay-canary-1", REPLAY / "replay-canary-2"]
    candidates += [ANDROID / f"r{i}" for i in range(1, 70)]
    candidates += [Path("/opt/pureeos-keynet-20261103-r2/observed-block-statistics"),
                   Path("/opt/pureeos-keynet-20261103-r2/pureeos-test-1.0.0-test.1")]
    for source in candidates:
        if not source.is_dir() or source.resolve() != source or source.stat().st_dev != root_device:
            continue
        if any(source == p or source in p.parents or p in source.parents for p in protected):
            continue
        if proof.active_references(source):
            continue
        target = ARCHIVE / source.parent.name / source.name
        backup = source.with_name("." + source.name + ".before-archive-20261202")
        journal = CASE / ("archive-" + source.parent.name + "-" + source.name + ".json")
        if journal.exists() or target.exists() or backup.exists():
            continue
        if any(p.is_mount() for p in source.rglob("*") if p.is_dir() and not p.is_symlink()):
            continue
        before = source.stat()
        source_digest, _ = proof.digest(source)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.mkdir(mode=0o700)
        subprocess.run(["cp", "-a", "--sparse=always", str(source) + "/.", str(target) + "/"],
                       capture_output=True, check=True, timeout=900)
        target_digest, _ = proof.digest(target)
        assert target_digest == source_digest
        subprocess.run(["sync", "-f", str(target)], check=True, timeout=120)
        assert proof.digest(source)[0] == source_digest and not proof.active_references(source)
        proof.check_volume()
        line = f"{target} {source} none bind,nofail,x-systemd.requires-mounts-for=/srv/pureeos-testnet-storage 0 0\n"
        assert line not in fstab.read_text()
        state = {"source":str(source), "target":str(target), "before":source_digest, "utc":proof.now()}
        proof.save(journal, {**state, "phase":"VERIFIED"})
        source.rename(backup)
        try:
            source.mkdir(mode=stat.S_IMODE(before.st_mode))
            os.chown(source, before.st_uid, before.st_gid)
            subprocess.run(["mount", "--bind", str(target), str(source)], check=True, timeout=20)
            assert source.is_mount() and source.stat().st_ino == target.stat().st_ino
            assert source.stat().st_dev == target.stat().st_dev != root_device
            with fstab.open("a") as file:
                file.write(line)
                file.flush()
                os.fsync(file.fileno())
        except BaseException:
            if line not in fstab.read_text():
                if source.is_mount():
                    subprocess.run(["umount", str(source)], check=True, timeout=20)
                if source.exists():
                    source.rmdir()
                backup.rename(source)
            raise
        proof.save(journal, {**state, "phase":"PERSISTENT_BIND"})
        assert not proof.active_references(backup) and backup.stat().st_ino == before.st_ino
        shutil.rmtree(backup)
        fsync_directory(source.parent)
        proof.save(journal, {**state, "phase":"COMPLETE"})
        print(json.dumps({**state, "phase":"COMPLETE"}), flush=True)
        st = os.statvfs("/")
        if st.f_bavail * st.f_frsize >= 27 * 1024**3:
            break
    subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=25)
    st = os.statvfs("/")
    proof.save(CASE / "ARCHIVE_RESULT.json", {"status":"COMPLETE", "root_free_GiB":st.f_bavail * st.f_frsize / 1024**3,
                                             "verified_roots":len(list(CASE.glob("archive-*.json"))), "utc":proof.now()})


if __name__ == "__main__":
    main()
