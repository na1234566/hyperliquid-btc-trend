import os

import pytest

from hltrend.broker import build_broker


def test_default_broker_is_dry_run_and_needs_no_key(monkeypatch):
    monkeypatch.delenv("HL_SECRET_KEY", raising=False)
    monkeypatch.delenv("HL_ACCOUNT_ADDRESS", raising=False)
    broker = build_broker("dry-run", starting_equity=100.0, live_flag=False)
    assert broker.mode == "dry-run"


def test_live_requires_flag_and_confirm(monkeypatch):
    monkeypatch.setenv("HL_ACCOUNT_ADDRESS", "0xabc")
    monkeypatch.setenv("HL_SECRET_KEY", "not-a-real-key")
    monkeypatch.delenv("HL_LIVE_CONFIRM", raising=False)
    with pytest.raises(RuntimeError, match="--live"):
        build_broker("live", starting_equity=100.0, live_flag=False)
    with pytest.raises(RuntimeError, match="HL_LIVE_CONFIRM"):
        build_broker("live", starting_equity=100.0, live_flag=True)


def test_dry_run_refuses_live_flag():
    with pytest.raises(RuntimeError, match="refuses --live"):
        build_broker("dry-run", starting_equity=100.0, live_flag=True)
