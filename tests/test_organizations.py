import pytest
from click.testing import CliRunner

from satori_cli.commands.organization import organization, organizations

ORG = {"id": 7, "name": "Acme", "plan": "ENTERPRISE", "role": "OWNER"}
OWN = {
    "id": 4,
    "name": "Personal",
    "plan": "PRO",
    "role": "OWNER",
    "personal": True,
    "owner": {"user_id": 3, "name": "mariano"},
}
SHARED = {
    "id": 9,
    "name": "Personal",
    "plan": "COMMUNITY",
    "role": "MEMBER",
    "personal": True,
    "owner": {"user_id": 8, "name": "juan"},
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

    monkeypatch.setattr(f"satori_cli.commands.organization.client.{method}", call)
    return requests


def _printed(monkeypatch) -> list:
    printed = []
    monkeypatch.setattr(
        "satori_cli.commands.organization.stdout.print",
        lambda *args, **kwargs: printed.append(args[0] if args else None),
    )
    return printed


def _saved(monkeypatch) -> list:
    saved = []
    monkeypatch.setattr(
        "satori_cli.commands.organization.config.save",
        lambda key, value, profile: saved.append((key, value, profile)),
    )
    return saved


def test_organizations_list(monkeypatch):
    requests = _record(monkeypatch, "get", [OWN, ORG, SHARED])
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(organizations, [])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations", None)]
    table = printed[0]
    assert list(table.columns[0]._cells) == ["4", "7", "9"]
    assert list(table.columns[1]._cells) == [
        "Personal (mariano)",
        "Acme",
        "Personal (juan)",
    ]
    assert list(table.columns[3]._cells) == ["OWNER", "OWNER", "MEMBER"]


def test_organizations_create(monkeypatch):
    requests = _record(monkeypatch, "post", ORG)
    _printed(monkeypatch)

    result = CliRunner().invoke(organizations, ["create", "Acme"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations", {"name": "Acme"})]


def test_organizations_personal(monkeypatch):
    saved = _saved(monkeypatch)
    _printed(monkeypatch)

    result = CliRunner().invoke(organizations, ["personal"])

    assert result.exit_code == 0, result.output
    assert saved == [("organization", "null", "default")]


def test_organization_show(monkeypatch):
    requests = _record(monkeypatch, "get", ORG)
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7", None)]
    assert list(printed[0].columns[1]._cells) == ["Acme"]


def test_organization_personal_shows_its_owner(monkeypatch):
    requests = _record(monkeypatch, "get", [OWN, ORG, SHARED])
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["Personal"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations", None)]
    table = printed[0]
    assert list(table.columns[0]._cells) == ["4"]
    assert list(table.columns[1]._cells) == ["Personal (mariano)"]
    assert list(table.columns[2]._cells) == ["PRO"]
    assert list(table.columns[3]._cells) == ["OWNER"]


def test_another_users_personal_account_by_id(monkeypatch):
    _record(monkeypatch, "get", SHARED)
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["9"])

    assert result.exit_code == 0, result.output
    assert list(printed[0].columns[1]._cells) == ["Personal (juan)"]


def test_organization_personal_use(monkeypatch):
    requests = _record(monkeypatch, "get", ORG)
    saved = _saved(monkeypatch)
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["personal", "use", "--profile", "work"])

    assert result.exit_code == 0, result.output
    assert requests == []
    assert saved == [("organization", "null", "work")]


def test_organization_personal_add_invites_to_your_personal_account(monkeypatch):
    _record(monkeypatch, "get", [OWN, ORG, SHARED])
    requests = _record(monkeypatch, "post", {"user_id": 5, "role": "MEMBER"})
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["Personal", "add", "a@b.c"])

    assert result.exit_code == 0, result.output
    assert requests == [
        ("/organizations/4/members", {"email": "a@b.c", "role": "MEMBER"})
    ]


def test_organization_personal_members(monkeypatch):
    member = {"user_id": 3, "name": "mariano", "email": None, "role": "OWNER"}
    requests = []

    def get(path, **kwargs):
        requests.append(path)
        return _FakeResponse([OWN, ORG] if path == "/organizations" else [member])

    monkeypatch.setattr("satori_cli.commands.organization.client.get", get)
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["personal", "members"])

    assert result.exit_code == 0, result.output
    assert requests == ["/organizations", "/organizations/4/members"]


def test_personal_accounts_are_not_resolved_by_name(monkeypatch):
    _record(monkeypatch, "get", [OWN, SHARED])

    result = CliRunner().invoke(organization, ["--json", "Personal (juan)"])

    assert result.exit_code != 0


def test_organization_by_name(monkeypatch):
    requests = []

    def get(path, **kwargs):
        requests.append((path, None))
        return _FakeResponse([ORG] if path == "/organizations" else ORG)

    monkeypatch.setattr("satori_cli.commands.organization.client.get", get)
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["acme"])

    assert result.exit_code == 0, result.output
    assert requests[0] == ("/organizations", None)
    assert requests[1] == ("/organizations/7", None)
    assert list(printed[0].columns[1]._cells) == ["Acme"]


def test_organization_requires_an_id(monkeypatch):
    result = CliRunner().invoke(organization, [])

    assert result.exit_code != 0


def test_organization_use(monkeypatch):
    requests = _record(monkeypatch, "get", ORG)
    saved = _saved(monkeypatch)
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "use", "--profile", "work"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7", None)]
    assert saved == [("organization", "7", "work")]


def test_organization_rename(monkeypatch):
    requests = _record(monkeypatch, "patch", ORG)
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "rename", "New"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7", {"name": "New"})]


def test_organization_delete_asks_for_confirmation(monkeypatch):
    requests = _record(monkeypatch, "delete")
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "delete"], input="n\n")

    assert result.exit_code != 0
    assert requests == []


def test_organization_delete(monkeypatch):
    requests = _record(monkeypatch, "delete")
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "delete", "--yes"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7", None)]


def test_organization_members(monkeypatch):
    member = {"user_id": 3, "name": None, "email": "a@b.c", "role": "ADMIN"}
    requests = _record(monkeypatch, "get", [member])
    printed = _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "members"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7/members", None)]
    table = printed[0]
    assert list(table.columns[0]._cells) == ["3"]
    assert list(table.columns[1]._cells) == [""]
    assert list(table.columns[2]._cells) == ["a@b.c"]


def test_organization_add_defaults_to_member(monkeypatch):
    requests = _record(monkeypatch, "post", {"user_id": 3, "role": "MEMBER"})
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "add", "a@b.c"])

    assert result.exit_code == 0, result.output
    assert requests == [
        ("/organizations/7/members", {"email": "a@b.c", "role": "MEMBER"})
    ]


def test_organization_add_with_role(monkeypatch):
    requests = _record(monkeypatch, "post", {"user_id": 3, "role": "ADMIN"})
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "add", "a@b.c", "--role", "admin"])

    assert result.exit_code == 0, result.output
    assert requests == [
        ("/organizations/7/members", {"email": "a@b.c", "role": "ADMIN"})
    ]


def test_organization_add_by_github(monkeypatch):
    requests = _record(monkeypatch, "post", {"user_id": 3, "role": "MEMBER"})
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "add", "--github", "octocat"])

    assert result.exit_code == 0, result.output
    assert requests == [
        ("/organizations/7/members", {"github": "octocat", "role": "MEMBER"})
    ]


@pytest.mark.parametrize("who", [[], ["a@b.c", "--github", "octocat"]])
def test_organization_add_takes_an_email_or_a_github_username(monkeypatch, who):
    requests = _record(monkeypatch, "post")

    result = CliRunner().invoke(organization, ["7", "add", *who])

    assert result.exit_code == 2
    assert "Pass either EMAIL or --github USERNAME" in result.output
    assert requests == []


def test_organization_role(monkeypatch):
    requests = _record(monkeypatch, "patch")
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "role", "3", "owner"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7/members/3", {"role": "OWNER"})]


def test_organization_role_rejects_unknown_roles(monkeypatch):
    requests = _record(monkeypatch, "patch")

    result = CliRunner().invoke(organization, ["7", "role", "3", "BOSS"])

    assert result.exit_code != 0
    assert requests == []


def test_organization_remove(monkeypatch):
    requests = _record(monkeypatch, "delete")
    _printed(monkeypatch)

    result = CliRunner().invoke(organization, ["7", "remove", "3"])

    assert result.exit_code == 0, result.output
    assert requests == [("/organizations/7/members/3", None)]
