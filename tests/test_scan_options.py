import pytest
from click.testing import CliRunner

from satori_cli.commands.scan import scan
from tests.ids import pid

JOB_ID = pid("job", 99)


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _record(monkeypatch, module: str, method: str, payload=None) -> list:
    requests = []

    def call(path, **kwargs):
        requests.append((path, kwargs.get("json")))
        return _FakeResponse(payload(path) if callable(payload) else payload)

    monkeypatch.setattr(f"satori_cli.commands.{module}.client.{method}", call)
    return requests


def test_scan_sends_timeout_and_os(monkeypatch):
    requests = _record(
        monkeypatch,
        "scan",
        "post",
        {
            "id": JOB_ID,
            "type": "SCAN",
            "playbook_source": "satori://code/semgrep.yml",
            "visibility": "PRIVATE",
            "created_at": "2026-01-01T00:00:00Z",
            "repository_data": {"repository": "satorici/satori-cli"},
            "criteria": {"quantity": 1},
            "status": "FETCHING_DATA",
        },
    )
    monkeypatch.setattr("satori_cli.commands.scan.stdout.print", lambda *args: None)

    result = CliRunner().invoke(
        scan,
        [
            "satorici/satori-cli",
            "-p",
            "satori://code/semgrep.yml",
            "--timeout",
            "900",
            "--os",
            "windows",
        ],
    )

    assert result.exit_code == 0, result.output
    body = requests[0][1]
    assert body["execution_timeout"] == 900
    assert body["container_settings"]["os"] == "windows"


@pytest.mark.parametrize(
    ("action", "status", "message"),
    [("pause", "PAUSED", "Scan paused"), ("resume", "RUNNING", "Scan resumed")],
)
def test_scan_pause_and_resume(monkeypatch, action, status, message):
    requests = _record(monkeypatch, "scan", "patch", {})

    result = CliRunner().invoke(scan, [JOB_ID, action])

    assert result.exit_code == 0, result.output
    assert requests == [(f"/jobs/scans/{JOB_ID}", {"status": status})]
    assert message in result.output
