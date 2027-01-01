"""Click routing tests. Never call a real repair, cleanup or LLM."""

import json
import sys
import unittest
from types import ModuleType
from unittest.mock import Mock, patch

import click
from click.testing import CliRunner

from fixos.cli.main import cli

BOOT = "fixos.diagnostics.boot_order.check_boot_order"
OK_BOOT = {"id": "boot", "path": "units", "status": "ok", "reason": "no_cycle"}


class TestFixAuto(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()
        self.api = ModuleType("fixaccess")
        self.api.IDS = ("x11", "ice")
        self.api.run = Mock(return_value={"results": [], "exit_code": 0})
        self.api_cli = ModuleType("fixaccess.cli")
        self.api_cli.render = Mock()
        modules = patch.dict(
            sys.modules, {"fixaccess": self.api, "fixaccess.cli": self.api_cli}
        )
        modules.start()
        self.addCleanup(modules.stop)
        boot = patch(BOOT, return_value=[OK_BOOT])
        self.boot = boot.start()
        self.addCleanup(boot.stop)

    def invoke(self, *args):
        return self.runner.invoke(cli, list(args), prog_name="fixos")

    def test_applies_both_rule_sets(self):
        result = self.invoke("fix", "auto")
        self.assertEqual(result.exit_code, 0, result.output)
        self.api.run.assert_called_once_with(apply=True, only=None)
        self.boot.assert_called_once_with(apply=True)

    def test_returns_the_most_serious_code(self):
        self.api.run.return_value = {"results": [], "exit_code": 1}
        self.boot.return_value = [{**OK_BOOT, "status": "needs_root"}]
        self.assertEqual(self.invoke("fix", "auto").exit_code, 3)
        self.api.run.return_value = {"results": [], "exit_code": 4}
        self.assertEqual(self.invoke("fix", "auto").exit_code, 4)

    def test_dry_run_is_binding_in_both_positions(self):
        for args in (("--dry-run", "fix", "auto"), ("fix", "auto", "--dry-run")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args).exit_code, 0)
                self.api.run.assert_called_with(apply=False, only=None)
                self.boot.assert_called_with(apply=False)

    def test_access_rules_alone_skip_the_boot_rule(self):
        result = self.invoke("fix", "auto", "--only", "x11", "--only", "ice")
        self.assertEqual(result.exit_code, 0, result.output)
        self.api.run.assert_called_once_with(apply=True, only=["x11", "ice"])
        self.boot.assert_not_called()

    def test_boot_rule_works_without_fixaccess(self):
        with patch.dict(sys.modules, {"fixaccess": None}):
            result = self.invoke("fix", "auto", "--only", "boot")
        self.assertEqual(result.exit_code, 0, result.output)
        self.boot.assert_called_once_with(apply=True)

    def test_json_is_one_document(self):
        result = self.invoke("fix", "auto", "--json", "--dry-run")
        report = json.loads(result.output)
        self.assertEqual(report["mode"], "dry-run")
        self.assertEqual(report["boot"], [OK_BOOT])
        self.assertEqual(report["access"]["exit_code"], 0)

    def test_skips_agent_and_cleanup_lazy_imports(self):
        with patch.object(cli, "get_command", side_effect=AssertionError):
            result = self.invoke("fix", "auto", "--dry-run")
        self.assertEqual(result.exit_code, 0, result.output)

    def test_invalid_args_change_nothing(self):
        for extra in (["--yes"], ["--only", "--dry-run"], ["extra"], ["--only"]):
            with self.subTest(extra=extra):
                self.assertEqual(self.invoke("fix", "auto", *extra).exit_code, 2)
        self.api.run.assert_not_called()
        self.boot.assert_not_called()

    def test_unknown_rule_stops_before_the_boot_rule(self):
        self.api.run.side_effect = ValueError("unknown")
        result = self.invoke("fix", "auto", "--only", "nope", "--only", "boot")
        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("boot, x11, ice", result.output)
        self.boot.assert_not_called()

    def test_missing_dependency_changes_nothing(self):
        with patch.dict(sys.modules, {"fixaccess": None}):
            result = self.invoke("fix", "auto")
        self.assertEqual(result.exit_code, 1, result.output)
        self.assertIn("semcod-fixaccess", result.output)
        self.boot.assert_not_called()

    def test_help_and_version_never_run_repairs(self):
        result = self.invoke("fix", "auto", "--help")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("--dry-run", result.output)
        self.assertEqual(self.invoke("--version", "fix", "auto").exit_code, 0)
        self.api.run.assert_not_called()
        self.boot.assert_not_called()

    def test_legacy_routes_are_unchanged(self):
        sentinels = {
            k: click.Command(k, callback=lambda name=k: click.echo(name))
            for k in ("fix", "auto")
        }
        with patch.object(cli, "commands", sentinels):
            for name in sentinels:
                result = self.invoke(name)
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(result.output.strip(), name)
        self.api.run.assert_not_called()
