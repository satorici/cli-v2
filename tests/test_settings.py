from click.testing import CliRunner

from satori_cli.commands.settings import settings


class _FakeResponse:
    def __init__(self, payload=None):
        self._payload = payload or {}

    def json(self):
        return self._payload


FULL_PAYLOAD = {
    "profile": {"name": "Ada", "email": "user@example.com", "github": None},
    "automation": {"automatically_open_fix_prs": True},
    "github": {"token": {"configured": True}},
    "ai": {
        "provider": "anthropic",
        "model_id": "claude-sonnet-4-5",
        "credentials": {
            "anthropic": {"configured": True},
            "openai": {"configured": False},
            "openrouter": {"configured": False},
        },
        "models": {
            "anthropic": ["claude-sonnet-4-5", "claude-opus-4-5"],
            "openai": ["gpt-4o", "gpt-4.1"],
            "openrouter": ["anthropic/claude-sonnet-4.5"],
        },
    },
    "notify": {
        "default": "slack",
        "slack_workspace": "T123",
        "slack_channel": "C456",
        "email": "user@example.com",
        "discord": None,
        "telegram": None,
    },
}


def _table_dict(table) -> dict:
    keys = list(table.columns[0]._cells)
    values = list(table.columns[1]._cells)
    return dict(zip(keys, values))


def test_settings_lists_all_sections(monkeypatch):
    request = {}
    printed = []

    def get(path):
        request["path"] = path
        return _FakeResponse(FULL_PAYLOAD)

    monkeypatch.setattr("satori_cli.commands.settings.client.get", get)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )

    result = CliRunner().invoke(settings)

    assert result.exit_code == 0, result.output
    assert request["path"] == "/settings"
    assert len(printed) == 5
    profile, github, ai, notify, automation = printed
    assert _table_dict(profile)["name"] == "Ada"
    assert _table_dict(automation)["fix_prs"] == "true"
    assert _table_dict(github)["github"] == "configured"
    assert _table_dict(ai)["ai.provider"] == "anthropic"
    assert _table_dict(ai)["ai.openai"] == "(not set)"
    assert _table_dict(notify)["default"] == "slack"
    assert _table_dict(notify)["discord"] == "(not set)"


def test_settings_gets_notify_key(monkeypatch):
    printed = []

    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(FULL_PAYLOAD),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )

    result = CliRunner().invoke(settings, ["email"])

    assert result.exit_code == 0, result.output
    assert printed == ["user@example.com"]


def test_settings_gets_github_configured(monkeypatch):
    printed = []

    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(FULL_PAYLOAD),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )

    result = CliRunner().invoke(settings, ["github"])

    assert result.exit_code == 0, result.output
    assert printed == ["configured"]


def test_settings_gets_ai_credential_status(monkeypatch):
    printed = []

    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(FULL_PAYLOAD),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )

    result = CliRunner().invoke(settings, ["ai.openai"])

    assert result.exit_code == 0, result.output
    assert printed == ["(not set)"]


def _capture_patch(monkeypatch) -> list:
    bodies = []

    def patch(path, json):
        bodies.append(json)
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )
    return bodies


def test_settings_sets_and_clears_the_profile_name(monkeypatch):
    bodies = _capture_patch(monkeypatch)

    assert CliRunner().invoke(settings, ["name", "Ada Lovelace"]).exit_code == 0
    assert CliRunner().invoke(settings, ["name", "--clear"]).exit_code == 0

    assert bodies == [
        {"profile": {"name": "Ada Lovelace"}},
        {"profile": {"name": None}},
    ]


def test_settings_turns_fix_prs_on_and_off(monkeypatch):
    bodies = _capture_patch(monkeypatch)

    assert CliRunner().invoke(settings, ["fix_prs", "true"]).exit_code == 0
    assert CliRunner().invoke(settings, ["fix_prs", "False"]).exit_code == 0
    assert CliRunner().invoke(settings, ["fix_prs", "--clear"]).exit_code == 0
    assert CliRunner().invoke(settings, ["fix_prs", "yes"]).exit_code == 1

    assert bodies == [
        {"automation": {"automatically_open_fix_prs": True}},
        {"automation": {"automatically_open_fix_prs": False}},
        {"automation": {"automatically_open_fix_prs": False}},
    ]


def test_settings_gets_fix_prs_and_name_when_the_api_omits_them(monkeypatch):
    printed = []
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get", lambda path: _FakeResponse({})
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )

    assert CliRunner().invoke(settings, ["fix_prs"]).exit_code == 0
    assert CliRunner().invoke(settings, ["name"]).exit_code == 0

    assert printed == ["false", "(not set)"]


def test_settings_sets_notify_value(monkeypatch):
    request = {}

    def patch(path, json):
        request["path"] = path
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["email", "new@example.com"])

    assert result.exit_code == 0, result.output
    assert request["path"] == "/settings"
    assert request["body"] == {"notify": {"email": "new@example.com"}}


def test_settings_sets_github(monkeypatch):
    request = {}

    def patch(path, json):
        request["path"] = path
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["github", "ghp_test"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {"github": {"token": "ghp_test"}}


def test_settings_sets_ai_credential(monkeypatch):
    request = {}

    def patch(path, json):
        request["path"] = path
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.openai", "sk-test"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {"ai": {"credentials": {"openai": "sk-test"}}}


def test_settings_sets_ai_provider_picks_model(monkeypatch):
    request = {}

    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(FULL_PAYLOAD),
    )

    def patch(path, json):
        request["path"] = path
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.provider", "openai"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {
        "ai": {"provider": "openai", "model_id": "gpt-4o"},
    }


def test_settings_sets_ai_model_id(monkeypatch):
    request = {}

    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(FULL_PAYLOAD),
    )

    def patch(path, json):
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.model_id", "claude-opus-4-5"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {
        "ai": {"provider": "anthropic", "model_id": "claude-opus-4-5"},
    }


def test_settings_clear_notify(monkeypatch):
    request = {}

    def patch(path, json):
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["email", "--clear"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {"notify": {"email": None}}


def test_settings_clear_github(monkeypatch):
    request = {}

    def patch(path, json):
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["github", "--clear"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {"github": {"token": None}}


def test_settings_clear_ai_provider(monkeypatch):
    request = {}

    def patch(path, json):
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.provider", "--clear"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {"ai": {"provider": None}}


def test_settings_clear_ai_credential(monkeypatch):
    request = {}

    def patch(path, json):
        request["body"] = json
        return _FakeResponse()

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.anthropic", "--clear"])

    assert result.exit_code == 0, result.output
    assert request["body"] == {"ai": {"credentials": {"anthropic": None}}}


def test_settings_clear_ai_model_id_rejected(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.patch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not patch")),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stderr.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.model_id", "--clear"])

    assert result.exit_code != 0


def test_settings_invalid_key_exits_nonzero():
    result = CliRunner().invoke(settings, ["datadog_api_key"])
    assert result.exit_code != 0


def test_settings_invalid_default_exits_nonzero(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.patch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not patch")),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stderr.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["default", "datadog"])

    assert result.exit_code != 0


def test_settings_invalid_ai_provider_exits_nonzero(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.patch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not patch")),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stderr.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["ai.provider", "bedrock"])

    assert result.exit_code != 0


def test_settings_empty_value_rejected(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.patch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not patch")),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stderr.print", lambda *args, **kwargs: None
    )

    result = CliRunner().invoke(settings, ["email", ""])

    assert result.exit_code != 0


def test_settings_clear_with_value_is_usage_error():
    result = CliRunner().invoke(settings, ["email", "x", "--clear"])
    assert result.exit_code != 0


# --- OpenRouter OAuth connection and the official playbooks' LLM defaults ---

import copy

import httpx2
import pytest

from satori_cli.commands import settings as settings_module

OPENROUTER = {
    "source": "oauth",
    "connected_at": "2026-12-01T10:00:00Z",
    "state": "active",
    "label": "Satori",
    "limit": 50,
    "limit_remaining": 40,
    "usage": 10,
    "expires_at": None,
}


def _payload(openrouter=None, playbooks=None) -> dict:
    payload = copy.deepcopy(FULL_PAYLOAD)
    payload["ai"]["openrouter"] = openrouter
    payload["ai"]["playbooks"] = playbooks or {
        "model": "anthropic/claude-sonnet-4.5",
        "provider": "anthropic",
        "budget": 10,
    }
    return payload


def _no_patch(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.patch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not patch")),
    )


def _capture_output(monkeypatch) -> tuple[list, list]:
    out, err = [], []
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print",
        lambda *args, **kwargs: out.append(args[0] if args else None),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stdout.print_json",
        lambda *args, data=None, **kwargs: out.append(data),
    )
    monkeypatch.setattr(
        "satori_cli.commands.settings.stderr.print",
        lambda *args, **kwargs: err.append(" ".join(str(a) for a in args)),
    )
    return out, err


@pytest.mark.parametrize("args", [
    ["ai.openrouter", "sk-or-v1-abc"],
    ["set", "ai.openrouter", "sk-or-v1-abc"],
])
def test_settings_refuses_to_send_an_openrouter_key(monkeypatch, args):
    _no_patch(monkeypatch)
    _, err = _capture_output(monkeypatch)

    result = CliRunner().invoke(settings, args)

    assert result.exit_code == 1
    assert "satori-v2 settings connect openrouter" in " ".join(err)


@pytest.mark.parametrize("args", [
    ["ai.openrouter", "--clear"],
    ["clear", "ai.openrouter"],
])
def test_settings_clear_openrouter_disconnects_and_points_to_revoking(monkeypatch, args):
    bodies = _capture_patch(monkeypatch)
    out, _ = _capture_output(monkeypatch)

    result = CliRunner().invoke(settings, args)

    assert result.exit_code == 0, result.output
    assert bodies == [{"ai": {"credentials": {"openrouter": None}}}]
    assert "openrouter.ai/settings/keys" in out[-1]


def test_settings_set_and_clear_subcommands_match_the_key_form(monkeypatch):
    bodies = _capture_patch(monkeypatch)

    assert CliRunner().invoke(settings, ["set", "email", "a@example.com"]).exit_code == 0
    assert CliRunner().invoke(settings, ["clear", "email"]).exit_code == 0

    assert bodies == [{"notify": {"email": "a@example.com"}}, {"notify": {"email": None}}]


def test_settings_sets_and_clears_the_playbooks_defaults(monkeypatch):
    bodies = _capture_patch(monkeypatch)

    for args in (
        ["ai.playbooks.model", "openai/gpt-4.1"],
        ["set", "ai.playbooks.provider", "azure"],
        ["ai.playbooks.budget", "25"],
        ["set", "ai.playbooks.budget", "2.5"],
        ["ai.playbooks.model", "--clear"],
        ["clear", "ai.playbooks.provider"],
        ["clear", "ai.playbooks.budget"],
    ):
        result = CliRunner().invoke(settings, args)
        assert result.exit_code == 0, (args, result.output)

    assert bodies == [
        {"ai": {"playbooks": {"model": "openai/gpt-4.1"}}},
        {"ai": {"playbooks": {"provider": "azure"}}},
        {"ai": {"playbooks": {"budget": 25}}},
        {"ai": {"playbooks": {"budget": 2.5}}},
        {"ai": {"playbooks": {"model": None}}},
        {"ai": {"playbooks": {"provider": None}}},
        {"ai": {"playbooks": {"budget": None}}},
    ]


@pytest.mark.parametrize("value", ["0", "-1", "1000.01", "abc", "nan", "inf"])
def test_settings_rejects_a_budget_out_of_range(monkeypatch, value):
    _no_patch(monkeypatch)
    _, err = _capture_output(monkeypatch)

    # `--` so that -1 is a value, not an option
    result = CliRunner().invoke(settings, ["ai.playbooks.budget", "--", value])

    assert result.exit_code == 1
    assert "ai.playbooks.budget" in " ".join(err)


def test_settings_accepts_the_max_budget(monkeypatch):
    bodies = _capture_patch(monkeypatch)
    assert CliRunner().invoke(settings, ["ai.playbooks.budget", "1000"]).exit_code == 0
    assert bodies == [{"ai": {"playbooks": {"budget": 1000}}}]


def test_settings_shows_the_api_detail_on_a_400(monkeypatch):
    request = httpx2.Request("PATCH", "https://api-v2.satori.ci/settings")
    response = httpx2.Response(
        400,
        json={"detail": "Provider 'azure' does not serve model 'x'"},
        request=request,
    )

    def patch(path, json):
        raise httpx2.HTTPStatusError("400", request=request, response=response)

    monkeypatch.setattr("satori_cli.commands.settings.client.patch", patch)

    result = CliRunner().invoke(settings, ["ai.playbooks.provider", "azure"])

    assert result.exit_code == 1
    assert "Provider 'azure' does not serve model 'x'" in result.output


def test_settings_lists_openrouter_and_playbooks(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(_payload(OPENROUTER)),
    )
    out, err = _capture_output(monkeypatch)

    result = CliRunner().invoke(settings)

    assert result.exit_code == 0, result.output
    ai = _table_dict(out[2])
    assert ai["ai.openrouter"] == "connected (oauth, active)"
    assert ai["ai.openrouter.source"] == "oauth"
    assert ai["ai.openrouter.state"] == "active"
    assert ai["ai.openrouter.cap"] == "$50.00"
    assert ai["ai.openrouter.used"] == "$10.00"
    assert ai["ai.openrouter.remaining"] == "$40.00"
    assert ai["ai.openrouter.expires_at"] == "never"
    assert ai["ai.playbooks.model"] == "anthropic/claude-sonnet-4.5"
    assert ai["ai.playbooks.provider"] == "anthropic"
    assert ai["ai.playbooks.budget"] == "$10.00 per execution"
    assert err == []


def test_settings_lists_no_openrouter_connection(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(_payload(None, {"model": None, "provider": None, "budget": 10})),
    )
    out, err = _capture_output(monkeypatch)

    assert CliRunner().invoke(settings).exit_code == 0

    ai = _table_dict(out[2])
    assert ai["ai.openrouter"] == "(not set)"
    assert "ai.openrouter.state" not in ai
    assert ai["ai.playbooks.model"] == "(not set)"
    assert err == []


def test_settings_lists_an_uncapped_key(monkeypatch):
    connection = {**OPENROUTER, "limit": None, "limit_remaining": None}
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(_payload(connection)),
    )
    out, err = _capture_output(monkeypatch)

    assert CliRunner().invoke(settings).exit_code == 0

    ai = _table_dict(out[2])
    assert ai["ai.openrouter.cap"] == "no cap"
    assert ai["ai.openrouter.remaining"] == "no cap"
    assert err == []


@pytest.mark.parametrize("connection, words", [
    ({**OPENROUTER, "state": "rejected"}, "reconnect"),
    ({**OPENROUTER, "limit_remaining": 4.99}, "almost spent"),
])
def test_settings_warns_about_the_openrouter_key(monkeypatch, connection, words):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(_payload(connection)),
    )
    _, err = _capture_output(monkeypatch)

    assert CliRunner().invoke(settings).exit_code == 0

    assert len(err) == 1 and "WARNING" in err[0] and words in err[0]


def test_settings_gets_openrouter_and_playbooks_keys(monkeypatch):
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get",
        lambda path: _FakeResponse(_payload({**OPENROUTER, "state": "rejected"})),
    )
    out, _ = _capture_output(monkeypatch)

    for key in ("ai.openrouter", "ai.playbooks.model", "ai.playbooks.provider", "ai.playbooks.budget"):
        assert CliRunner().invoke(settings, [key]).exit_code == 0

    assert out == [
        "connected (oauth, rejected)",
        "anthropic/claude-sonnet-4.5",
        "anthropic",
        "10",
    ]


def test_settings_gets_openrouter_from_an_older_api(monkeypatch):
    # an API without ai.openrouter still reports the key among the credentials
    payload = copy.deepcopy(FULL_PAYLOAD)
    payload["ai"]["credentials"]["openrouter"] = {"configured": True}
    monkeypatch.setattr(
        "satori_cli.commands.settings.client.get", lambda path: _FakeResponse(payload)
    )
    out, _ = _capture_output(monkeypatch)

    assert CliRunner().invoke(settings, ["ai.openrouter"]).exit_code == 0
    assert out == ["configured"]


class _Connect:
    """Fakes for `settings connect openrouter`: GET /settings answers from `polls` in
    order (the last one repeats), POST authorize returns the consent URL."""

    def __init__(self, monkeypatch, before, polls):
        self.answers = [before, *polls]
        self.gets = 0
        self.posts = []
        self.opened = []
        self.sleeps = 0
        monkeypatch.setattr("satori_cli.commands.settings.client.get", self.get)
        monkeypatch.setattr("satori_cli.commands.settings.client.post", self.post)
        monkeypatch.setattr(settings_module.webbrowser, "open", self.opened.append)
        monkeypatch.setattr(settings_module.time, "sleep", self.sleep)
        _no_patch(monkeypatch)
        self.out, self.err = _capture_output(monkeypatch)

    def get(self, path):
        assert path == "/settings"
        answer = self.answers[min(self.gets, len(self.answers) - 1)]
        self.gets += 1
        return _FakeResponse(_payload(answer))

    def post(self, path, **kwargs):
        self.posts.append((path, kwargs))
        return _FakeResponse({"url": "https://openrouter.ai/auth?callback_url=x"})

    def sleep(self, seconds):
        assert seconds == settings_module.CONNECT_POLL_INTERVAL_S
        self.sleeps += 1


def test_connect_openrouter_opens_the_consent_page_and_waits(monkeypatch):
    fake = _Connect(monkeypatch, None, [None, None, OPENROUTER])

    result = CliRunner().invoke(settings, ["connect", "openrouter"])

    assert result.exit_code == 0, result.output
    assert fake.posts == [("/settings/ai/openrouter/authorize", {})]
    assert fake.opened == ["https://openrouter.ai/auth?callback_url=x"]
    assert "https://openrouter.ai/auth?callback_url=x" in fake.err
    assert fake.sleeps == 3
    assert fake.out == ["OpenRouter connected (active): cap $50.00, used $10.00"]


def test_connect_openrouter_no_browser_only_prints_the_url(monkeypatch):
    fake = _Connect(monkeypatch, None, [OPENROUTER])

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser"])

    assert result.exit_code == 0, result.output
    assert fake.opened == []
    assert "https://openrouter.ai/auth?callback_url=x" in fake.err


def test_connect_openrouter_waits_for_a_new_connection_when_one_is_active(monkeypatch):
    newer = {**OPENROUTER, "connected_at": "2026-12-03T10:00:00Z", "limit": None}
    fake = _Connect(monkeypatch, OPENROUTER, [OPENROUTER, newer])

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser"])

    assert result.exit_code == 0, result.output
    assert fake.sleeps == 2
    assert fake.out == ["OpenRouter connected (active): cap no cap, used $10.00"]


def test_connect_openrouter_replaces_a_rejected_key(monkeypatch):
    rejected = {**OPENROUTER, "state": "rejected"}
    fake = _Connect(monkeypatch, rejected, [rejected, {**rejected, "state": "active"}])

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser"])

    assert result.exit_code == 0, result.output
    assert fake.sleeps == 2


def test_connect_openrouter_json(monkeypatch):
    fake = _Connect(monkeypatch, None, [OPENROUTER])

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser", "--json"])

    assert result.exit_code == 0, result.output
    assert fake.out == [OPENROUTER]


def test_connect_openrouter_times_out_with_a_message(monkeypatch):
    fake = _Connect(monkeypatch, None, [None])
    monkeypatch.setattr(settings_module, "CONNECT_TIMEOUT_S", 0)

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser"])

    assert result.exit_code == 1
    assert fake.sleeps == 1
    assert "Timed out" in fake.err[-1] and "dashboard finishes" in fake.err[-1]
    assert fake.out == []


def test_connect_openrouter_ctrl_c_exits_with_a_message(monkeypatch):
    fake = _Connect(monkeypatch, None, [None])

    def interrupt(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(settings_module.time, "sleep", interrupt)

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser"])

    assert result.exit_code == 130
    assert "Stopped waiting" in fake.err[-1] and "dashboard finishes" in fake.err[-1]
    assert "Aborted" not in result.output


def test_connect_openrouter_keeps_polling_through_network_errors(monkeypatch):
    fake = _Connect(monkeypatch, None, [OPENROUTER])
    real_get = fake.get
    failures = iter([True, False])

    def flaky_get(path):
        if fake.gets == 1 and next(failures):
            raise httpx2.ConnectError("down")
        return real_get(path)

    monkeypatch.setattr("satori_cli.commands.settings.client.get", flaky_get)

    result = CliRunner().invoke(settings, ["connect", "openrouter", "--no-browser"])

    assert result.exit_code == 0, result.output
    assert fake.sleeps == 2


def test_connect_rejects_other_providers():
    assert CliRunner().invoke(settings, ["connect", "anthropic"]).exit_code != 0
