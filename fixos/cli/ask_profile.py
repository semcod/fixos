"""Optional local ApiFit matching for the closed FixOS diagnostics palette."""

from functools import lru_cache

from fixos.poa_registry import CANONICAL_OPERATIONS

_PHRASES = {
    "diagnostics_quick": ("szybka diagnostyka", "quick snapshot"),
    "diagnostics_disk": ("pokaż miejsce na dysku", "show disk usage"),
    "diagnostics_projects": ("pokaż projekty", "list projects"),
    "diagnostics_printers": ("sprawdź drukarki", "check printers"),
    "diagnostics_mesh": ("sprawdź mesh", "check mesh"),
    "diagnostics_anomalies": ("pokaż anomalie", "show anomalies"),
    "diagnostics_storage": ("pokaż duże pliki", "show large files"),
    "jetbrains_doctor": ("sprawdź JetBrains", "check JetBrains"),
}


class ProfileConflict(ValueError):
    """A rejected or contradictory preview must not fall through to execution."""


@lru_cache(maxsize=1)
def _library():
    try:
        from apifit import Incompatible, ask
    except ModuleNotFoundError as exc:
        if exc.name != "apifit":
            raise
        return None
    return ask, Incompatible


def profile(projection):
    """Use only the intersection of canonical reads and fixed host commands."""
    endpoints = []
    for op in CANONICAL_OPERATIONS:
        phrases = _PHRASES.get(op.operation_id)
        if (
            not phrases
            or op.effect != "read"
            or op.destructive_hint
            or op.input_schema.get("required")
            or op.process_uri not in projection
        ):
            continue
        binary, args = projection[op.process_uri]
        endpoints.append(
            {
                "id": "fixos." + op.operation_id,
                "service": "fixos",
                "title": op.operation_id,
                "protocol": "cli",
                "readOnly": True,
                "effects": ["read"],
                "cli": {"binary": binary, "commandTemplate": " ".join([binary, *args])},
                "nlIntents": [
                    {"lang": "pl", "phrases": [phrases[0]]},
                    {"lang": "en", "phrases": [phrases[1]]},
                ],
            }
        )
    return {
        "schema": "wellmanifest.api-registry/v1",
        "version": "1.0.0",
        "services": [{"id": "fixos", "name": "FixOS", "protocol": "cli"}],
        "endpoints": endpoints,
    }


def resolve(prompt, plan, projection):
    """Return local argv only on agreement. No match leaves native routing intact."""
    uri = plan.get("operation_id")
    if (
        plan.get("status") != "ok"
        or plan.get("effect") != "read"
        or plan.get("negation_detected")
        or uri not in projection
    ):
        return None
    library = _library()
    if library is None:
        return None
    ask, incompatible = library
    try:
        preview = ask(prompt, profile(projection))
    except incompatible as exc:
        if exc.code == "unknown_intent":
            return None
        raise ProfileConflict from exc

    binary, args = projection[uri]
    expected = [binary, *args]
    if (
        not isinstance(preview, dict)
        or preview.get("schema") != "apifit/ask/v1"
        or preview.get("executed") is not False
        or preview.get("operation") != "fixos." + plan["stable_operation_id"]
        or binary != "fixos"
        or preview.get("argv") != expected
    ):
        raise ProfileConflict
    return expected
