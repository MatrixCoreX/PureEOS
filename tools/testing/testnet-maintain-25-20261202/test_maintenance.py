"""Checks for the real admission and immutable receipt paths without a server."""
import ast
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

SOURCE = Path(__file__).with_name("maintain_pool.py")
functions = {"healthy", "reconcile_existing", "decide"}
tree = ast.parse(SOURCE.read_text())
module = ast.Module(body=[node for node in tree.body
                         if isinstance(node, ast.FunctionDef) and node.name in functions], type_ignores=[])
repo_helpers = SOURCE.parent.parent / "testnet-auto-replacement-20261119"
workspace_helpers = SOURCE.parents[2] / "release-work-20261119/testnet-cpu-stability-r1"
if repo_helpers.is_dir():
    sys.path.insert(0, str(repo_helpers))
elif workspace_helpers.is_dir():
    sys.path.insert(0, str(workspace_helpers))


class MaintenanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.receipt = {"transaction_id":"original", "block_id":"canonical", "block_num":19}
        self.adapter = Mock()
        self.guard = Mock(CHAIN="testnet")
        self.guard.rpc.side_effect = [
            {"chain_id":"testnet", "last_irreversible_block_num":22},
            {"id":"canonical"},
        ]
        self.load = Mock(return_value={"transaction_id":"original", "cursor":18})
        self.save = Mock()
        self.scope = {"MAX_CPU":90, "ROOT":Path(self.tmp.name), "guard":self.guard,
                      "NEXT_STAGE":{"SYNCHRONIZED":("register","REGISTERED")},
                      "load":self.load, "save":self.save, "now":lambda:"future",
                      "result":lambda status, **kwargs:{"status":status,**kwargs}}
        exec(compile(module, str(SOURCE), "exec"), self.scope)
        self.context = dict(eligible=22, policy_count=21, threshold=15, recent=21, all_running=True,
                            head_age=0.4, LIB_age=2, cpu_pressure60=85, RAM=2*1024**3,
                            swap_free=12*1024**3, disk=26*1024**3)

    def test_admission_window_keeps_resource_and_quorum_guards(self):
        healthy = self.scope["healthy"]
        self.assertTrue(healthy(self.context))
        for fail in ({"cpu_pressure60":90.01}, {"disk":25*1024**3-1}, {"recent":18},
                     {"LIB_age":5.01}, {"eligible":25}, {"threshold":14}, {"all_running":False}):
            with self.subTest(fail=fail):
                self.assertFalse(healthy({**self.context, **fail}))

    def test_original_registration_finalizes_without_sign_or_rebroadcast(self):
        self.adapter.reconcile.return_value = (self.receipt, 20)
        job = dict(stage="SYNCHRONIZED", id="test", name="new", replaces="old")
        outcome = self.scope["reconcile_existing"](self.adapter, job)
        self.assertEqual(outcome["status"], "PASS_ONE_AUTOMATIC_OWNED_REPLACEMENT")
        self.assertEqual(job["stage"], "COMPLETE")
        self.adapter.commit_roster.assert_called_once()
        self.adapter.transaction.assert_not_called()
        self.adapter.open_signer.assert_not_called()

    def test_mismatched_chain_receipt_keeps_original_job_in_place(self):
        self.adapter.reconcile.return_value = (self.receipt, 20)
        self.guard.rpc.side_effect = [{"chain_id":"testnet", "last_irreversible_block_num":22}, {"id":"other"}]
        job = dict(stage="SYNCHRONIZED", id="test", name="new", replaces="old")
        with self.assertRaises(AssertionError):
            self.scope["reconcile_existing"](self.adapter, job)
        self.assertEqual(job["stage"], "SYNCHRONIZED")
        self.adapter.commit_roster.assert_not_called()
        self.save.assert_not_called()

    def test_interrupted_signing_does_not_retry(self):
        self.load.return_value = {"status":"SIGNING_NO_BROADCAST"}
        with self.assertRaisesRegex(RuntimeError, "HOLD_INTERRUPTED_SIGNING"):
            self.scope["reconcile_existing"](self.adapter, dict(stage="SYNCHRONIZED", id="test"))
        self.adapter.reconcile.assert_not_called()
        self.adapter.transaction.assert_not_called()

    def test_same_day_exemption_is_limited_to_exact_scoped_ban(self):
        from replacement_policy import admission, FUND_UNITS, MAX_TOTAL_UNITS, RAM_UNITS

        self.load.return_value = {"enabled":True, "target_BPs":25, "bank":"civicbankers"}
        context = {**self.context, "bank_units":500000000}
        scoped = {"owner":"scoped", "ban_block_id":"canonical", "ban_block_num":10}
        unrelated = {"owner":"scoped", "ban_block_id":"other", "ban_block_num":11}
        self.scope.update(
            admission=admission, FUND_UNITS=FUND_UNITS, RAM_UNITS=RAM_UNITS,
            MAX_TOTAL_UNITS=MAX_TOTAL_UNITS, job_states=lambda:[],
            REQUESTED_BANS={"scoped":"canonical"}, job_id=lambda owner, block:(owner, block),
            spending=lambda jobs:{"daily_jobs":2,"daily_units":2*(FUND_UNITS+RAM_UNITS),
                                  "total_units":0,"since_last":20},
            reserve=Mock(return_value={"status":"RESERVED_ONE_OWNED_REPLACEMENT"}),
            result=lambda status, context=None, **kwargs:{"status":status,**kwargs},
        )
        decide = self.scope["decide"]
        self.adapter.context.return_value = (context, [unrelated])
        self.assertEqual(decide(self.adapter)["status"], "WAIT_DAILY_BUDGET")
        self.adapter.context.return_value = (context, [unrelated, scoped])
        self.assertEqual(decide(self.adapter)["status"], "NEEDS_HEALTH_WINDOW")
        self.scope["reserve"].assert_not_called()
        self.assertEqual(decide(self.adapter, allow_window=True)["status"], "RESERVED_ONE_OWNED_REPLACEMENT")
        self.scope["reserve"].assert_called_once_with(self.adapter, scoped, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
