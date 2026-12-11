"""Diagnostics: systemd credential mounts are not read-only faults; each exposed port counts once."""

from __future__ import annotations

from fixos.plugins.builtin import disk, security

MOUNT_OUTPUT = (
    "tmpfs on /run/credentials/systemd-journald.service type tmpfs (ro,nosuid,nodev,noexec)\n"
    "tmpfs on /run/credentials/systemd-resolved.service type tmpfs (ro,nosuid,nodev,noexec)\n"
    "/dev/sdb1 on /mnt/backup type ext4 (ro,relatime)\n"
)

SS_OUTPUT = (
    "LISTEN 0 244 0.0.0.0:5432 0.0.0.0:*\n"
    "LISTEN 0 244 [::]:5432 [::]:*\n"
    "LISTEN 0 511 127.0.0.1:6379 0.0.0.0:*\n"
    "LISTEN 0 511 [::1]:6379 [::]:*\n"
    "LISTEN 0 128 0.0.0.0:22 0.0.0.0:*\n"
)


def test_credential_mounts_are_ignored_but_real_ro_mount_is_reported(monkeypatch):
    monkeypatch.setattr(disk, "run_command", lambda *a, **k: (True, MOUNT_OUTPUT, "", 0))
    assert disk.Plugin()._check_readonly() == {"readonly_mounts": ["/mnt/backup"]}


def test_readonly_by_design():
    assert disk._readonly_by_design("/run/credentials/systemd-journald.service")
    assert not disk._readonly_by_design("/run/user/1000")


def test_loopback_detection():
    assert security._is_loopback("127.0.0.1:6379")
    assert security._is_loopback("[::1]:6379")
    assert security._is_loopback("[::1%lo]:6379")
    assert not security._is_loopback("0.0.0.0:5432")
    assert not security._is_loopback("[::]:5432")
    assert not security._is_loopback("192.168.1.2:5432")


def test_open_ports_marks_loopback_listeners_safe(monkeypatch):
    monkeypatch.setattr(security, "run_command", lambda *a, **k: (True, SS_OUTPUT, "", 0))
    risky = [p for p in security.Plugin()._check_open_ports()["ports"] if p["risky"]]
    assert [p["address"] for p in risky] == ["0.0.0.0:5432", "[::]:5432"]


def test_dual_stack_listener_is_one_risky_port(monkeypatch):
    plugin = security.Plugin()
    monkeypatch.setattr(security, "run_command", lambda *a, **k: (True, SS_OUTPUT, "", 0))
    for name in dir(plugin):
        if name.startswith("_check_") and name != "_check_open_ports":
            monkeypatch.setattr(plugin, name, lambda *a, **k: {"active": True})
    monkeypatch.setattr(plugin, "_selinux_findings", lambda *a, **k: [], raising=False)
    findings = plugin.diagnose().findings
    ports = [f for f in findings if "otwartych portów" in f.title]
    assert len(ports) == 1
    assert ports[0].title == "1 ryzykownych otwartych portów"
    assert ports[0].description == "Otwarte porty: 5432"
