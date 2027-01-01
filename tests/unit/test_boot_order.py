"""The boot rule works on temporary unit files and a fake systemd."""

import os
import subprocess
from pathlib import Path

import pytest

from fixos.diagnostics.boot_order import (
    check_boot_order,
    creates_cycle,
    repaired_text,
)

NAME = "fixswap-zram.service"
BROKEN = """[Unit]
Description=zRAM swap
After=local-fs.target
Before=swap.target

[Service]
Type=oneshot
ExecStart=/bin/true

[Install]
WantedBy=swap.target
"""


class FakeSystemd:
    """Report a cycle for every unit that the rule itself considers broken."""

    def __init__(self, always_cycles=False, reload_code=0):
        self.always_cycles = always_cycles
        self.reload_code = reload_code
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append(args[0])
        if args[0] == "systemctl":
            return subprocess.CompletedProcess(args, self.reload_code, "", "")
        staging = Path(kwargs["env"]["SYSTEMD_UNIT_PATH"][:-1])
        text = (staging / NAME).read_text(encoding="utf-8")
        cycle = self.always_cycles or creates_cycle(text)
        line = f"basic.target: Found dependency on {NAME}/start\n" if cycle else ""
        return subprocess.CompletedProcess(args, 0, "", line)


@pytest.fixture
def host(tmp_path):
    units = tmp_path / "units"
    (units / "swap.target.wants").mkdir(parents=True)
    (units / "swap.target.wants" / NAME).write_bytes(b"")
    unit = units / NAME
    unit.write_bytes(BROKEN.encode())
    unit.chmod(0o644)

    def check(run=None, **options):
        options.setdefault("is_root", True)
        rows = check_boot_order(
            unit_dir=units, backup_dir=tmp_path / "backup",
            owner=unit.stat().st_uid, run=run or FakeSystemd(), **options,
        )
        assert len(rows) == 1
        return rows[0]

    check.unit = unit
    return check


@pytest.mark.parametrize(
    ("unit", "expected"),
    [
        (BROKEN, True),
        (BROKEN.replace("After=local-fs.target\n", ""), True),
        (BROKEN.replace("After=", "DefaultDependencies=no\nAfter="), True),
        (BROKEN.replace("After=local-fs.target", "DefaultDependencies=no"), False),
        (BROKEN.replace("Before=swap.target\n", ""), False),
        (BROKEN.replace("Before=", "# Before="), False),
    ],
)
def test_recognizes_the_cycle(unit, expected):
    assert creates_cycle(unit) is expected


def test_repair_keeps_everything_outside_the_ordering():
    fixed = repaired_text(BROKEN.replace("After=", "After=dev-zram0.device "))
    assert not creates_cycle(fixed)
    assert "After=dev-zram0.device\n" in fixed
    assert fixed.partition("[Service]")[2] == BROKEN.partition("[Service]")[2]


def test_dry_run_plans_without_writing(host):
    systemd = FakeSystemd()
    row = host(systemd)
    assert (row["status"], row["cycles_before"], row["cycles_after"]) == ("planned", 1, 0)
    assert host.unit.read_bytes() == BROKEN.encode()
    assert "systemctl" not in systemd.calls


def test_apply_repairs_once_and_keeps_a_copy(host):
    row = host(apply=True)
    assert row["status"] == "repaired"
    assert row["completed"] == ["rewrite", "daemon-reload"]
    assert Path(row["backup"]).read_bytes() == BROKEN.encode()
    assert not creates_cycle(host.unit.read_text(encoding="utf-8"))
    again = FakeSystemd()
    assert host(again, apply=True)["status"] == "ok"
    assert again.calls == []


def test_without_root_nothing_is_written(host):
    assert host(apply=True, is_root=False)["status"] == "needs_root"
    assert host.unit.read_bytes() == BROKEN.encode()


def test_refuses_when_the_simulation_still_shows_a_cycle(host):
    row = host(FakeSystemd(always_cycles=True), apply=True)
    assert (row["status"], row["reason"]) == ("blocked", "simulation_failed")
    assert host.unit.read_bytes() == BROKEN.encode()


def test_refuses_without_systemd_analyze(host):
    def missing(*_args, **_kwargs):
        raise FileNotFoundError

    assert host(missing, apply=True)["reason"] == "simulation_unavailable"


def test_refuses_drop_ins_and_continued_lines(host):
    host.unit.write_bytes(BROKEN.replace("After=", "After=a.service \\\n ").encode())
    assert host(apply=True)["reason"] == "line_continuation"
    host.unit.write_bytes(BROKEN.encode())
    os.mkdir(f"{host.unit}.d")
    assert host(apply=True)["reason"] == "drop_in"


def test_reports_a_failed_reload_as_partial(host):
    row = host(FakeSystemd(reload_code=1), apply=True)
    assert (row["status"], row["reason"]) == ("partial", "reload_failed")
    assert row["backup"]


def test_ignores_disabled_services(host):
    (host.unit.parent / "swap.target.wants" / NAME).unlink()
    assert host(apply=True)["status"] == "ok"


def test_host_without_systemd_is_skipped(tmp_path):
    rows = check_boot_order(unit_dir=tmp_path / "missing")
    assert rows[0]["reason"] == "no_systemd"
