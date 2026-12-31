"""Run compact URI flows over the operations of the FixOS registry.

The file format is the compact form of ``tellmesh/uri2flow``: a ``flow`` header
and a ``do`` list of URI steps. A flow can name only operations that
``fixos.poa_registry`` describes and that have a handler here, so a flow file
never carries commands. Steps with a mutating operation run only when the
caller passes ``apply=True`` and confirms the result of the preceding steps.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import import_module, resources
from pathlib import Path
from typing import Any

import yaml

from fixos.poa_registry import (
    CANONICAL_OPERATIONS,
    OperationSpec,
    canonical_json_digest,
)

SCHEMA = "fixos.uri-flow-run/v1"
_SUFFIX = ".uri.flow.yaml"
_MAX_FLOW_BYTES = 64 * 1024
_STEP_ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
_CONDITION = re.compile(r"([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*)\s*(==|!=|>=|<=|>|<)\s*(\S+)")
_COMPARE = {
    "==": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
}

# Process URI -> "module:function". Every function takes the validated step
# parameters and the results of earlier steps, keyed by process URI.
HANDLERS: dict[str, str] = {
    "fixos://storage/observe": "fixos.diagnostics.storage_pressure:observe",
    "fixos://storage/consumers": "fixos.diagnostics.storage_pressure:consumers",
    "fixos://storage/classify": "fixos.diagnostics.storage_pressure:classify",
    "fixos://storage/plan": "fixos.diagnostics.storage_pressure:plan",
    "fixos://storage/apply": "fixos.diagnostics.storage_pressure:apply",
    "fixos://storage/verify": "fixos.diagnostics.storage_pressure:verify",
    "fixos://memory/observe": "fixos.diagnostics.memory_pressure:observe",
    "fixos://memory/consumers": "fixos.diagnostics.memory_pressure:consumers",
    "fixos://memory/advise": "fixos.diagnostics.memory_pressure:advise",
}


class FlowError(ValueError):
    """The flow file or its parameters are not valid."""


@dataclass(frozen=True)
class FlowStep:
    id: str
    operation: OperationSpec
    params: dict[str, Any] = field(default_factory=dict)
    after: tuple[str, ...] = ()
    condition: str = ""


@dataclass(frozen=True)
class Flow:
    id: str
    description: str
    steps: tuple[FlowStep, ...]

    @property
    def digest(self) -> str:
        return canonical_json_digest(
            {
                "id": self.id,
                "steps": [
                    [s.id, s.operation.process_uri, s.params, list(s.after), s.condition]
                    for s in self.steps
                ],
            }
        )


def _validate_params(spec: OperationSpec, params: Any) -> dict[str, Any]:
    from fixos.mcp_server import _validate_arguments

    try:
        _validate_arguments(spec.input_schema, params)
    except ValueError as error:
        raise FlowError(f"{spec.process_uri}: {error}") from error
    return dict(params)


def _parse_step(raw: Any, position: int, earlier: list[FlowStep]) -> FlowStep:
    if isinstance(raw, str):
        raw = {"uri": raw}
    elif isinstance(raw, dict) and "uri" not in raw and len(raw) == 1:
        uri, params = next(iter(raw.items()))
        raw = {"uri": uri, "with": params}
    if not isinstance(raw, dict) or "uri" not in raw:
        raise FlowError(f"Krok {position} nie ma adresu URI.")
    unknown = set(raw) - {"id", "uri", "operation", "kind", "with", "after", "if"}
    if unknown:
        raise FlowError(f"Krok {position} ma nieznane pola: {', '.join(sorted(map(str, unknown)))}.")

    spec = next((op for op in CANONICAL_OPERATIONS if op.process_uri == raw["uri"]), None)
    if spec is None or spec.process_uri not in HANDLERS:
        raise FlowError(f"Krok {position}: rejestr nie ma wykonawcy dla {raw['uri']}.")
    kind = "command" if spec.effect == "mutating" else "query"
    if raw.get("kind", kind) != kind or raw.get("operation", spec.operation_id) != spec.operation_id:
        raise FlowError(f"Krok {position}: „kind” lub „operation” nie zgadza się z rejestrem ({kind}).")
    known = [step.id for step in earlier]
    step_id = raw.get("id") or spec.operation_id
    if not isinstance(step_id, str) or not _STEP_ID.fullmatch(step_id) or step_id in known:
        raise FlowError(f"Krok {position} ma niepoprawny lub powtórzony identyfikator.")

    after = raw.get("after", known[-1:])
    after = [after] if isinstance(after, str) else after
    if not isinstance(after, list) or any(name not in known for name in after):
        raise FlowError(f"Krok {step_id} może czekać tylko na wcześniejsze kroki.")
    condition = raw.get("if") or ""
    match = _CONDITION.fullmatch(condition) if isinstance(condition, str) else None
    if condition and (match is None or match.group(1) not in known):
        raise FlowError(f"Krok {step_id} ma niepoprawny warunek.")
    params = raw.get("with")
    return FlowStep(
        step_id, spec, _validate_params(spec, {} if params is None else params), tuple(after), condition
    )


def parse_flow(data: Any) -> Flow:
    """Validate a flow document against the registry."""
    if not isinstance(data, dict) or not isinstance(data.get("flow"), dict):
        raise FlowError("Plik przepływu musi mieć sekcję „flow”.")
    raw_steps = data.get("do")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise FlowError("Przepływ musi mieć niepustą listę „do”.")
    steps: list[FlowStep] = []
    for position, raw in enumerate(raw_steps, 1):
        steps.append(_parse_step(raw, position, steps))
    header = data["flow"]
    return Flow(str(header.get("id") or "flow"), str(header.get("description") or ""), tuple(steps))


def _parse_text(text: str, name: str) -> Flow:
    if len(text.encode("utf-8")) > _MAX_FLOW_BYTES:
        raise FlowError(f"{name}: plik jest za duży.")
    try:
        return parse_flow(yaml.safe_load(text))
    except yaml.YAMLError as error:
        raise FlowError(f"{name}: niepoprawny YAML.") from error


def builtin_flows() -> dict[str, Flow]:
    folder = resources.files("fixos").joinpath("flows")
    flows = [
        _parse_text(item.read_text(encoding="utf-8"), item.name)
        for item in folder.iterdir()
        if item.name.endswith(_SUFFIX)
    ]
    return {flow.id: flow for flow in sorted(flows, key=lambda flow: flow.id)}


def load_flow(name: str) -> Flow:
    """Load a built-in flow by its name, or a flow file by its path."""
    flows = builtin_flows()
    if name in flows:
        return flows[name]
    path = Path(name)
    if not path.is_file():
        raise FlowError(f"Nie ma przepływu „{name}”. Dostępne: {', '.join(flows)}.")
    try:
        with path.open("rb") as handle:
            text = handle.read(_MAX_FLOW_BYTES + 1).decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise FlowError(f"{name}: nie można odczytać pliku.") from error
    return _parse_text(text, name)


def call_operation(
    uri: str, params: Mapping[str, Any], prior: Mapping[str, dict] | None = None
) -> dict[str, Any]:
    """Run the handler of one operation. The caller validates `params` and authority."""
    module, _, function = HANDLERS[uri].partition(":")
    return getattr(import_module(module), function)(dict(params), dict(prior or {}))


def _holds(condition: str, results: Mapping[str, dict]) -> bool:
    if not condition:
        return True
    step, name, sign, literal = _CONDITION.fullmatch(condition).groups()  # type: ignore[union-attr]
    value = results.get(step, {}).get(name)
    expected = yaml.safe_load(literal)
    if value is None:
        return False
    try:
        return bool(_COMPARE[sign](value, expected))
    except TypeError:
        return False


def _with_overrides(flow: Flow, overrides: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Give each override to every step whose operation declares that parameter."""
    params = {step.id: dict(step.params) for step in flow.steps}
    for name, value in overrides.items():
        targets = [s for s in flow.steps if name in s.operation.input_schema.get("properties", {})]
        if not targets:
            raise FlowError(f"Żaden krok nie przyjmuje parametru „{name}”.")
        for step in targets:
            params[step.id] = _validate_params(step.operation, {**params[step.id], name: value})
    return params


def run_flow(
    flow: Flow,
    *,
    apply: bool = False,
    confirm: Callable[[FlowStep, Mapping[str, dict]], bool] | None = None,
    overrides: Mapping[str, Any] | None = None,
    on_step: Callable[[dict], None] | None = None,
) -> dict[str, Any]:
    """Run the steps in order and return one record of the whole run."""
    params = _with_overrides(flow, overrides or {})
    records: list[dict[str, Any]] = []
    results: dict[str, dict] = {}
    by_uri: dict[str, dict] = {}
    for step in flow.steps:
        spec = step.operation
        record: dict[str, Any] = {
            "id": step.id,
            "uri": spec.process_uri,
            "resource_urn": spec.resource_urn,
            "effect": spec.effect,
            "status": "skipped",
        }
        if any(name not in results for name in step.after):
            record["reason"] = "dependency-not-completed"
        elif not _holds(step.condition, results):
            record["reason"] = "condition-false"
        elif spec.effect == "mutating" and not apply:
            record["reason"] = "apply-not-requested"
        elif spec.effect == "mutating" and not (confirm and confirm(step, results)):
            record["reason"] = "not-confirmed"
        else:
            try:
                result = call_operation(spec.process_uri, params[step.id], by_uri)
            except (OSError, ValueError, RuntimeError) as error:
                record.update(status="failed", error=f"{type(error).__name__}: {error}")
            else:
                results[step.id] = by_uri[spec.process_uri] = result
                record.update(status="completed", result=result)
        records.append(record)
        if on_step:
            on_step(record)
    return {
        "schema": SCHEMA,
        "flow": flow.id,
        "flow_digest": flow.digest,
        "status": "failed" if any(r["status"] == "failed" for r in records) else "completed",
        "applied": any(
            r["effect"] == "mutating" and r["status"] == "completed" for r in records
        ),
        "steps": records,
    }
