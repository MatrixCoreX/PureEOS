"""Initialize the staged TEST ledger and admit the 25 independent producers."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from layout import CONTRACTS, ROSTER, RUNTIME, checked, local_rpc, save, wait_until


def action(name, actor, data, contract="eosio"):
    account, _, permission = actor.partition("@")
    return {"account": contract, "name": name, "authorization": [
        {"actor": account, "permission": permission or "active"}
    ], "data": data}


def single_key(key):
    return {"threshold": 1, "keys": [{"key": key, "weight": 1}], "accounts": [], "waits": []}


def delegation(account, permission="active"):
    return {"threshold": 1, "keys": [], "accounts": [{
        "permission": {"actor": account, "permission": permission}, "weight": 1
    }], "waits": []}


def staged_info(network, port):
    info = local_rpc(port, "get_info")
    pin = network.path / "CHAIN.json"
    if pin.exists() and info["chain_id"] != json.loads(pin.read_text())["chain_id"]:
        raise ValueError("The staging RPC belongs to another chain")
    return info


def get_rows(network, table):
    response = local_rpc(network.reader.rpc, "get_table_rows", {
        "json": True, "code": "eosio", "scope": "eosio", "table": table, "limit": 100,
    })
    if response.get("more"):
        raise ValueError(f"Expected a complete table within the new 25-BP genesis: {table}")
    return response["rows"]


def block_tx_ids(block):
    for item in block["transactions"]:
        if item["status"] != "executed":
            continue
        item = item["trx"]
        yield item if isinstance(item, str) else item["id"]


class Ledger:
    """Sign once and wait for the same irreversible block from both native nodes."""

    def __init__(self, network, wallet):
        self.network = network
        self.wallet = wallet
        self.keys = network.keys
        self.journal = network.path / "private/transactions"
        self.journal.mkdir(mode=0o700, exist_ok=True)

    @property
    def ports(self):
        return (self.network.bootstrap.rpc, self.network.reader.rpc)

    def cli(self, *arguments, input_text=None):
        args = (RUNTIME / "bin/cleos", "--url", f"http://127.0.0.1:{self.ports[0]}",
                "--wallet-url", "unix://" + str(self.wallet / "keosd.sock"), *arguments)
        result = subprocess.run(
            list(map(str, args)), capture_output=True, text=True, input=input_text, timeout=45
        )
        if result.returncode:
            # Full native diagnostics and private transaction material stay in the case directory.
            path = self.journal / f"cli-error-{time.time_ns()}.txt"
            path.write_text(result.stdout + "\n" + result.stderr)
            diagnostic = next(
                (line for line in result.stderr.splitlines() if line.startswith(("Error ", "Error:"))),
                "See the local diagnostic",
            )
            raise RuntimeError(f"cleos {arguments[:2]} failed: {diagnostic[:180]}")
        return result.stdout

    def transaction(self, label, *arguments, contract=False):
        receipt = self.journal / f"{label}.receipt.json"
        intent = self.journal / f"{label}.intent.json"
        if receipt.exists():
            return json.loads(receipt.read_text())
        if intent.exists():
            raise RuntimeError(f"Reconcile the original transaction for {label} before resuming")
        try:
            signed = json.loads(self.cli(*arguments, "-j", "-x", "90", "--dont-broadcast"))
            packet = self.journal / f"{label}.signed.json"
            save(packet, signed)
            packed = json.loads(self.cli("convert", "pack_transaction", packet))
            transaction_id = hashlib.sha256(bytes.fromhex(packed["packed_trx"])).hexdigest()
            baseline = staged_info(self.network, self.ports[0])["last_irreversible_block_num"]
            save(intent, {"transaction_id": transaction_id, "start_lib": baseline})
            result = json.loads(self.cli(
                "push", "transaction", packet, "-s", "-j", "--compression", "zlib" if contract else "none",
            ))
            processed = result["processed"]
            if result["transaction_id"] != transaction_id or processed["receipt"]["status"] != "executed":
                raise ValueError("Native push returned an unexpected transaction receipt")
            block_num = processed["block_num"]

            def confirm():
                if any(staged_info(self.network, port)["last_irreversible_block_num"] < block_num
                       for port in self.ports):
                    return None
                blocks = [local_rpc(port, "get_block", {"block_num_or_id": block_num}) for port in self.ports]
                if blocks[0]["id"] != blocks[1]["id"] or any(
                    transaction_id not in set(block_tx_ids(block)) for block in blocks
                ):
                    raise ValueError("Original signed ID is missing from the same finalized block")
                return {"transaction_id": transaction_id, "block_num": block_num, "block_id": blocks[0]["id"]}

            value = wait_until(confirm, f"irreversible transaction {label}", seconds=90)
            save(receipt, value)
            print(f"{label}: irreversible block {block_num}", flush=True)
            return value
        except Exception as exc:
            print(f"Stopped at {label}: {type(exc).__name__}", flush=True)
            raise

    def actions(self, label, actions):
        return self.transaction(label, "push", "transaction", json.dumps({"actions": actions}))

    def code(self, label, account, folder, wasm=None, abi=None):
        args = ("set", "contract", account, str(folder))
        if wasm is not None:
            args += (wasm, abi)
        return self.transaction(label, *args, "-p", account + "@active", contract=True)

    def features(self, namespace="producer", method="get_supported_protocol_features"):
        raw = local_rpc(self.ports[0], method, namespace=namespace)
        if isinstance(raw, dict):
            return raw["activated_protocol_features"]
        return raw

    def activate(self, requested):
        already = self.features("chain", "get_activated_protocol_features")
        active = {item["feature_digest"] for item in already}
        for item in self.features():
            label = next(entry["value"] for entry in item["specification"]
                         if entry["name"] == "builtin_feature_codename")
            digest = item["feature_digest"]
            if label in requested and digest not in active:
                self.actions("activate-" + label.lower(), [action("activate", "eosio", {"feature_digest": digest})])
                wait_until(
                    lambda: digest in {x["feature_digest"] for x in self.features("chain", "get_activated_protocol_features")},
                    f"activation of {label}",
                )


@contextmanager
def open_signer(network):
    wallet = network.path / "private/wallet"
    wallet.mkdir(mode=0o700, exist_ok=True)
    ledger = Ledger(network, wallet)
    with (wallet / "keosd.log").open("ab") as log:
        child = subprocess.Popen([
            str(RUNTIME / "bin/keosd"), "--data-dir", str(wallet), "--config-dir", str(wallet),
            "--http-server-address", "", "--unlock-timeout", "1800",
        ], stdout=log, stderr=log)
        try:
            wait_until(
                lambda: child.poll() is None and (wallet / "keosd.sock").is_socket(),
                "dedicated Unix signer",
            )
            password = wallet / "password.txt"
            if not password.exists():
                ledger.cli("wallet", "create", "-n", "rotation25", "--file", password)
                password.chmod(0o600)
            else:
                ledger.cli("wallet", "unlock", "-n", "rotation25", input_text=password.read_text().strip() + "\n")
            imported = set()
            marker = wallet / "imported-public.txt"
            if marker.exists():
                imported = set(marker.read_text().splitlines())
            keys = [ledger.keys[n] for n in ("eosio", "civicgovlead", "civicgovauth", "civicgovcode")]
            keys.extend(ledger.keys[n]["account"] for n in ROSTER)
            for item in keys:
                if item["public"] not in imported:
                    ledger.cli("wallet", "import", "-n", "rotation25", input_text=item["private"] + "\n")
                    with marker.open("a") as out:
                        out.write(item["public"] + "\n")
            yield ledger
        finally:
            child.terminate()
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def init_stage(network):
    def anchor():
        producer = staged_info(network, network.bootstrap.rpc)
        reader = staged_info(network, network.reader.rpc)
        if producer["chain_id"] == reader["chain_id"] and reader["last_irreversible_block_num"] >= 6:
            return reader
        return None

    info = wait_until(anchor, "staged one-producer genesis")
    pin = network.path / "CHAIN.json"
    if not pin.exists():
        save(pin, {"chain_id": info["chain_id"]})
    print(f"staged TEST chain {info['chain_id']}", flush=True)


def prepare_contracts(ledger):
    ledger.code("bootstrap-bios", "eosio", CONTRACTS / "eosio.bios")
    ledger.activate({"PUREEOS_ROTATION_CONTEXT", "DISABLE_DEFERRED_TRXS_STAGE_1",
                     "DISABLE_DEFERRED_TRXS_STAGE_2", "GET_CODE_HASH", "CRYPTO_PRIMITIVES",
                     "RAM_RESTRICTIONS"})
    system_names = (
        "eosio.token", "eosio.stake", "eosio.rex", "eosio.ram", "eosio.ramfee",
        "eosio.bpay", "eosio.vpay", "eosio.saving", "eosio.fees", "eosio.msig",
        "eosio.wrap", "eosio.reserv", "civicbankers",
    )
    addresses = {name: ledger.keys["eosio"]["public"] for name in system_names}
    addresses.update({name: ledger.keys[name]["public"] for name in ("civicgovlead", "civicgovauth", "civicgovcode")})
    addresses["eosio.dev"] = addresses["civicgovlead"]
    addresses.update({name: ledger.keys[name]["account"]["public"] for name in ROSTER})
    pending = [action("newaccount", "eosio", {
        "creator": "eosio", "name": name, "owner": single_key(pub),
        "active": single_key(addresses["civicgovauth"] if name == "civicgovlead" else pub),
    }) for name, pub in addresses.items()]
    for i in range(0, len(pending), 5):
        ledger.actions(f"new-accounts-{i//5:02}", pending[i:i+5])
    ledger.code("deploy-token", "eosio.token", CONTRACTS / "eosio.token")
    ledger.actions("create-test-AIC", [action("create", "eosio.token", {
        "issuer": "eosio", "maximum_supply": "2100000000.0000 AIC",
    }, "eosio.token")])
    ledger.actions("issue-initial-test-AIC", [action("issue", "eosio", {
        "to": "eosio", "quantity": "100000000.0000 AIC", "memo": "New isolated TEST genesis",
    }, "eosio.token")])
    ledger.code("deploy-bp-pay", "eosio.bpay", CONTRACTS / "eosio.bpay")
    ledger.code("deploy-rex-results", "eosio.rex", CONTRACTS / "eosio.system/.rex", "rex.results.wasm", "rex.results.abi")
    ledger.code("deploy-powerup-results", "eosio.reserv", CONTRACTS / "eosio.system/.powerup",
                "powup.results.wasm", "powup.results.abi")
    ledger.code("deploy-fees", "eosio.fees", CONTRACTS / "eosio.fees")
    ledger.code("deploy-system", "eosio", CONTRACTS / "eosio.system")
    ledger.actions("init-core", [
        action("init", "eosio", {"version": 0, "core": "4,AIC"}),
        action("setramrate", "eosio", {"bytes_per_block": 1024}),
    ])
    ledger.actions("powerup-reserve-ram", [
        action("buyram", "eosio", {"payer": "eosio", "receiver": "eosio.reserv", "quant": "100.0000 AIC"})
    ])
    resource = {"current_weight_ratio": None, "target_weight_ratio": None, "assumed_stake_weight": None,
                "target_timestamp": None, "exponent": 2.0, "decay_secs": 86400,
                "min_price": "1.0000 AIC", "max_price": "100.0000 AIC"}
    ledger.actions("configure-powerup", [action("cfgpowerup", "eosio", {"args": {
        "net": resource, "cpu": resource, "powerup_days": 30, "min_powerup_fee": "0.0001 AIC",
    }})])
    ledger.activate({"PUREEOS_SEVEN_DAY_GOVERNANCE", "PUREEOS_SYSTEM_ACCOUNT_GOVERNANCE"})
    for account, permission, parent, member, member_permission in (
        ("civicgovlead", "upgrade", "active", "civicgovcode", "active"),
        ("eosio.dev", "upgrade", "active", "civicgovauth", "active"),
        ("eosio.dev", "active", "owner", "civicgovlead", "active"),
        ("eosio.dev", "owner", "", "civicgovlead", "owner"),
    ):
        ledger.actions(f"permission-{account}-{permission}", [
            action("updateauth", account + "@owner", {"account": account, "permission": permission,
                   "parent": parent, "auth": delegation(member, member_permission)})
        ])
    for offset in range(0, len(ROSTER), 5):
        actions = []
        for name in ROSTER[offset:offset+5]:
            actions.extend((
                action("transfer", "eosio", {"from": "eosio", "to": name,
                       "quantity": "16000.0000 AIC", "memo": "Initial TEST producer resources"}, "eosio.token"),
                action("buyram", "eosio", {"payer": "eosio", "receiver": name, "quant": "100.0000 AIC"}),
                action("delegatebw", name, {"from": name, "receiver": name,
                       "stake_net_quantity": "10.0000 AIC", "stake_cpu_quantity": "100.0000 AIC", "transfer": False}),
                action("bondbp", name, {"producer": name}),
            ))
        ledger.actions(f"initial-bp-resources-{offset//5:02}", actions)


def all_bps_synchronized(network, blocks=12):
    anchor = staged_info(network, network.reader.rpc)["last_irreversible_block_num"]
    return all(staged_info(network, node.rpc)["last_irreversible_block_num"] >= anchor - blocks
               for node in network.bps)


def start_bps(network):
    for index in range(0, len(network.bps), 5):
        nodes = network.bps[index:index+5]
        checked("systemctl", "start", *(network.unit(node) for node in nodes))
        wait_until(
            lambda: all(staged_info(network,node.rpc)["last_irreversible_block_num"] > 0 for node in nodes),
            f"starting BPs {index+1}-{index+len(nodes)}", seconds=150,
        )
    wait_until(lambda: all_bps_synchronized(network), "25 aligned native BP databases", seconds=180)


def register_bps(ledger):
    for offset in range(0, len(ROSTER), 5):
        batch = []
        for name in ROSTER[offset:offset+5]:
            key = ledger.keys[name]
            batch.extend((
                action("regproducer", name, {"producer": name, "producer_key": key["production"]["public"],
                       "url": "https://aic-test.matrixai.one", "location": 0}),
                action("regfinkey", name, {"finalizer_name": name, "finalizer_key": key["bls"]["public"],
                       "proof_of_possession": key["bls"]["proof"]}),
                action("regpeerkey", name, {"proposer_finalizer_name": name, "key": key["peer"]["public"]}),
            ))
        ledger.actions(f"register-bps-{offset//5:02}", batch)
    ledger.actions("seal-TEST-governance", [action("govinit", "eosio@owner", {
        "developer": "eosio.dev", "review_seconds": 1800, "protected_accounts": [],
    })])
    for offset in range(0, len(ROSTER), 5):
        ledger.actions(f"self-votes-{offset//5:02}", [
            action("voteproducer", name, {"voter": name, "proxy": "", "producers": [name]})
            for name in ROSTER[offset:offset+5]
        ])
