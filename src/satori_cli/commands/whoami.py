import rich_click as click
from httpx2 import HTTPStatusError

from ..api import client
from ..config import config
from ..utils import options as opts
from ..utils.console import stdout
from ..utils.format import is_json_output


def _organization_label(organization) -> str:
    try:
        name = opts.organization_label(
            client.get(f"/organizations/{organization}").json()
        )
    except HTTPStatusError:
        return str(organization)
    return f"{name} ({organization})"


@click.command("whoami")
@opts.json_opt
def whoami(**kwargs):
    settings = client.get("/settings").json()
    configured = settings["github"]["token"]["configured"]
    pat_status = "configured" if configured else "not configured"
    profile = settings.get("profile") or {}
    if is_json_output():
        stdout.print_json(
            data={
                "profile": config.profile,
                "name": profile.get("name"),
                "email": profile.get("email"),
                "organization": config.get("organization"),
                "github_pat_configured": bool(configured),
            }
        )
        return
    stdout.print(f"Profile: {config.profile}")
    if name := profile.get("name"):
        stdout.print(f"Name: {name}")
    if email := profile.get("email"):
        stdout.print(f"Email: {email}")
    if organization := config.get("organization"):
        stdout.print(f"Organization: {_organization_label(organization)}")
    stdout.print(f"GitHub PAT: {pat_status}")
