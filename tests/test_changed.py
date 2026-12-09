import shlex
import shutil
import subprocess
from io import BytesIO
from zipfile import ZipFile

import pytest
import yaml
from click.testing import CliRunner

from satori_cli.commands.local import local
from satori_cli.exceptions import SatoriError
from satori_cli.utils.bundler import make_bundle
from satori_cli.utils.changed import changed_scope
from tests.test_local_repo import _fake_local_run

GIT: str = shutil.which("git") or ""
pytestmark = pytest.mark.skipif(not GIT, reason="git not installed")


def _git(repo, *args):
    subprocess.run(
        [GIT, "-C", str(repo), *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.test")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("a = 1\n")
    (tmp_path / "src/b.py").write_text("b = 1\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def test_no_changes_is_a_full_run(repo):
    scope = changed_scope(GIT, str(repo))
    assert scope.mode == "full"
    assert scope.reason == "no changes since HEAD"
    assert scope.parameters() == {}


def test_modified_staged_and_untracked_files_but_not_deleted(repo):
    (repo / "src/a.py").write_text("a = 2\n")
    (repo / "src/new.py").write_text("n = 1\n")
    (repo / "src/c d.py").write_text("c = 1\n")
    _git(repo, "add", "src/new.py")
    (repo / "src/b.py").unlink()

    scope = changed_scope(GIT, str(repo))

    assert scope.mode == "changed"
    assert sorted(scope.files) == ["src/a.py", "src/c d.py", "src/new.py"]
    params = scope.parameters()
    assert params["CHANGED_SINCE"] == ["HEAD"]
    assert len(params["CHANGED_FILES"]) == 1
    assert sorted(shlex.split(params["CHANGED_FILES"][0])) == sorted(scope.files)


def test_since_a_ref_includes_committed_changes(repo):
    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / "src/a.py").write_text("a = 2\n")
    _git(repo, "commit", "-qam", "change")

    assert changed_scope(GIT, str(repo)).mode == "full"
    scope = changed_scope(GIT, str(repo), "main")
    assert scope.mode == "changed"
    assert scope.files == ["src/a.py"]
    assert scope.describe() == "1 changed file since main"


def test_a_global_file_change_runs_everything(repo):
    (repo / "src/a.py").write_text("a = 2\n")
    (repo / "pyproject.toml").write_text("[project]\nname = 'y'\n")

    scope = changed_scope(GIT, str(repo))

    assert scope.mode == "full"
    assert scope.reason == "pyproject.toml changed"


def test_paths_are_relative_to_a_subdirectory(repo):
    (repo / "src/a.py").write_text("a = 2\n")
    (repo / "README.md").write_text("x\n")

    scope = changed_scope(GIT, str(repo / "src"))

    assert scope.files == ["a.py"]


def test_a_leading_dash_is_not_an_option(repo):
    (repo / "-x.py").write_text("x = 1\n")
    assert changed_scope(GIT, str(repo)).parameters()["CHANGED_FILES"] == ["./-x.py"]


def test_unknown_ref_and_non_git_directory_fail(repo, tmp_path_factory):
    with pytest.raises(SatoriError, match="unknown git ref"):
        changed_scope(GIT, str(repo), "nope")
    with pytest.raises(SatoriError, match="needs a git checkout"):
        changed_scope(GIT, str(tmp_path_factory.mktemp("plain")))


def test_bundle_drops_only_root_input_definitions(tmp_path):
    (tmp_path / ".satori.yml").write_text(
        "settings: {name: x}\n"
        "CHANGED_FILES: [['.']]\n"
        "OTHER: [['keep']]\n"
        "lint:\n  run:\n  - ruff check ${{CHANGED_FILES}}\n"
    )

    with ZipFile(
        BytesIO(
            make_bundle(tmp_path / ".satori.yml", ("CHANGED_FILES", "CHANGED_SINCE"))
        )
    ) as zf:
        root = yaml.safe_load(zf.read(".satori.yml"))
    assert "CHANGED_FILES" not in root
    assert root["OTHER"] == [["keep"]]
    assert root["lint"]["run"] == ["ruff check ${{CHANGED_FILES}}"]

    raw = (tmp_path / ".satori.yml").read_bytes()
    with ZipFile(BytesIO(make_bundle(tmp_path / ".satori.yml"))) as zf:
        assert zf.read(".satori.yml") == raw


def test_local_changed_passes_parameters_and_drops_defaults(monkeypatch, repo):
    (repo / ".satori.yml").write_text(
        "CHANGED_FILES: [['.']]\nlint:\n  run:\n  - ruff check ${{CHANGED_FILES}}\n"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "playbook")
    (repo / "src/a.py").write_text("a = 2\n")
    posts, _ = _fake_local_run(monkeypatch)
    monkeypatch.setattr("satori_cli.commands.local.origin_repository", lambda d: None)
    bundled: list = []
    monkeypatch.setattr(
        "satori_cli.models.make_bundle",
        lambda path, drop_inputs=(): bundled.append(tuple(drop_inputs)) or b"zip",
    )

    result = CliRunner().invoke(local, [str(repo), "--changed", "-d", "X=1"])

    assert result.exit_code == 0, result.output
    assert "Scope: 1 changed file since HEAD" in result.output
    params = posts[0]["json"]["parameters"]
    assert params["CHANGED_FILES"] == ["src/a.py"]
    assert params["CHANGED_SINCE"] == ["HEAD"]
    assert params["X"] == ["1"]
    assert bundled == [("CHANGED_FILES", "CHANGED_SINCE")]


def test_local_changed_without_changes_runs_the_playbook_as_is(monkeypatch, repo):
    (repo / ".satori.yml").write_text(
        "CHANGED_FILES: [['.']]\nlint:\n  run:\n  - ruff check ${{CHANGED_FILES}}\n"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "playbook")
    posts, _ = _fake_local_run(monkeypatch)
    monkeypatch.setattr("satori_cli.commands.local.origin_repository", lambda d: None)
    bundled: list = []
    monkeypatch.setattr(
        "satori_cli.models.make_bundle",
        lambda path, drop_inputs=(): bundled.append(tuple(drop_inputs)) or b"zip",
    )

    result = CliRunner().invoke(local, [str(repo), "--changed"])

    assert result.exit_code == 0, result.output
    assert "Scope: full (no changes since HEAD)" in result.output
    assert not posts[0]["json"]["parameters"]
    assert bundled == [()]


def test_local_changed_rejects_repo(tmp_path):
    playbook = tmp_path / "playbook.yml"
    playbook.write_text("{ cmd: [echo hi] }\n")
    result = CliRunner().invoke(
        local, [str(playbook), "--since", "main", "--repo", "a/b"]
    )
    assert result.exit_code != 0
    assert "a --repo clone has no changes" in result.output
