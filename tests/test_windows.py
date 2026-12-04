# *tests the Windows bits* OwO tests/test_windows.py: tests for WINDOWS hosts (summary in the docstring)! ^w^
"""Windows hosts: planning, dependency order, scripts (no cluster needed)."""

# pytest and the modules under test UwU
import pytest

from valor import windows
from valor.apply import converge_waves
from valor.errors import ValorError
from valor.plan import desired_state
from valor.roles import load_role
from valor.spec import normalize, parse_spec

# SPEC: a small Active Directory lab: two domain controllers, a Windows 11 member, and a Linux web server (YAML) >w<
SPEC = """
apiVersion: valor/v1
name: corp
segments:
  - {name: srv, vlan: 610, cidr: 10.61.0.0/24, internet: true}
  - {name: users, vlan: 620, cidr: 10.62.0.0/24}
hosts:
  - name: dc1
    segment: srv
    address: 10.61.0.10
    os: windows-server-2022-core
    roles: [{name: ad-dc, params: {domain: corp.lab}}]
  - name: dc2
    segment: srv
    address: 10.61.0.11
    os: windows-server-2022-core
    roles: [{name: ad-dc-replica, params: {domain: corp.lab, dc: dc1}}]
  - name: pc1
    segment: users
    address: 10.62.0.10
    os: windows-11
    roles: [{name: ad-member, params: {domain: corp.lab, dc: dc1, dc2: dc2}}]
  - name: web
    segment: srv
    address: 10.61.0.20
policy:
  - {from: users, to: srv, proto: any}
"""


# corp: that spec, parsed and normalized OwO
@pytest.fixture
def corp():
    return normalize(parse_spec(SPEC), "ubuntu-24.04")


# Windows desired state: e1000e NIC, Windows family in the hardware, the catalog's minimum sizes, two cores for
# Windows 11; Linux hosts' hardware stays as before (so their hashes don't change) ^w^
def test_windows_desired_state(cfg, corp):
    ds = {d.host: d for d in desired_state(cfg, corp)}
    dc1, pc1, web = ds["dc1"], ds["pc1"], ds["web"]
    assert dc1.family == "windows" and dc1.nics[0]["model"] == "e1000e" and dc1.hw["family"] == "windows"
    assert dc1.disk == 64 and dc1.memory == 2048 and pc1.memory == 4096          # catalog floors
    assert pc1.cores == 2 and pc1.hw["cores"] == 2 and dc1.cores == 1            # Windows 11 needs two cores
    assert web.family == "debian" and "model" not in web.nics[0] and "family" not in web.hw   # Linux hashes unchanged
    assert ds["rtr"].family == "debian"


# Dependency waves: DC first (with the Linux host), then the replica, then the member; an already-converged DC isn't
# waited for UwU
def test_dependency_waves(cfg, corp):
    ds = desired_state(cfg, corp)
    waves = [[d.host for d in w] for w in converge_waves(corp, ds[1:], cfg)]
    assert waves[0] == ["dc1", "web"] and waves[1] == ["dc2"] and waves[2] == ["pc1"]
    # a host that is already converged is not waited for
    assert [[d.host for d in w] for w in converge_waves(corp, [x for x in ds[1:] if x.host != "dc1"], cfg)][0] == ["dc2", "web"]


# A host waiting on itself through a chain is a dependency cycle >w<
def test_dependency_cycle(cfg):
    spec = normalize(parse_spec(SPEC.replace("ad-dc, params: {domain: corp.lab}",
                                             "ad-member, params: {domain: corp.lab, dc: pc1}")), "ubuntu-24.04")
    ds = desired_state(cfg, spec)
    with pytest.raises(ValorError) as e:
        converge_waves(spec, ds[1:], cfg)
    assert e.value.code == "dependency_cycle"


# login_script sets the Administrator password with exactly the lines prep_script uses (domain Administrator on a
# DC, local one elsewhere), quoted safely, and prints LOGIN_OK at the end ^w^
def test_login_script_sets_the_password_like_prep():
    login = windows.login_script("it's-a-p4ss")
    prep = windows.prep_script("dc1", "10.61.0.10", 24, "10.61.0.1", ["1.1.1.1"], "it's-a-p4ss")
    first, rest = login.split("\n", 1)
    password_lines = rest.rsplit(f"'{windows.LOGIN_OK}'", 1)[0]
    assert first == "$cs = Get-CimInstance Win32_ComputerSystem" and login.rstrip().endswith(f"'{windows.LOGIN_OK}'")
    assert password_lines in prep and "'it''s-a-p4ss'" in password_lines
    assert "Set-ADAccountPassword" in password_lines and "Set-LocalUser" in password_lines


# Scripts quote safely (a password with ' inside), include licensing and the evaluation renewal, wrap roles with
# their variables, and probe with TcpClient OwO
def test_scripts_quote_and_wrap():
    s = windows.prep_script("dc1", "10.61.0.10", 24, "10.61.0.1", ["1.1.1.1"], "it's-a-p4ss")
    assert "'it''s-a-p4ss'" in s and "Rename-Computer" in s and windows.PREP_OK in s
    # licensing: no license checks, and the evaluation renewed now and by a daily task (the script quoted intact)
    assert "-Name NoGenTicket -Value 1" in s and "-Name NotificationDisabled -Value 1" in s
    assert windows.q(windows.RENEW_PS1) in s and f"-TaskName {windows.q(windows.RENEW_TASK)}" in s
    assert "ReArmWindows" in windows.RENEW_PS1 and str(windows.RENEW_DAYS * 1440) in windows.RENEW_PS1
    r = windows.role_script("x", "Changed", {"VALOR_PARAM_DOMAIN": "corp.lab", "VALOR_HOST": "o'neil"})
    assert "$VALOR_PARAM_DOMAIN = 'corp.lab'" in r and "$VALOR_HOST = 'o''neil'" in r and "VALOR-ROLE-CHANGED" in r
    assert "TcpClient" in windows.probe_script("tcp", "10.0.0.1", 389)


# Windows roles are Windows-only; baselines pick the Windows twin; the Windows baseline bundle reports every control ^w^
def test_windows_roles_and_baseline(cfg):
    from valor.baseline import baseline_for
    role = load_role(cfg.roles_dir, "ad-dc")
    assert role.families == ["windows"] and role.ps_script and not role.script
    assert load_role(cfg.roles_dir, "nginx").families == ["debian", "rhel"]
    assert baseline_for(cfg.baselines_dir, "ubuntu-l1", "windows").id == "windows-l1"
    assert baseline_for(cfg.baselines_dir, "ubuntu-l1", "rhel").id == "ubuntu-l1"
    assert baseline_for(cfg.baselines_dir, "none", "windows") is None
    b = baseline_for(cfg.baselines_dir, "ubuntu-l1", "windows")
    assert windows.baseline_bundle(b, False, fix=True).count("VALOR-CONTROL") == len(b.controls)


# Generated passwords always meet Windows' complexity rule (200 tries) UwU
def test_generated_passwords_meet_windows_complexity():
    from valor.credentials import generate
    for _ in range(200):
        pw = generate()
        assert any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw) and "-" in pw and len(pw) >= 14


# Login accounts per OS: Linux hosts use the guest user, members the local Administrator, and the domain admin covers
# DCs and members >w<
def test_login_accounts_per_os(cfg, corp):
    from valor.cluster import load_catalog
    from valor.credentials import accounts
    a = {x["username"]: x for x in accounts(corp, load_catalog(cfg), "valor")}
    assert a["valor"]["hosts"] == ["rtr", "web"]
    assert a["Administrator"]["hosts"] == ["pc1"]                       # DCs have no local accounts
    assert a["CORP\\Administrator"]["hosts"] == ["dc1", "dc2", "pc1"] and a["CORP\\Administrator"]["domain"] == "corp.lab"


# Console usernames per host: domain first; on a member the local admin is ".\Administrator" OwO
def test_console_usernames_per_host(cfg, corp):
    from valor.cluster import load_catalog
    from valor.credentials import accounts, host_usernames
    account_list = accounts(corp, load_catalog(cfg), "valor")
    names = {host: [u["username"] for u in host_usernames(account_list, host)] for host in ("rtr", "web", "dc1", "pc1")}
    assert names["rtr"] == ["valor"] and names["web"] == ["valor"]
    assert names["dc1"] == ["CORP\\Administrator"]
    assert names["pc1"] == ["CORP\\Administrator", ".\\Administrator"]     # a bare name signs in to the domain
    assert host_usernames(account_list, "gone") == []


# The console offers usernames only once a login exists and the spec is there ^w^
def test_console_offers_the_vms_usernames(cfg, tmp_path):
    from valor import credentials
    from valor.config import Config
    from valor.crypto import Box
    from valor.web.consoles import _usernames
    key = tmp_path / "secret.key"
    Box.create_key_file(key)
    kcfg = Config(**{**cfg.__dict__, "secret_key_file": str(key), "data_dir": str(tmp_path / "data")})
    kcfg.ranges_dir.mkdir(parents=True)
    (kcfg.ranges_dir / "corp.yaml").write_text(SPEC)
    assert _usernames(kcfg, "corp", "web") == []                                  # no login before the first build
    credentials.ensure(kcfg, "corp")
    assert _usernames(kcfg, "corp", "web") == [{"username": "valor", "kind": "linux"}]
    assert [u["username"] for u in _usernames(kcfg, "corp", "pc1")] == ["CORP\\Administrator", ".\\Administrator"]
    (kcfg.ranges_dir / "corp.yaml").unlink()
    assert _usernames(kcfg, "corp", "web") == []                                  # no spec: offer nothing


# The catalog lists Windows roles with their families and params UwU
def test_catalog_lists_windows_roles(cfg):
    from valor.web.ranges import role_list
    roles = {r["name"]: r for r in role_list(cfg)}
    assert roles["ad-dc"]["families"] == ["windows"] and roles["iis"]["families"] == ["windows"]
    assert roles["nginx"]["families"] == ["debian", "rhel"] and "domain" in roles["ad-member"]["params"]


# ValidatePVE: just enough cluster for validate_cluster (also used by test_compliance.py) >w<
class ValidatePVE:
    """Just enough cluster for validate_cluster: a VLAN-aware bridge, memory and storage."""

    def __init__(self, cfg):
        self.cfg = cfg

    def network(self):
        return [{"iface": b, "type": "bridge", "bridge_vlan_aware": 1}
                for b in (self.cfg.segment_bridge, self.cfg.uplink_bridge)]

    def node_status(self):
        return {"memory": {"total": 128 * 2**30, "free": 64 * 2**30, "available": 64 * 2**30},
                "cpuinfo": {"flags": "vmx"}}

    def resources(self):
        return []

    def storage_status(self):
        return {"avail": 100 * 2**30}


# The range baseline must be a LINUX profile: a Windows one is a single clear error; "none" only warns OwO
@pytest.mark.parametrize("baseline, error, warning", [
    ("ubuntu-l1", None, None),
    ("windows-l1", "is the Windows baseline", None),       # a model once "fixed" a spec by turning hardening off
    ("none", None, "no hardening"),
])
def test_range_baseline_names_the_linux_baseline(cfg, monkeypatch, baseline, error, warning):
    from valor import validate as V
    from valor.spec import normalize, parse_spec
    monkeypatch.setattr(V, "templates", lambda pve, catalog: {k: {"present": True, "vmid": 9000} for k in catalog})
    monkeypatch.setattr(V, "vlans_in_use", lambda pve: {})
    monkeypatch.setattr(V, "range_vms", lambda pve, with_config=True: [])
    spec = normalize(parse_spec(f"""
name: adlab
baseline: {baseline}
segments:
  - {{name: lan, vlan: 700, cidr: 10.70.0.0/24}}
hosts:
  - {{name: dc, segment: lan, address: 10.70.0.10, os: windows-server-2022}}
  - {{name: web, segment: lan, address: 10.70.0.20}}
"""), "ubuntu-24.04")
    v = V.validate_cluster(ValidatePVE(cfg), spec)
    errors = [e for e in v["errors"] if e["location"] == "baseline"]
    if error:
        assert len(errors) == 1 and error in errors[0]["message"]                       # no follow-on errors
        assert "windows-l1 automatically" in errors[0]["hint"]
    else:
        assert not errors
    warned = [w["message"] for w in v["warnings"] if w["location"] == "baseline"]
    assert (warning in warned[0]) if warning else not warned
    assert v["ok"] is (error is None), v["errors"]


# A domain member must be able to reach its DCs under the policy, or validation names the missing rule (a real bug
# from 2026-10-25); host-to-host rules work too ^w^
def test_a_domain_member_must_reach_its_domain_controllers(cfg, monkeypatch):
    """hr-nist171 (2026-10-25): the file server's segment had no rule to the DCs' segment, so ad-member waited for
    DNS until it timed out. Validation names the missing rule before anything is built."""
    from valor import validate as V
    monkeypatch.setattr(V, "templates", lambda pve, catalog: {k: {"present": True, "vmid": 9000} for k in catalog})
    monkeypatch.setattr(V, "vlans_in_use", lambda pve: {})
    monkeypatch.setattr(V, "range_vms", lambda pve, with_config=True: [])
    ok = normalize(parse_spec(SPEC), "ubuntu-24.04")
    assert V.validate_cluster(ValidatePVE(cfg), ok)["ok"]                    # dc2 shares dc1's segment: no rule needed
    for policy in ("policy: []", "policy:\n  - {from: users, to: web, proto: tcp, ports: [80]}"):
        spec = normalize(parse_spec(SPEC.replace("policy:\n  - {from: users, to: srv, proto: any}", policy)), "ubuntu-24.04")
        errors = V.validate_cluster(ValidatePVE(cfg), spec)["errors"]
        assert [e["location"] for e in errors] == ["hosts.2.roles.0.params.dc", "hosts.2.roles.0.params.dc2"]
        assert "role ad-member on pc1 needs dc1, but no policy rule lets users reach srv" in errors[0]["message"]
        assert "from users to srv" in errors[0]["hint"] and "proto: any" in errors[0]["hint"]
    host_rule = SPEC.replace("{from: users, to: srv, proto: any}", "{from: pc1, to: dc1, proto: any}\n  - {from: pc1, to: dc2, proto: any}")
    assert V.validate_cluster(ValidatePVE(cfg), normalize(parse_spec(host_rule), "ubuntu-24.04"))["ok"]
