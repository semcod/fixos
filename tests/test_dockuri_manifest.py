from __future__ import annotations

import importlib
import json
import sys
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "fixos"
MANIFEST_PATH = PKG_DIR / "dockuri.json"

EXPECTED_OPERATION_IDS = {
    "parse_fixos_retention_days",
    "check_fixos_ephemeral_docker_tag",
    "strip_fixos_remediation_plan",
    "format_fixos_duration",
    "extract_fixos_search_topic",
    "extract_fixos_remediation_fixes",
}
ALLOWED_EFFECTS = {"pure", "read"}


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            msg = f"Duplicate JSON key: {key}"
            raise ValueError(msg)
        result[key] = value
    return result


def _load_manifest() -> dict[str, Any]:
    raw = MANIFEST_PATH.read_text(encoding="utf-8")
    data = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(data, dict):
        msg = "Manifest root must be a JSON object"
        raise TypeError(msg)
    return data


def _resolve_runtime_ref(runtime_ref: str) -> Callable[..., Any]:
    rel_path, attr_name = runtime_ref.split(":", 1)
    target = (ROOT / rel_path).resolve()
    pkg_root = PKG_DIR.resolve()
    root_resolved = ROOT.resolve()
    if not target.is_relative_to(pkg_root) or not target.is_file():
        msg = f"runtimeRef outside fixos/ or missing: {runtime_ref}"
        raise AssertionError(msg)
    module_name = ".".join(target.relative_to(root_resolved).with_suffix("").parts)
    module = importlib.import_module(module_name)
    fn = getattr(module, attr_name)
    if not callable(fn):
        msg = f"runtimeRef target is not callable: {runtime_ref}"
        raise TypeError(msg)
    return cast(Callable[..., Any], fn)


class TestDockuriManifest(unittest.TestCase):
    def _assert_closed_output_schema(self, schema: Any, label: str) -> None:
        self.assertIsInstance(schema, dict, label)
        assert isinstance(schema, dict)
        self.assertTrue(schema, label)
        for kw in ("anyOf", "oneOf"):
            branches = schema.get(kw)
            if isinstance(branches, list) and branches:
                for idx, branch in enumerate(branches):
                    self._assert_closed_output_schema(branch, f"{label}.{kw}[{idx}]")
                return
        schema_type = schema.get("type")
        if isinstance(schema_type, list):
            type_list = schema_type
        else:
            type_list = [schema_type] if schema_type is not None else []
        if "object" in type_list:
            shape_keys = ("properties", "required", "additionalProperties")
            self.assertTrue(any(k in schema for k in shape_keys), f"{label} bare object")
            additional = schema.get("additionalProperties")
            is_closed = additional is False or (isinstance(additional, dict) and bool(additional))
            self.assertTrue(is_closed, f"{label} open object")
            for prop_name, prop_schema in schema.get("properties", {}).items():
                self._assert_closed_output_schema(prop_schema, f"{label}.{prop_name}")
        if "array" in type_list:
            self.assertIsInstance(schema.get("items"), dict, f"{label} open array")
            self._assert_closed_output_schema(schema["items"], f"{label}.items")
        self.assertTrue(
            type_list or "const" in schema or "enum" in schema,
            f"{label} unconstrained",
        )

    def test_manifest_is_closed_pure_and_non_authoritative(self) -> None:
        manifest = _load_manifest()
        self.assertEqual(manifest.get("schema"), "wellmanifest.dockuri/manifest/v1")
        self.assertEqual(manifest.get("app"), "semcod-fixos")
        self.assertEqual(manifest.get("repository"), "https://github.com/semcod/fixos")
        self.assertEqual(manifest.get("authority"), "catalog_only_no_execution_grant")
        self.assertIs(manifest.get("grants_execution_authority"), False)

        operations = manifest.get("operations")
        self.assertIsInstance(operations, list)
        assert isinstance(operations, list)
        self.assertEqual(len(operations), 6)

        seen_ids: set[str] = set()
        seen_uris: set[str] = set()
        for op in operations:
            self.assertIsInstance(op, dict)
            assert isinstance(op, dict)
            op_id = op.get("id")
            uri = op.get("uri")
            effects = op.get("effects")
            schema = op.get("inputSchema")

            self.assertIsInstance(op_id, str)
            assert isinstance(op_id, str)
            self.assertNotIn(op_id, seen_ids)
            seen_ids.add(op_id)

            self.assertIsInstance(uri, str)
            assert isinstance(uri, str)
            self.assertTrue(uri.startswith("proc://semcod-fixos/"))
            self.assertTrue(uri.endswith("/v1"))
            self.assertNotIn(uri, seen_uris)
            seen_uris.add(uri)

            self.assertIsInstance(effects, list)
            assert isinstance(effects, list)
            self.assertTrue(effects)
            self.assertTrue(set(effects).issubset(ALLOWED_EFFECTS))

            self.assertIsInstance(schema, dict)
            assert isinstance(schema, dict)
            self.assertEqual(schema.get("type"), "object")
            self.assertIs(schema.get("additionalProperties"), False)
            self._assert_closed_output_schema(op.get("outputSchema"), f"{op_id}.outputSchema")

        self.assertEqual(seen_ids, EXPECTED_OPERATION_IDS)

    def test_runtime_refs_resolve_and_invoke_all_six_operations(self) -> None:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))

        manifest = _load_manifest()
        operations = manifest["operations"]
        callables: dict[str, Callable[..., Any]] = {
            str(op["id"]): _resolve_runtime_ref(str(op["runtimeRef"]))
            for op in operations
        }
        self.assertEqual(set(callables.keys()), EXPECTED_OPERATION_IDS)

        parse_retention = callables["parse_fixos_retention_days"]
        self.assertEqual(parse_retention("24h"), 1.0)
        self.assertEqual(parse_retention("7d"), 7.0)
        self.assertEqual(parse_retention(None, 3.0), 3.0)

        check_tag = callables["check_fixos_ephemeral_docker_tag"]
        self.assertTrue(check_tag("demo-qualification:qualify-1"))
        self.assertFalse(check_tag("demo-qualification:latest"))
        self.assertFalse(check_tag("invalid-no-tag"))

        strip_plan = callables["strip_fixos_remediation_plan"]
        self.assertEqual(strip_plan("Diagnosis summary\n"), "Diagnosis summary")

        fmt_time = callables["format_fixos_duration"]
        self.assertEqual(fmt_time(3661), "01:01:01")
        self.assertEqual(fmt_time(0), "00:00:00")

        extract_topic = callables["extract_fixos_search_topic"]
        topic = extract_topic("PipeWire and ALSA audio dropout")
        self.assertIn("PipeWire", topic)
        self.assertIn("ALSA", topic)

        extract_fixes = callables["extract_fixos_remediation_fixes"]
        fixes = extract_fixes("Run `systemctl status pipewire` to inspect.")
        self.assertIsInstance(fixes, list)
