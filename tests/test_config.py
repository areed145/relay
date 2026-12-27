from __future__ import annotations

from pathlib import Path

import pytest

from relay.config import ConfigError, load_config


def test_an_empty_token_variable_is_the_same_as_an_unset_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text("http: {token: from-the-file}")
    monkeypatch.setenv("RELAY_TOKEN", "")
    assert load_config(f).http.token == "from-the-file"
    f.write_text('http: {token: "${RELAY_TOKEN}"}')
    for value in ("", None):
        monkeypatch.setenv("RELAY_TOKEN", value) if value is not None else monkeypatch.delenv("RELAY_TOKEN")
        with pytest.raises(ConfigError, match="isn't set"):
            load_config(f)
    monkeypatch.setenv("RELAY_TOKEN", "s3")
    assert load_config(f).http.token == "s3"


@pytest.mark.parametrize("text", ["", "http: {port: 8000}", 'http: {token: ""}', 'http: {token: "${RELAY_TOKEN:-}"}'])
def test_a_file_that_asks_for_no_token_still_runs_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text(text)
    monkeypatch.setenv("RELAY_TOKEN", "")
    assert not load_config(f).http.token
    monkeypatch.delenv("RELAY_TOKEN")
    assert not load_config(f).http.token


def test_an_empty_http_section_and_an_empty_token_still_run_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text("http:\n  # token: from RELAY_TOKEN\n")
    monkeypatch.setenv("RELAY_TOKEN", "")
    assert not load_config(f).http.token


def test_a_named_file_that_isnt_there_stops_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = tmp_path / "relay.yaml"
    with pytest.raises(ConfigError, match="--config names a config file that isn't there: .*relay.yaml"):
        load_config(gone)
    monkeypatch.setenv("RELAY_CONFIG", str(gone))
    with pytest.raises(ConfigError, match=r"\$RELAY_CONFIG names a config file that isn't there"):
        load_config()
    monkeypatch.setenv("RELAY_CONFIG", "")
    assert load_config()


@pytest.mark.parametrize("key", ["password", "token"])
def test_an_unset_broker_secret_stops_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text(f'nats: {{user: relay, {key}: "${{BROKER}}"}}')
    monkeypatch.delenv("RELAY_NATS_PASSWORD", raising=False)
    for value in (None, ""):
        monkeypatch.delenv("BROKER", raising=False) if value is None else monkeypatch.setenv("BROKER", value)
        with pytest.raises(ConfigError, match=rf"nats\.{key} is \$\{{BROKER\}}, and that variable isn't set"):
            load_config(f)
    monkeypatch.setenv("BROKER", "s3")
    assert getattr(load_config(f).nats, key) == "s3"


def test_a_broker_password_in_the_environment_wins_over_the_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text('nats: {user: relay, password: "${BROKER}"}')
    monkeypatch.delenv("BROKER", raising=False)
    monkeypatch.setenv("RELAY_NATS_PASSWORD", "s3")
    assert load_config(f).nats.password == "s3"
