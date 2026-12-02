import pytest
from click.testing import CliRunner

from satori_cli.commands.run import run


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


@pytest.mark.parametrize(
    ("flags", "named"),
    [
        (["--count", "2"], "--count"),
        (["--notify", "result=fail,to=slack://ID1:ID2"], "--notify"),
        (["--expire", "2 weeks"], "--expire"),
        (["--save-files"], "--save-files"),
        (["--delete-report"], "--delete-report"),
        (["--delete-output"], "--delete-output"),
        (["--files"], "--files"),
    ],
)
def test_run_repo_rejects_run_only_flags(monkeypatch, tmp_path, flags, named):
    requests = _record(monkeypatch, "run", "post", {})
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(run, ["--repo", "satorici/satori-cli", *flags])

    assert result.exit_code == 2, result.output
    assert f"{named} not supported for a repository scan" in result.output
    assert requests == []


def test_run_monitor_playbook_rejects_run_only_flags(monkeypatch, tmp_path):
    requests = _record(monkeypatch, "run", "post", {})
    playbook = tmp_path / "monitor.yml"
    playbook.write_text("settings:\n  rate: 1 hour\ntest:\n  - echo ok\n")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        run, [str(playbook), "--expire", "1 day", "--count", "3"]
    )

    assert result.exit_code == 2, result.output
    assert "--count, --expire not supported for a playbook with a cron or rate" in (
        " ".join(result.output.split())
    )
    assert requests == []
