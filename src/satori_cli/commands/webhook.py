import sys
from urllib.parse import quote

import rich_click as click
from rich.table import Table

from ..api import client
from ..utils.console import stdout
from ..utils.format import is_json_output
from ..utils.options import json_opt


def _path(name: str, action: str = "") -> str:
    return f"/settings/webhooks/{quote(name, safe='')}{action}"


@click.group()
def webhook():
    """Webhooks, what a `to=webhook://NAME` notify rule sends a signed JSON event
    to: a URL, with the headers its receiver asks for. They belong to the account
    you act on, so an organization shares them. Header values and the signing
    secret are write-only."""


@webhook.command(name="list")
@json_opt
def list_webhooks(**kwargs):
    """List the saved webhooks"""
    items = client.get("/settings/webhooks").json()
    if is_json_output():
        stdout.print_json(data=items)
        return
    table = Table(show_header=True, header_style="bold")
    for column in ("Name", "URL", "Headers", "Wrap", "Findings", "Saved at"):
        table.add_column(column)
    for item in items:
        table.add_row(
            item["name"],
            item["url"],
            ", ".join(item["headers"]),
            item["wrap"] or "",
            "yes" if item["include_findings"] else "",
            item["created_at"],
        )
    stdout.print(table)


def _stdin_is_tty() -> bool:
    return sys.stdin.isatty()


def _read_headers(specs: tuple[str, ...]) -> dict[str, str]:
    """`Name: value` as given. A bare `Name` prompts for the value, so that it stays
    out of the shell history."""
    headers: dict[str, str] = {}
    for spec in specs:
        name, separator, value = spec.partition(":")
        name, value = name.strip(), value.strip()
        if not name:
            raise click.BadParameter(f"Invalid header: {spec!r}", param_hint="--header")
        if not separator:
            if not _stdin_is_tty():
                raise click.UsageError(
                    f"Give the {name} header as '{name}: VALUE', "
                    "there is no terminal to ask for its value"
                )
            value = click.prompt(f"{name} value", hide_input=True).strip()
        if not value:
            raise click.UsageError(f"The {name} header value must not be empty")
        headers[name] = value
    return headers


@webhook.command(name="add")
@click.argument("name")
@click.argument("url")
@click.option(
    "--header",
    "headers",
    multiple=True,
    metavar="'NAME: VALUE'",
    help=(
        "Header sent with every delivery, e.g. 'Authorization: Bearer KEY'. "
        "Repeatable. Give only NAME to be asked for the value."
    ),
)
@click.option(
    "--wrap",
    metavar="FIELD",
    help=(
        "Send {FIELD: <the event as a JSON string>} instead of the event, "
        "for a receiver that only takes one field."
    ),
)
@click.option(
    "--include",
    type=click.Choice(["findings"]),
    multiple=True,
    help="Add the findings to the execution.finished event.",
)
@json_opt
def add_webhook(
    name: str,
    url: str,
    headers: tuple[str, ...],
    wrap: str | None,
    include: tuple[str, ...],
    **kwargs,
):
    """Save the webhook NAME, or replace everything but its signing secret.

    The signing secret is printed once, when the webhook is created."""
    saved = client.put(
        _path(name),
        json={
            "url": url,
            "headers": _read_headers(headers),
            "wrap": wrap,
            "include_findings": "findings" in include,
        },
    ).json()
    if is_json_output():
        stdout.print_json(data=saved)
        return
    stdout.print(f"{name} saved")
    if saved.get("secret"):
        _print_secret(saved["secret"])


def _print_secret(secret: str):
    stdout.print(f"Signing secret: {secret}", markup=False, highlight=False)
    stdout.print("It is not shown again: `webhook rotate` makes a new one.")


@webhook.command(name="test")
@click.argument("name")
@json_opt
def test_webhook(name: str, **kwargs):
    """Send a webhook.test event to the webhook NAME and report the answer"""
    result = client.post(_path(name, "/test")).json()
    if is_json_output():
        stdout.print_json(data=result)
    elif result["delivered"]:
        stdout.print(f"{name} answered {result['status']}")
    elif result.get("status"):
        stdout.print(f"{name} answered {result['status']}, the event was not accepted")
    else:
        stdout.print(f"{name} was not reached: {result.get('error')}", markup=False)
    if not result["delivered"]:
        raise SystemExit(1)


@webhook.command(name="rotate")
@click.argument("name")
@json_opt
def rotate_webhook(name: str, **kwargs):
    """Replace the signing secret of the webhook NAME and print the new one"""
    result = client.post(_path(name, "/secret")).json()
    if is_json_output():
        stdout.print_json(data=result)
        return
    _print_secret(result["secret"])


@webhook.command(name="remove")
@click.argument("name")
@json_opt
def remove_webhook(name: str, **kwargs):
    """Delete the webhook NAME"""
    client.delete(_path(name))
    if is_json_output():
        stdout.print_json(data={"name": name, "deleted": True})
        return
    stdout.print(f"{name} deleted")
