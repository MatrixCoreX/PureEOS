"""Local staging for a clean 25-producer PureEOS TEST network."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import subprocess
import time
import urllib.error
import urllib.request

HOME = Path("/opt/pureeos-rebuild25")
RUNS = HOME / "runs"
RUNTIME = Path("/opt/pureeos-dev-account-genesis-20261105-r1/runtime-5")
CONTRACTS = RUNTIME.parent / "real-contracts"
UNITS = Path("/etc/systemd/system")
HOST = "pureeos-test45-20261102-ac0414"
NATIVE_SHA = "946a52fb7331baca06779995fe30e59ab7e55c534b448f8376847a00e9fa2397"
SYSTEM_SHA = "b591ca661e8256b7d1c7370fe11e5825427c98b4f84eceb3cdf735c06e5e8170"
TOKEN_SHA = "f8c5fbfb14bbab7da4f5bd3cb04a2a8967c5e0d39f5794eb12768a13e1375d0c"
ROSTER = (
    "gptgenesisbp", "bytedancelab", "canadamilaai", "cohereclouds", "londonucllab",
    "perplexityai", "torontovectr", "nvidiaailabs", "tencentailab", "alibabaailab",
    "deepmindtech", "berlintulab2", "bostonmitcs1", "minimaxaihub", "moonshottech",
    "zurichethcs1", "sydneyunsw11", "openaimode11", "anthropicl11", "genevacern11",
    "stabilityh11", "deepseekla11", "parisinria11", "seoulkaist11", "mistralclo11",
)
APPROVED_CODE = (
    "373b66b2994c3131ce6c9c3d4526fdf836c0ac2c36d8265b2239d61e75ca2ceb",
    SYSTEM_SHA,
    "a67721fce63c8cbad1fcc3f05d88017c4a5fa9ea67543c6b0ed03cbcd3a8f8aa",
)


def checked(*args, timeout=90, input_text=None):
    return subprocess.run(
        list(map(str, args)), input=input_text, check=True, capture_output=True,
        text=True, timeout=timeout,
    ).stdout.strip()


def write(path, content, mode=0o600):
    with path.open("x", encoding="utf-8") as out:
        out.write(content)
        out.flush()
        os.fsync(out.fileno())
    path.chmod(mode)


def save(path, value, mode=0o600):
    write(path, json.dumps(value, indent=2, sort_keys=True) + "\n", mode)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local_rpc(port, method, data=None, namespace="chain", timeout=6):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/{namespace}/{method}",
        data=json.dumps({} if data is None else data).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def wait_until(probe, description, seconds=120):
    limit = time.monotonic() + seconds
    last_error = None
    while time.monotonic() < limit:
        try:
            value = probe()
            if value:
                return value
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            last_error = exc
        time.sleep(1)
    raise RuntimeError(f"{description} timed out: {last_error}")


def validate_environment():
    if os.geteuid() != 0 or os.uname().nodename != HOST:
        raise ValueError("This controller belongs to the managed TEST instance")
    for path, want in (
        (RUNTIME / "libexec/nodeos", NATIVE_SHA),
        (CONTRACTS / "eosio.system/eosio.system.wasm", SYSTEM_SHA),
        (CONTRACTS / "eosio.token/eosio.token.wasm", TOKEN_SHA),
    ):
        if sha(path) != want:
            raise ValueError(f"Unexpected binary or contract: {path.name}")
    info = os.statvfs("/")
    if info.f_bavail * info.f_frsize < 25 * 1024**3:
        raise ValueError("Need the existing 25 GiB TEST admission floor on the root disk")


def key(bls=False):
    tool = RUNTIME / "bin" / ("helios-util" if bls else "cleos")
    args = ("bls", "create", "key", "--to-console") if bls else ("create", "key", "--to-console")
    fields = dict(line.split(": ", 1) for line in checked(tool, *args).splitlines() if ": " in line)
    result = {"public": fields["Public key"], "private": fields["Private key"]}
    if bls:
        result["proof"] = fields["Proof of Possession"]
    return result


@dataclass(frozen=True)
class Node:
    name: str
    rpc: int
    p2p: int


@dataclass(frozen=True)
class Network:
    tag: str
    bank: int

    @property
    def path(self):
        return RUNS / self.tag

    @property
    def bootstrap(self):
        return Node("bootstrap", self.bank + 80, self.bank + 85)

    @property
    def reader(self):
        return Node("reader", self.bank + 81, self.bank + 86)

    @property
    def bps(self):
        return tuple(Node(n, self.bank + 100 + i, self.bank + 200 + i) for i, n in enumerate(ROSTER))

    @property
    def ship(self):
        return self.bank + 87

    def unit(self, node):
        return f"pureeos-r25-{self.tag}-{node.name}.service"

    @property
    def keys(self):
        return json.loads((self.path / "private/keys.json").read_text())

    @classmethod
    def load(cls, root):
        manifest = json.loads((root / "LAYOUT.json").read_text())
        layout = cls(manifest["tag"], manifest["bank"])
        if root != layout.path or layout.bank not in (18000, 19000):
            raise ValueError("Unexpected generation layout")
        return layout


def node_settings(network, node, keys):
    options = [
        "plugin = eosio::chain_api_plugin",
        "plugin = eosio::net_api_plugin",
        f"http-server-address = 127.0.0.1:{node.rpc}",
        f"p2p-listen-endpoint = 127.0.0.1:{node.p2p}",
        "chain-state-db-size-mb = 512",
        "chain-state-db-guard-size-mb = 32",
        "chain-threads = 1",
        "http-threads = 1",
        "max-clients = 64",
        "p2p-max-nodes-per-host = 64",
        "validation-mode = full",
        "wasm-runtime = eos-vm-jit",
        "resource-monitor-space-absolute-gb = 8",
        "experimental-parallel-validation-threads = 2",
        "experimental-parallel-validation-batch-size = 6",
        "experimental-parallel-engine = jit",
        "experimental-parallel-production = true",
    ] + [f"experimental-parallel-code-hash = {value}" for value in APPROVED_CODE]
    if node == network.reader:
        options.extend((
            "vote-threads = 0", "plugin = eosio::state_history_plugin",
            f"state-history-endpoint = 127.0.0.1:{network.ship}",
            "trace-history = true", "chain-state-history = true",
            f"p2p-peer-address = 127.0.0.1:{network.bootstrap.p2p}",
            f"p2p-peer-address = 127.0.0.1:{network.bps[0].p2p}",
        ))
        return options
    name = "eosio" if node == network.bootstrap else node.name
    signing = (keys["eosio"], keys["genesis_bls"]) if node == network.bootstrap else (
        keys[node.name]["production"], keys[node.name]["bls"]
    )
    options.extend((
        "plugin = eosio::producer_plugin", f"producer-name = {name}", "vote-threads = 1",
        f"enable-stale-production = {'true' if node == network.bootstrap else 'false'}",
    ))
    options.extend(f"signature-provider = {item['public']}=KEY:{item['private']}" for item in signing)
    if node == network.bootstrap:
        options.append("plugin = eosio::producer_api_plugin")
    else:
        peer = keys[node.name]["peer"]
        options.extend((
            "peer-private-key = " + json.dumps([peer["public"], peer["private"]]),
            f"p2p-bp-gossip-endpoint = {node.name},127.0.0.1:{node.p2p},127.0.0.1",
            f"p2p-peer-address = 127.0.0.1:{network.bootstrap.p2p}",
            f"p2p-peer-address = 127.0.0.1:{network.reader.p2p}",
        ))
        options.extend(f"p2p-peer-address = 127.0.0.1:{peer.p2p}"
                       for peer in mesh_peers(network, node))
    return options


def mesh_peers(network, node):
    ordered = sorted(network.bps, key=lambda peer: peer.name)
    index = ordered.index(node)
    neighbors = ordered[(index + 1) % len(ordered)], ordered[(index + 2) % len(ordered)]
    hubs = ordered[0], ordered[8], ordered[16], ordered[24]
    return tuple(dict.fromkeys(peer for peer in (*neighbors, *hubs) if peer != node))


def make_unit(network, node, keys, uid, gid):
    base = network.path / node.name
    for directory in (base, base / "config", base / "data"):
        directory.mkdir(mode=0o700)
        os.chown(directory, uid, gid)
    config = base / "config/config.ini"
    write(config, "\n".join(node_settings(network, node, keys)) + "\n")
    os.chown(config, uid, gid)
    command = f"{RUNTIME}/bin/nodeos --config-dir {base}/config --data-dir {base}/data"
    start = base / "start.sh"
    write(start, (
        f"#!/bin/sh\nset -eu\nif test -s {base}/data/blocks/blocks.log; then\n"
        f"  exec {command}\nfi\nexec {command} --genesis-json {network.path}/genesis.json\n"
    ), 0o755)
    write(UNITS / network.unit(node), (
        f"[Unit]\nDescription=PureEOS TEST generation {network.tag} {node.name}\n"
        "After=network-online.target\nWants=network-online.target\n"
        "[Service]\nUser=pureeostest\nGroup=pureeostest\n"
        f"ExecStart={start}\nRestart=on-failure\nRestartPreventExitStatus=2\n"
        "RestartSec=10s\nTimeoutStopSec=120s\nLimitNOFILE=65536\n"
        "NoNewPrivileges=yes\n[Install]\nWantedBy=multi-user.target\n"
    ), 0o644)


def prepare(bank):
    tag = datetime.now(timezone.utc).strftime("%Y%m%dt%H%M%S")
    network = Network(tag, bank)
    ports = {network.ship}
    for node in (network.bootstrap, network.reader, *network.bps):
        ports.update((node.rpc, node.p2p))
    for listener in checked("ss", "-ltnH").splitlines():
        port = listener.split()[3].rsplit(":", 1)[-1]
        if port.isdecimal() and int(port) in ports:
            raise ValueError(f"Staging port {port} is already in use")
    uid, gid = pwd.getpwnam("pureeostest")[2:4]
    RUNS.mkdir(mode=0o755, exist_ok=True)
    RUNS.chmod(0o755)
    network.path.mkdir(mode=0o750)
    os.chown(network.path, 0, gid)
    network.path.chmod(0o750)
    private = network.path / "private"
    private.mkdir(mode=0o700)
    keys = {"eosio": key(), "genesis_bls": key(bls=True),
            "civicgovlead": key(), "civicgovauth": key(), "civicgovcode": key()}
    for name in ROSTER:
        keys[name] = {"account": key(), "production": key(), "bls": key(bls=True), "peer": key()}
    save(private / "keys.json", keys)
    now = datetime.now(timezone.utc)
    genesis = {
        "initial_timestamp": now.strftime("%Y-%m-%dT%H:%M:%S.000"),
        "initial_key": keys["eosio"]["public"],
        "initial_configuration": json.loads((HOME / "genesis-parameters.json").read_text()),
        "initial_savanna": {
            "version": 2, "finalizer_key": keys["genesis_bls"]["public"],
            "proof_of_possession": keys["genesis_bls"]["proof"],
        },
    }
    save(network.path / "genesis.json", genesis, 0o644)
    save(network.path / "LAYOUT.json", {"tag": tag, "bank": bank, "roster": list(ROSTER)})
    for node in (network.bootstrap, network.reader, *network.bps):
        make_unit(network, node, keys, uid, gid)
    checked("systemctl", "daemon-reload")
    checked("systemctl", "start", network.unit(network.bootstrap), network.unit(network.reader))
    return network
