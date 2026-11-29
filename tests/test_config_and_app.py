import pytest
from fastapi.testclient import TestClient

from bridge.app import app
from bridge.config import BridgeConfig


@pytest.mark.parametrize("value", ["inf", "nan", "0", "-5", "abc"])
def test_timeout_must_be_finite_positive(monkeypatch, tmp_path, value):
    monkeypatch.setenv("HERMES_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HERMES_TIMEOUT", value)
    with pytest.raises(ValueError, match="HERMES_TIMEOUT"):
        BridgeConfig.from_env()


def test_trace_is_opt_in(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HERMES_TRACE", raising=False)
    assert BridgeConfig.from_env().trace_enabled is False
    monkeypatch.setenv("HERMES_TRACE", "1")
    assert BridgeConfig.from_env().trace_enabled is True


def test_info_requires_token(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HERMES_BRIDGE_TOKEN", "secret")
    with TestClient(app) as client:
        assert client.get("/api/info").status_code == 401
        assert client.get("/api/info", headers={"Authorization": "Bearer wrong"}).status_code == 401
        ok = client.get("/api/info", headers={"Authorization": "Bearer secret"})
        assert ok.status_code == 200
        assert ok.json()["profile"]
