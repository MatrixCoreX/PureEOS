from contextlib import redirect_stdout
import datetime
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import ANY, patch

import remote
import testnet_maintenance as client


class MaintenanceTest(unittest.TestCase):
    def test_checks_native_space_limit_before_restart(self):
        self.assertFalse(remote.disk_allows_restart({"available": 10, "capacity": 100}, 90))
        self.assertTrue(remote.disk_allows_restart({"available": 11, "capacity": 100}, 90))

    def test_freshness_checks_original_chain_and_timestamp(self):
        now = datetime.datetime(2026, 12, 17, tzinfo=datetime.timezone.utc)
        sample = {
            "chain_id": remote.CHAIN_ID,
            "head_block_num": 300,
            "head_block_time": now.isoformat(),
            "last_irreversible_block_num": 298,
        }
        self.assertTrue(client.fresh(sample, now))
        self.assertFalse(client.fresh(sample, now + datetime.timedelta(minutes=3)))
        self.assertFalse(client.fresh({**sample, "chain_id": "another-chain"}, now))
        self.assertFalse(client.sample_advances(sample, {**sample, "head_block_num": 301}))
        self.assertTrue(client.sample_advances(
            sample, {**sample, "head_block_num": 301, "last_irreversible_block_num": 299}
        ))

    def test_ssh_disconnect_reconciles_boot_without_resending(self):
        original_boot = "c56ea59a-1a46-4afc-9611-08e1251b635a"
        last = {"status": "RECOVERY_NOT_VERIFIED", "reason": "boot unchanged"}
        with tempfile.TemporaryDirectory() as tmp:
            identity = Path(tmp) / "ssh"
            identity.touch()
            argv = ["maintenance", "--apply", "--ssh-key", str(identity),
                    "--known-hosts", str(identity)]
            with (
                patch("sys.argv", argv),
                patch.object(client, "read_host", return_value={"boot_id": original_boot}),
                patch.object(client, "connect", return_value=subprocess.CompletedProcess(
                    ["ssh"], 255, "", "Connection closed"
                )) as connect,
                patch.object(client, "wait_for_network", return_value=last) as wait,
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(client.main(), 1)
                connect.assert_called_once_with(ANY, "clean-reboot", original_boot)
                wait.assert_called_once_with(ANY, previous_boot=original_boot)
                self.assertIn("REBOOT_RECEIPT_UNAVAILABLE_CHECKING_BOOT", output.getvalue())

    def test_no_restart_when_cleaning_cannot_free_enough(self):
        with tempfile.TemporaryDirectory() as tmp:
            boot = Path(tmp) / "boot"
            boot.write_text("current-boot")
            # Use the real lock behavior with an isolated temporary path.
            lock = Path(tmp) / "host.lock"
            root = {"available": 9, "capacity": 100}
            with (
                patch.object(remote, "BOOT_ID", boot),
                patch.object(remote, "Path", return_value=lock),
                patch.object(remote, "disk_snapshot", return_value={"root": root}),
                patch.object(remote, "usage_threshold", return_value=90),
                patch.object(remote, "command") as command,
            ):
                self.assertEqual(
                    remote.clean("current-boot", reboot=True)["status"],
                    "CLEANED_DISK_TOO_FULL_FOR_RESTART",
                )
                self.assertEqual([call.args[0] for call in command.call_args_list],
                                 ["systemctl", "apt-get"])


if __name__ == "__main__":
    unittest.main()
