import json

import pytest
from click.testing import CliRunner

from satori_cli import cli
from satori_cli.commands.webhook import webhook

URL = "https://hooks.example.com/satori"
SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
SAVED = {
    "name": "grok",
    "url": URL,
    "headers": ["Authorization"],
    "wrap": None,
    "include_findings": False,
    "created_at": "2026-01-01T00:00:00",
}


class _FakeResponse:
    def __init__(self, payload=None):
        self._payload = payload

    def json(self):
        return self._payload


def _record(monkeypatch, method: str, payload=None) -> list:
    requests = []

    def call(path, **kwargs):
        requests.append((path, kwargs.get("json")))
        return _FakeResponse(payload)

    monkeypatch.setattr(f"satori_cli.commands.webhook.client.{method}", call)
    return requests


def _printed(monkeypatch) -> list:
    printed = []
    monkeypatch.setattr(
        "satori_cli.commands.webhook.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )
    return printed


def _tty(monkeypatch, is_tty: bool):
    monkeypatch.setattr("satori_cli.commands.webhook._stdin_is_tty", lambda: is_tty)


def test_webhook_is_a_command_that_takes_org():
    command = cli.commands["webhook"]

    assert command is webhook
    assert sorted(command.commands) == ["add", "list", "remove", "rotate", "test"]
    for subcommand in command.commands.values():
        assert "--org" in [o for p in subcommand.params for o in p.opts]


def test_list(monkeypatch):
    other = dict(SAVED, name="n8n", headers=[], wrap="text", include_findings=True)
    _record(monkeypatch, "get", [SAVED, other])
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(webhook, ["list"])

    assert result.exit_code == 0, result.output
    cells = [list(column._cells) for column in printed[0].columns]
    assert cells == [
        ["grok", "n8n"],
        [URL, URL],
        ["Authorization", ""],
        ["", "text"],
        ["", "yes"],
        ["2026-01-01T00:00:00", "2026-01-01T00:00:00"],
    ]


def test_add_sends_everything_and_prints_the_secret_once(monkeypatch):
    requests = _record(monkeypatch, "put", dict(SAVED, secret=SECRET))
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(
        webhook,
        [
            "add",
            "grok",
            URL,
            "--header",
            "Authorization: Bearer a:b",
            "--header",
            "anthropic-version:2023-06-01",
            "--wrap",
            "text",
            "--include",
            "findings",
        ],
    )

    assert result.exit_code == 0, result.output
    assert requests == [
        (
            "/settings/webhooks/grok",
            {
                "url": URL,
                "headers": {
                    "Authorization": "Bearer a:b",
                    "anthropic-version": "2023-06-01",
                },
                "wrap": "text",
                "include_findings": True,
            },
        )
    ]
    assert printed[0] == "grok saved"
    assert printed[1] == f"Signing secret: {SECRET}"
    assert "not shown again" in printed[2]


def test_add_that_replaces_has_no_secret_to_print(monkeypatch):
    requests = _record(monkeypatch, "put", dict(SAVED, secret=None))
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(webhook, ["add", "grok", URL])

    assert result.exit_code == 0, result.output
    assert requests[0][1] == {
        "url": URL,
        "headers": {},
        "wrap": None,
        "include_findings": False,
    }
    assert printed == ["grok saved"]


def test_add_asks_for_the_value_of_a_bare_header(monkeypatch):
    requests = _record(monkeypatch, "put", dict(SAVED, secret=SECRET))
    _printed(monkeypatch)
    _tty(monkeypatch, True)
    asked = []

    def prompt(text, hide_input=False):
        asked.append((text, hide_input))
        return " Bearer key "

    monkeypatch.setattr("satori_cli.commands.webhook.click.prompt", prompt)

    result = CliRunner().invoke(
        webhook, ["add", "grok", URL, "--header", "Authorization"]
    )

    assert result.exit_code == 0, result.output
    assert asked == [("Authorization value", True)]
    assert requests[0][1]["headers"] == {"Authorization": "Bearer key"}


def test_add_cannot_ask_without_a_terminal(monkeypatch):
    requests = _record(monkeypatch, "put")
    _tty(monkeypatch, False)

    result = CliRunner().invoke(
        webhook, ["add", "grok", URL, "--header", "Authorization"]
    )

    assert result.exit_code == 2
    assert "Authorization: VALUE" in result.output
    assert requests == []


@pytest.mark.parametrize("header", [": value", "X-Key:", "X-Key:   "])
def test_add_refuses_a_header_without_name_or_value(monkeypatch, header):
    requests = _record(monkeypatch, "put")

    result = CliRunner().invoke(webhook, ["add", "grok", URL, "--header", header])

    assert result.exit_code == 2
    assert requests == []


def test_add_only_includes_findings(monkeypatch):
    requests = _record(monkeypatch, "put")

    result = CliRunner().invoke(webhook, ["add", "grok", URL, "--include", "output"])

    assert result.exit_code == 2
    assert requests == []


def test_add_json_prints_the_response(monkeypatch):
    _record(monkeypatch, "put", dict(SAVED, secret=SECRET))

    result = CliRunner().invoke(webhook, ["add", "grok", URL, "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == dict(SAVED, secret=SECRET)


@pytest.mark.parametrize(
    "answer, code, message",
    [
        ({"delivered": True, "status": 200, "error": None}, 0, "grok answered 200"),
        (
            {"delivered": False, "status": 401, "error": None},
            1,
            "grok answered 401, the event was not accepted",
        ),
        (
            {"delivered": False, "status": None, "error": "The receiver timed out"},
            1,
            "grok was not reached: The receiver timed out",
        ),
    ],
)
def test_test_reports_the_answer(monkeypatch, answer, code, message):
    requests = _record(monkeypatch, "post", answer)
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(webhook, ["test", "grok"])

    assert result.exit_code == code, result.output
    assert requests == [("/settings/webhooks/grok/test", None)]
    assert printed == [message]


def test_test_json_fails_when_not_delivered(monkeypatch):
    answer = {"delivered": False, "status": 500, "error": None}
    _record(monkeypatch, "post", answer)

    result = CliRunner().invoke(webhook, ["test", "grok", "--json"])

    assert result.exit_code == 1
    assert json.loads(result.output) == answer


def test_rotate_prints_the_new_secret(monkeypatch):
    requests = _record(monkeypatch, "post", {"secret": SECRET})
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(webhook, ["rotate", "grok"])

    assert result.exit_code == 0, result.output
    assert requests == [("/settings/webhooks/grok/secret", None)]
    assert printed[0] == f"Signing secret: {SECRET}"


def test_remove(monkeypatch):
    requests = _record(monkeypatch, "delete")
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(webhook, ["remove", "grok"])

    assert result.exit_code == 0, result.output
    assert requests == [("/settings/webhooks/grok", None)]
    assert printed == ["grok deleted"]


def test_remove_json(monkeypatch):
    _record(monkeypatch, "delete")

    result = CliRunner().invoke(webhook, ["remove", "grok", "--json"])

    assert json.loads(result.output) == {"name": "grok", "deleted": True}


def test_name_is_escaped_in_the_path(monkeypatch):
    requests = _record(monkeypatch, "delete")
    _printed(monkeypatch)

    CliRunner().invoke(webhook, ["remove", "a/b"])

    assert requests == [("/settings/webhooks/a%2Fb", None)]
