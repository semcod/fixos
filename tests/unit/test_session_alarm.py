"""A session that ends early must not leave its alarm running."""

import signal

import pytest

from fixos.agent.autonomous_session import AutonomousSession
from fixos.agent.hitl_session import HITLSession
from fixos.config import FixOsConfig

pytestmark = pytest.mark.skipif(not hasattr(signal, "SIGALRM"), reason="POSIX alarm")


def _config():
    return FixOsConfig(provider="gemini", api_key="x" * 20, model="test", session_timeout=600)


def _pending_alarm() -> int:
    return signal.alarm(0)


@pytest.mark.parametrize(
    ("session_class", "first_question"),
    [(HITLSession, "_initialize_messages"), (AutonomousSession, "_confirm_start")],
)
def test_refusing_to_start_cancels_the_alarm(monkeypatch, session_class, first_question):
    session = session_class({}, _config())
    seen = []

    def refuse(self):
        seen.append(signal.getitimer(signal.ITIMER_REAL)[0])
        return False

    monkeypatch.setattr(session_class, first_question, refuse)
    session.run()

    assert seen[0] > 0
    assert _pending_alarm() == 0


@pytest.mark.parametrize("session_class", [HITLSession, AutonomousSession])
def test_failed_start_cancels_the_alarm(monkeypatch, session_class):
    session = session_class({}, _config())

    def broken(self):
        raise RuntimeError("no diagnostics")

    monkeypatch.setattr(session_class, "_initialize_messages", broken)
    monkeypatch.setattr(session_class, "_confirm_start", lambda self: True, raising=False)
    with pytest.raises(RuntimeError):
        session.run()

    assert _pending_alarm() == 0
