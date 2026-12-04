# *tests the installer without a cluster* OwO tests/test_installer.py: tests for INSTALLER logic (summary in the
# docstring)! ^w^
"""Installer logic that must work on any cluster: parsing, defaults, validation (no Proxmox needed)."""

# tomllib, pytest, and the installer modules under test UwU
import tomllib

import pytest

from installer import answers as A
from installer import discover as D
from installer.appliance import config_toml, appliance_env
from installer.network import _new_lines

# Captured `ip -j` output for a node whose default route goes through a VLAN interface (vmbr0.20) >w<
ROUTES = [{"dst": "default", "gateway": "10.0.20.1", "dev": "vmbr0.20"}]
LINKS = [{"ifname": "vmbr0.20", "link": "vmbr0", "linkinfo": {"info_kind": "vlan", "info_data": {"id": 20}}},
         {"ifname": "vmbr0"}]
ADDRS = [{"ifname": "lo", "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}]},
         {"ifname": "vmbr0.20", "addr_info": [{"family": "inet", "local": "10.0.20.11", "prefixlen": 24}]},
         {"ifname": "vmbr9", "addr_info": [{"family": "inet", "local": "172.30.0.11", "prefixlen": 24}]}]


# facts(): a made-up node (storages of every kind, bridges, the management network, used VM ids...), with any field
# overridable OwO
def facts(**over) -> D.Facts:
    st = D.parse_storages(
        [{"storage": "local", "type": "dir", "content": "iso,vztmpl,backup", "avail": 50 * 2**30, "total": 90 * 2**30, "active": 1},
         {"storage": "local-lvm", "type": "lvmthin", "content": "images,rootdir", "avail": 300 * 2**30, "active": 1},
         {"storage": "thick", "type": "lvm", "content": "images", "avail": 900 * 2**30, "active": 1},
         {"storage": "ceph", "type": "rbd", "content": "images", "avail": 800 * 2**30, "active": 1, "shared": 1}],
        {"local": {"path": "/var/lib/vz"}})
    br = D.parse_bridges([
        {"iface": "vmbr0", "type": "bridge", "bridge_ports": "eno1", "bridge_vlan_aware": 1, "active": 1},
        {"iface": "vmbr9", "type": "bridge", "bridge_ports": "eno2", "cidr": "172.30.0.11/24", "active": 1},
        {"iface": "vmbr100", "type": "bridge", "bridge_ports": "", "bridge_vlan_aware": 1, "active": 1},
        {"iface": "eno1", "type": "eth"}])
    bridge, vlan, ip, net, gw = D.parse_mgmt(ROUTES, LINKS, ADDRS)
    base = dict(pve_version="8.4.1", node="pve-a", node_ip=ip, cluster_name="lab", nodes=[{"name": "pve-a", "ip": ip, "online": True}],
                cpu_threads=16, cpu_flags={"sse4_2"}, mem_total=64 * 2**30, mem_free=40 * 2**30, storages=st, bridges=br,
                mgmt_bridge=bridge, mgmt_vlan=vlan, mgmt_network=net, mgmt_gateway=gw,
                networks=D.parse_networks(ADDRS, [{"dst": "192.168.77.0/24", "gateway": "10.0.20.254"}]),
                nameservers=["10.0.20.53"], search_domain="lab.example", used_vmids={100, 101, 4000, 4500},
                vm_pools={100: "", 101: "", 4000: "", 4500: ""}, pools=set(), users={"root@pam": ""},
                roles={}, privileges={"VM.Monitor", "VM.Allocate", "Sys.Audit"}, valor_templates=[],
                pending_network_changes=False)
    base.update(over)
    return D.Facts(**base)


# CAT: a tiny OS catalog ^w^
CAT = {"ubuntu-24.04": {}, "debian-13": {}}


# The management network is found through the VLAN interface; reserved networks include routes, not loopback UwU
def test_mgmt_on_vlan_interface():
    f = facts()
    assert (f.mgmt_bridge, f.mgmt_vlan, f.node_ip, f.mgmt_network, f.mgmt_gateway) == \
        ("vmbr0", 20, "10.0.20.11", "10.0.20.0/24", "10.0.20.1")
    assert f.networks == ["10.0.20.0/24", "172.30.0.0/24", "192.168.77.0/24"]     # routes too, no loopback


# resolv.conf (skipping the local 127.x resolver) and CPU flags >w<
def test_resolv_and_cpu_flags():
    assert D.parse_resolv("search a.b c\nnameserver 127.0.0.53\nnameserver 9.9.9.9\n") == (["9.9.9.9"], "a.b")
    assert "aes" in D.parse_cpu_flags("processor: 0\nflags\t\t: fpu sse aes avx\n")


# Defaults are DETECTED, not hard-coded: a linked-clone storage (never plain LVM), the management bridge and VLAN, the
# next free id block, networks, DNS, snippets, the name, and the next free bridge name OwO
def test_defaults_are_detected_not_hardcoded():
    f = facts()
    a = A.defaults(f)
    assert a.vm_storage == "local-lvm" or a.vm_storage == "ceph"          # linked clones; plain LVM never
    assert a.range_storage != "thick"
    assert (a.vm_bridge, a.vm_vlan) == ("vmbr0", 20)
    assert a.vmid_start == 5000                                          # 4000-4999 is taken
    assert a.allowed_networks == ["10.0.20.0/24"]
    assert a.reserved_networks == f.networks
    assert a.vm_dns == ["10.0.20.53"] and a.vm_domain == "lab.example"
    assert a.snippets_storage == "local"
    assert a.instance_name == "VALOR lab"
    name, create = A.resolve_bridge(a, f)
    assert (name, create) == ("vmbr101", True)                           # vmbr100 exists


# Validation catches every bad choice at once; good settings have no problems ^w^
def test_validation_catches_bad_choices():
    f = facts()
    a = A.defaults(f, {"range_storage": "thick", "vm_ip": "10.0.20.50/24", "vm_gateway": "10.9.9.9",
                       "range_bridge": "vmbr9", "vmid_start": 4000, "tls": "own", "id": "Bad"})
    errs = "\n".join(A.problems(a, f, CAT))
    for needle in ("linked clones", "vm_gateway", "physical ports", "vmid_start", "tls_cert", "id:"):
        assert needle in errs, needle
    good = A.defaults(f, {"range_storage": "ceph", "vm_storage": "ceph"})
    assert A.problems(good, f, CAT) == []


# An answers file round-trips exactly; unknown settings are refused UwU
def test_answers_file_roundtrip(tmp_path):
    f = facts()
    a = A.defaults(f, {"vm_ip": "10.0.20.50/24", "vm_gateway": "10.0.20.1", "allowed_networks": ["10.0.20.0/24", "10.8.0.0/16"]})
    p = tmp_path / "a.toml"
    p.write_text(a.to_toml())
    back = A.defaults(f, A.load_file(p))
    assert back == a
    p.write_text("[web]\nnot_a_setting = 1\n")
    with pytest.raises(ValueError):
        A.load_file(p)


# The generated config.toml is valid TOML with every required setting, and the appliance settings are right >w<
def test_generated_config_is_valid_and_complete():
    f = facts()
    a = A.defaults(f)
    cfg = tomllib.loads(config_toml(a, f, "vmbr101", "10.0.20.11", "PEM", "10.0.20.50"))
    from valor.config import REQUIRED
    flat = {k: v for section in cfg.values() for k, v in section.items()}
    assert all(flat.get(k) for k in REQUIRED)
    assert flat["uplink_vlan"] == 20 and flat["vmid_min"] == 5000 and flat["vmid_max"] == 5899
    assert cfg["web"]["appliance_vmid"] == 5999
    env = appliance_env(a, f, "install", "10.0.20.11")
    assert 'ALLOWED_NETWORKS="10.0.20.0/24"' in env and 'SSH_FROM="10.0.20.11"' in env


# The network change check: adding a bridge removes nothing; changing an existing line is caught OwO
def test_bridge_change_check():
    before = "auto lo\niface lo inet loopback\n\nauto vmbr0\niface vmbr0 inet static\n"
    after = before + "\nauto vmbr101\niface vmbr101 inet manual\n\tbridge-ports none\n"
    removed, added = _new_lines(before, after)
    assert removed == [] and "iface vmbr101 inet manual" in added
    removed, _ = _new_lines(before, after.replace("iface vmbr0 inet static", "iface vmbr0 inet dhcp"))
    assert removed == ["iface vmbr0 inet static"]


# Proxmox 8 gets VM.Monitor instead of the newer guest-agent privileges ^w^
def test_pve8_privileges():
    from installer.identity import roles
    r = roles(facts())
    assert "VM.Monitor" in r["ValorEngine"] and not any("GuestAgent" in p for p in r["ValorEngine"])


# Two installer runs writing the record at once don't lose each other's changes UwU
def test_record_merges_concurrent_runs(tmp_path, monkeypatch):
    """Two installer runs (e.g. template builds in two shells) must not overwrite each other's record entries."""
    import json
    from installer import record as R
    monkeypatch.setattr(R, "RECORD_DIR", tmp_path / "rec")
    monkeypatch.setattr(R, "LOCK_DIR", tmp_path / "lock")
    first = R.Record("valor")
    first.set("vm", {"vmid": 5100, "ip": "dhcp"})
    snapshot = json.loads(first.path.read_text())
    a, b = R.Record("valor", json.loads(json.dumps(snapshot))), R.Record("valor", json.loads(json.dumps(snapshot)))
    a.add_template({"os": "rocky-10", "vmid": 5900, "built": True})
    b.set("vm", {"vmid": 5100, "ip": "192.168.1.87"})          # e.g. an upgrade, started before a's write
    b.add_template({"os": "kali", "vmid": 5902, "built": True})
    a.set("windows_password_5900", "x")                        # a still holds the old "vm": must not win
    a.mark("templates")
    disk = json.loads(a.path.read_text())
    assert [t["vmid"] for t in disk["objects"]["templates"]] == [5900, 5902]
    assert disk["objects"]["vm"]["ip"] == "192.168.1.87" and disk["objects"]["windows_password_5900"] == "x"
    assert disk["steps"] == {"templates": "done"}


# A retired template stays removed even when another run still remembers it >w<
def test_record_retired_template_stays_removed(tmp_path, monkeypatch):
    import json
    from installer import record as R
    monkeypatch.setattr(R, "RECORD_DIR", tmp_path / "rec")
    monkeypatch.setattr(R, "LOCK_DIR", tmp_path / "lock")
    a = R.Record("valor")
    a.add_template({"os": "rocky-10", "vmid": 5900, "built": True})
    b = R.Record("valor", json.loads(a.path.read_text()))        # another run that still knows the old template
    a.add_template({"os": "rocky-10", "vmid": 5908, "built": True})
    a.remove_template(5900)
    b.set("vm", {"vmid": 5999})                                    # must not bring 5900 back
    disk = json.loads(a.path.read_text())
    assert [t["vmid"] for t in disk["objects"]["templates"]] == [5908] and disk["objects"]["vm"] == {"vmid": 5999}


# Formatting differences (spaces vs tabs, comments, letter case) don't count as network changes OwO
def test_bridge_check_ignores_formatting():
    """A hand-edited interfaces file (spaces, comments) rewritten by Proxmox (tabs) is not a change."""
    before = ("# my notes\nauto lo\niface lo inet loopback\n\niface eth0 inet manual\n\nauto vmbr0\n"
              "iface vmbr0 inet static\n    address 10.0.0.10/24\n    gateway 10.0.0.1\n    bridge-ports eth0\n"
              "    hwaddress BC:24:11:5B:3B:FD\n    bridge-stp off\n    bridge-fd 0\n")
    after = ("auto lo\niface lo inet loopback\n\niface eth0 inet manual\n\nauto vmbr0\niface vmbr0 inet static\n"
             "\taddress 10.0.0.10/24\n\tgateway 10.0.0.1\n\tbridge-ports eth0\n\tbridge-stp off\n\tbridge-fd 0\n"
             "\thwaddress bc:24:11:5b:3b:fd\n\nauto vmbr100\niface vmbr100 inet manual\n\tbridge-ports none\n"
             "\tbridge-vlan-aware yes\n")
    removed, added = _new_lines(before, after)
    assert removed == [] and "auto vmbr100" in added
    removed, _ = _new_lines(before, after.replace("\tgateway 10.0.0.1\n", ""))
    assert removed == ["gateway 10.0.0.1"]


# FakeGuest: a VALOR VM whose guest agent can be "restarting" (None = the call fails like pvesh does then); the first
# state answers provision()'s "is an earlier setup still running?" check UwU
class FakeGuest:
    """Answers provision()'s guest-agent calls: state checks and log reads come from the given lists, in order."""

    def __init__(self, states, logs, launch_lost=False):
        self.states, self.logs, self.scripts, self.files = list(states), list(logs), [], {}
        self.launch_lost = launch_lost

    def check(self, node, vmid, body, timeout=120):
        from installer.sh import CommandError
        self.scripts.append(body)
        if "&& echo running" in body:
            state = self.states.pop(0)
            if state is None:
                raise CommandError(["pvesh"], 255, "", "Agent error: PID 123 does not exist")
            return state + "\n"
        if "systemd-run" in body and self.launch_lost:     # the unit started, then setup restarted the agent
            raise CommandError(["pvesh"], 255, "", "Agent error: PID 99 does not exist")
        return ""

    def write_file(self, node, vmid, path, data, mode="0600"):
        self.files[path] = data

    def read_file(self, node, vmid, path):
        from installer.sh import CommandError
        log = self.logs.pop(0) if len(self.logs) > 1 else self.logs[0]
        if log is None:
            raise CommandError(["pvesh"], 255, "", "QEMU guest agent is not running")
        return log


# provision(): run it against a FakeGuest, with no payload to build and no waiting >w<
def provision_with(monkeypatch, fake):
    from types import SimpleNamespace
    from installer import appliance
    monkeypatch.setattr(appliance, "guest", fake)
    monkeypatch.setattr(appliance, "payload", lambda: b"payload")
    monkeypatch.setattr(appliance.time, "sleep", lambda seconds: None)
    appliance.provision(None, SimpleNamespace(node="pve-a"), 5999, "upgrade", {"config.toml": "x"})


# setup.sh keeps running while its apt step restarts the guest agent; every step line is shown once OwO
def test_provision_follows_setup_through_an_agent_restart(monkeypatch, capsys):
    first = "[1] VALOR 0.2 - upgrade\n[2] operating system packages\n"
    fake = FakeGuest(states=["lost", "running", None, None, "running", "0"],
                     logs=[first, None, None, first + "[3] services\n", first + "[3] services\n[4] done\n"],
                     launch_lost=True)
    provision_with(monkeypatch, fake)
    out = capsys.readouterr().out
    for line in ("[1] VALOR 0.2 - upgrade", "[2] operating system packages", "[3] services", "[4] done"):
        assert out.count(line) == 1, line
    assert out.count("guest agent is not answering") == 1 and "appliance setup finished" in out
    start = next(s for s in fake.scripts if "systemd-run" in s)
    assert "--unit=valor-setup" in start and "/run/valor-setup.sh upgrade" in start
    assert fake.scripts.index("rm -f /run/valor-setup.exit") < fake.scripts.index(start)
    runner = fake.files["/run/valor-setup.sh"]
    assert 'setup.sh "$1" > /var/log/valor-setup.log 2>&1' in runner and 'echo "$?" > /run/valor-setup.exit' in runner


# A failed setup and a setup that vanished without an exit code both stop the installer with the log's last lines ^w^
@pytest.mark.parametrize("state, why", [("1", "failed (exit 1)"), ("lost", "ended without an exit code")])
def test_provision_reports_a_failed_setup(monkeypatch, state, why):
    log = "[1] VALOR 0.2 - upgrade\nERROR: setup failed at line 40 (exit 1)\n"
    with pytest.raises(SystemExit) as e:
        provision_with(monkeypatch, FakeGuest(states=["lost", state], logs=[log]))
    assert why in str(e.value) and "ERROR: setup failed at line 40" in str(e.value)


# An earlier setup that is still running (its installer was stopped) is left alone: nothing is copied over its files >w<
def test_provision_waits_for_an_earlier_setup(monkeypatch):
    fake = FakeGuest(states=["running"], logs=[""])
    with pytest.raises(SystemExit) as e:
        provision_with(monkeypatch, fake)
    assert "still running" in str(e.value) and not fake.files and len(fake.scripts) == 1
