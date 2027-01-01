"""A session that ends early must not leave its alarm running."""

import pytest

from fixos.agent.autonomous_session import AutonomousSession
from fixos.agent.hitl_session import HITLSession
from fixos.config import FixOsConfig

SESSIONS = [
    pytest.param(HITLSession, "_initialize_messages", id="hitl"),
    pytest.param(AutonomousSession, "_confirm_start", id="autonomous"),
]


def _session(monkeypatch, session_class):
    """Return a session and the list that records each cancelled alarm."""
    cancelled = []
    cancel = session_class._clear_timeout

    def record(self):
        cancel(self)
        cancelled.append(self)

    monkeypatch.setattr(session_class, "_clear_timeout", record)
    config = FixOsConfig(provider="gemini", api_key="x" * 20, model="test", session_timeout=600)
    return session_class({}, config), cancelled


@pytest.mark.parametrize(("session_class", "first_step"), SESSIONS)
def test_refusing_to_start_cancels_the_alarm(monkeypatch, session_class, first_step):
    session, cancelled = _session(monkeypatch, session_class)
    monkeypatch.setattr(session_class, first_step, lambda self: False)

    session.run()

    assert cancelled == [session]


@pytest.mark.parametrize(("session_class", "first_step"), SESSIONS)
def test_failed_start_cancels_the_alarm(monkeypatch, session_class, first_step):
    session, cancelled = _session(monkeypatch, session_class)

    def broken(self):
        raise RuntimeError("no diagnostics")

    monkeypatch.setattr(session_class, first_step, broken)
    with pytest.raises(RuntimeError):
        session.run()

    assert cancelled == [session]
