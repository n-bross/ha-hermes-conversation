import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from bridge.config import BridgeConfig
from bridge.hermes_runner import HermesExecutionError
from bridge.models import ConversationRequest, ConversationResponse
from bridge.router import Router
from bridge.session_store import SessionStore


class FakeResult:
    def __init__(self, stdout: str, session_id: str = "s1", usage: dict | None = None):
        self.stdout = stdout
        self.session_id = session_id
        self.usage = usage or {}


@pytest.mark.asyncio
async def test_router_falls_back_on_resume_error(tmp_path):
    cfg = BridgeConfig(
        profile="default",
        hermes_bin="hermes",
        hermes_provider=None,
        hermes_model=None,
        hermes_toolsets=None,
        ha_url=None,
        ha_token=None,
        ha_ai_provider=None,
        ha_ai_timeout=12,
        timeout=5,
        routing_mode="hermes_only",
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
    )
    store = SessionStore(tmp_path / "db.sqlite3")
    router = Router(cfg, store)
    req = ConversationRequest(text="hi", conversation_id="c1")

    prompt = router._build_prompt(req)
    assert "User request" in prompt


@pytest.mark.asyncio
async def test_cascade_uses_ha_ai_after_local_miss(tmp_path):
    cfg = BridgeConfig(
        profile="default",
        hermes_bin="hermes",
        hermes_provider=None,
        hermes_model=None,
        hermes_toolsets=None,
        ha_url="http://ha.local",
        ha_token="token",
        ha_ai_provider="openrouter",
        ha_ai_timeout=12,
        timeout=5,
        routing_mode="cascade",
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
    )
    store = SessionStore(tmp_path / "db.sqlite3")
    router = Router(cfg, store)
    req = ConversationRequest(text="Warum ist der Himmel blau?", conversation_id="c1", language="de")

    ai_response = ConversationResponse(
        response="Kurze Antwort",
        conversation_id="c1",
        handled_by="ha_ai_openrouter",
        session_id=None,
    )

    with patch.object(router, "_try_home_assistant_local", AsyncMock(return_value=None)) as local_mock, \
         patch.object(router, "_try_home_assistant_ai", AsyncMock(return_value=ai_response)) as ai_mock, \
         patch.object(router.smart_runner, "run", AsyncMock()) as smart_mock:
        response = await router.handle(req)

    local_mock.assert_awaited_once()
    ai_mock.assert_awaited_once()
    smart_mock.assert_not_called()
    assert response == ai_response


@pytest.mark.asyncio
async def test_cascade_falls_through_to_full_hermes_when_ha_ai_misses(tmp_path):
    cfg = BridgeConfig(
        profile="default",
        hermes_bin="hermes",
        hermes_provider=None,
        hermes_model=None,
        hermes_toolsets=None,
        ha_url="http://ha.local",
        ha_token="token",
        ha_ai_provider="openrouter",
        ha_ai_timeout=12,
        timeout=5,
        routing_mode="cascade",
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
    )
    store = SessionStore(tmp_path / "db.sqlite3")
    router = Router(cfg, store)
    req = ConversationRequest(text="Erzähl mir etwas Komplexes", conversation_id="c2", language="de")

    with patch.object(router, "_try_home_assistant_local", AsyncMock(return_value=None)) as local_mock, \
         patch.object(router, "_try_home_assistant_ai", AsyncMock(return_value=None)) as ai_mock, \
         patch.object(router.smart_runner, "run", AsyncMock(return_value=FakeResult("Hermes Antwort", "smart2"))) as smart_mock:
        response = await router.handle(req)

    local_mock.assert_awaited_once()
    ai_mock.assert_awaited_once()
    smart_mock.assert_awaited_once()
    assert response == ConversationResponse(
        response="Hermes Antwort",
        conversation_id="c2",
        handled_by="hermes_smart",
        session_id="smart2",
    )


# --- regression tests for the OCR audit fixes ---------------------------------


def make_router(tmp_path, **overrides):
    values = {
        "profile": "default",
        "hermes_bin": "hermes",
        "hermes_provider": None,
        "hermes_model": None,
        "hermes_toolsets": None,
        "ha_url": None,
        "ha_token": None,
        "ha_ai_provider": None,
        "ha_ai_timeout": 12,
        "timeout": 5,
        "routing_mode": "hermes_only",
        "data_dir": tmp_path,
        "host": "127.0.0.1",
        "port": 0,
    }
    values.update(overrides)
    return Router(BridgeConfig(**values), SessionStore(tmp_path / "db.sqlite3"))


async def test_cascade_execution_error_is_not_retried(tmp_path):
    router = make_router(tmp_path, routing_mode="cascade")
    req = ConversationRequest(text="Mach etwas", conversation_id="c1")
    failing = AsyncMock(side_effect=HermesExecutionError(1, "boom"))
    with patch.object(router, "_try_home_assistant_local", AsyncMock(return_value=None)), \
         patch.object(router, "_try_home_assistant_ai", AsyncMock(return_value=None)), \
         patch.object(router.smart_runner, "run", failing), \
         pytest.raises(HermesExecutionError):
        await router.handle(req)
    failing.assert_awaited_once()


async def test_missing_session_id_is_not_persisted(tmp_path):
    router = make_router(tmp_path)
    req = ConversationRequest(text="Hallo", conversation_id="c1")
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi", session_id=None))):
        response = await router.handle(req)
    assert response.session_id is None
    assert router.store.lookup("c1") is None


async def test_failed_resume_drops_stale_mapping(tmp_path):
    router = make_router(tmp_path)
    req = ConversationRequest(text="Hallo", conversation_id="c1")
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi", session_id="old"))):
        await router.handle(req)
    run = AsyncMock(side_effect=[HermesExecutionError(1, "cannot resume"), FakeResult("Hi", session_id=None)])
    with patch.object(router.runner, "run", run):
        response = await router.handle(req)
    assert run.await_args_list[1].args[1] is None
    assert response.session_id is None
    assert router.store.lookup("c1") is None


async def test_successful_resume_keeps_session_without_new_id(tmp_path):
    router = make_router(tmp_path)
    req = ConversationRequest(text="Hallo", conversation_id="c1")
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi", session_id="s1"))):
        await router.handle(req)
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi", session_id=None))):
        response = await router.handle(req)
    assert response.session_id == "s1"


async def test_local_first_escalation_reports_smart_route(tmp_path):
    router = make_router(tmp_path, routing_mode="local_first")
    req = ConversationRequest(text="Licht an", conversation_id="c1")
    with patch.object(router, "_try_home_assistant_local", AsyncMock(return_value=None)), \
         patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Welches Licht?"))), \
         patch.object(router.smart_runner, "run", AsyncMock(return_value=FakeResult("Erledigt", "s2"))):
        response = await router.handle(req)
    assert response.handled_by == "hermes_smart"
    assert response.response == "Erledigt"


async def test_no_local_clarification_for_unrelated_request(tmp_path):
    router = make_router(tmp_path, routing_mode="local_first", ha_url="http://ha", ha_token="t")
    router._local_agent_reached = True
    req = ConversationRequest(text="Erinnere mich morgen an den Arzttermin", conversation_id="c1")
    with patch.object(router, "_try_home_assistant_local", AsyncMock(return_value=None)), \
         patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Mache ich."))) as run:
        response = await router.handle(req)
    run.assert_awaited_once()
    assert response.handled_by == "hermes"


async def test_no_local_clarification_when_ha_unreachable(tmp_path):
    router = make_router(tmp_path, routing_mode="local_first", ha_url="http://ha", ha_token="t")
    req = ConversationRequest(text="Licht an", conversation_id="c1")
    with patch.object(router, "_try_home_assistant_local", AsyncMock(return_value=None)), \
         patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Licht ist an."))):
        response = await router.handle(req)
    assert response.handled_by == "hermes"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Licht im Wohnzimmer aus", "Schalte das Licht im wohnzimmer aus"),
        ("Licht Wohnzimmer aus", "Schalte das Licht im wohnzimmer aus"),
        ("mach das licht in der küche an", "Schalte das Licht im küche an"),
        ("Licht an", None),
    ],
)
def test_normalize_local_command(tmp_path, text, expected):
    assert make_router(tmp_path)._normalize_local_command(text) == expected


@pytest.mark.parametrize(
    ("text", "canned"),
    [
        ("Was kannst du?", True),
        ("was kannst du alles", True),
        ("Und das kannst du alles?", True),
        ("Was kannst du mir über die Temperatur im Wohnzimmer sagen?", False),
    ],
)
def test_canned_response_only_for_full_question(tmp_path, text, canned):
    assert (make_router(tmp_path)._fast_canned_response(text) is not None) is canned


async def test_trace_failure_does_not_fail_request(tmp_path):
    router = make_router(tmp_path, trace_enabled=True)
    (tmp_path / "conversation_traces.jsonl").mkdir()  # makes the trace write fail
    req = ConversationRequest(text="Hallo", conversation_id="c1")
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi"))):
        response = await router.handle(req)
    assert response.response == "Hi"


async def test_trace_disabled_by_default_and_private_when_enabled(tmp_path):
    req = ConversationRequest(text="Hallo", conversation_id="c1", user_name="Nico", user_id="u1")
    router = make_router(tmp_path)
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi"))):
        await router.handle(req)
    trace = tmp_path / "conversation_traces.jsonl"
    assert not trace.exists()

    router = make_router(tmp_path, trace_enabled=True)
    with patch.object(router.runner, "run", AsyncMock(return_value=FakeResult("Hi"))):
        await router.handle(req)
    assert trace.stat().st_mode & 0o077 == 0
    assert "Nico" not in trace.read_text()


async def test_same_conversation_is_serialized(tmp_path):
    router_a = make_router(tmp_path)
    router_b = Router(router_a.config, router_a.store)
    active = 0
    max_active = 0

    async def slow_run(prompt, resume):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.05)
        active -= 1
        return FakeResult("Hi", session_id=resume or "first")

    req = ConversationRequest(text="Hallo", conversation_id="c1")
    with patch.object(router_a.runner, "run", slow_run), patch.object(router_b.runner, "run", slow_run):
        first, second = await asyncio.gather(router_a.handle(req), router_b.handle(req))
    assert max_active == 1
    assert first.session_id == second.session_id == "first"


async def test_ha_ai_stalled_handshake_times_out(tmp_path):
    router = make_router(tmp_path, ha_url="http://ha", ha_token="t", ha_ai_provider="p", ha_ai_timeout=0.2)

    class StalledWS:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def recv(self):
            await asyncio.sleep(3600)

    req = ConversationRequest(text="Hallo", conversation_id="c1")
    with patch("bridge.router.websockets.connect", lambda *a, **k: StalledWS()):
        result = await asyncio.wait_for(router._try_home_assistant_ai(req), timeout=2)
    assert result is None


def test_ha_ai_event_matching(tmp_path):
    router = make_router(tmp_path)
    assert router._event_matches_request({"answer": "x"}, "Hallo")
    assert router._event_matches_request({"prompt": "Hallo"}, "Hallo")
    assert not router._event_matches_request({"prompt": "Andere Frage"}, "Hallo")
