from typing import Optional

import rich_click as click

from ..api import client
from ..utils import options as opts
from ..utils.console import stdout
from ..utils.format import is_json_output
from ..utils.groups import IdGroup
from ..utils.misc import list_jobs
from ..utils.wrappers import JobWrapper
from ..utils.public_id import JOB_ID


def _print_status(monitor_id: str, status: str, message: str) -> None:
    if is_json_output():
        stdout.print_json(data={"id": monitor_id, "status": status})
    else:
        stdout.print(message)


@click.command("monitors")
@click.option("--public", "visibility", flag_value="PUBLIC")
@opts.json_opt
@opts.pagination_opts
def list_monitors(page: int, quantity: int, visibility: Optional[str], **kwargs):
    return list_jobs(page, quantity, "MONITOR", visibility)


@click.group(cls=IdGroup, id_type=JOB_ID, invoke_without_command=True)
@opts.json_opt
@click.pass_context
def monitor(ctx, **kwargs):
    if ctx.invoked_subcommand is None:
        if ctx.obj is None:
            raise click.UsageError("Missing argument 'MONITOR-ID'.")
        res = client.get(f"/jobs/{ctx.obj}")
        stdout.print(JobWrapper(res.json()))


@monitor.command(name="visibility")
@click.argument(
    "value", type=click.Choice(["PUBLIC", "PRIVATE", "UNLISTED"], case_sensitive=False)
)
@click.pass_obj
def monitor_visibility(monitor_id: str, value: str):
    client.patch(f"/jobs/{monitor_id}", json={"visibility": value.upper()})
    stdout.print(f"Monitor visibility set to {value.upper()}")


@monitor.command(name="start")
@opts.json_opt
@click.pass_obj
def monitor_start(monitor_id: str, **kwargs):
    client.patch(f"/jobs/monitors/{monitor_id}", json={"status": "RUNNING"})
    _print_status(monitor_id, "RUNNING", "Monitor started")


@monitor.command(name="pause")
@opts.json_opt
@click.pass_obj
def monitor_pause(monitor_id: str, **kwargs):
    client.patch(f"/jobs/monitors/{monitor_id}", json={"status": "PAUSED"})
    _print_status(monitor_id, "PAUSED", "Monitor paused")


@monitor.command(name="cancel")
@opts.json_opt
@click.pass_obj
def monitor_cancel(monitor_id: str, **kwargs):
    client.patch(f"/jobs/monitors/{monitor_id}", json={"status": "CANCELED"})
    _print_status(monitor_id, "CANCELED", "Monitor canceled")


# `stop` is an alias of `cancel`
monitor.add_command(monitor_cancel, name="stop")


@monitor.command(name="clean")
@click.pass_obj
def monitor_clean(monitor_id: str):
    execution_ids: list[str] = []
    page = 1

    while True:
        res = client.get(
            "/executions",
            params={"job_id": monitor_id, "quantity": 100, "page": page},
        )
        data = res.json()
        items = data["items"]

        if not items:
            break

        execution_ids.extend(item["id"] for item in items)

        if len(execution_ids) >= data["total"]:
            break

        page += 1

    if execution_ids:
        client.post("/executions/delete", json=execution_ids)

    stdout.print(f"Deleted {len(execution_ids)} reports")


@monitor.command(name="delete")
@opts.json_opt
@click.pass_obj
def monitor_delete(monitor_id: str, **kwargs):
    client.delete(f"/jobs/{monitor_id}")
    _print_status(monitor_id, "DELETED", "Monitor deleted")
