from typing import Optional

import rich_click as click

from ..api import client
from ..exceptions import SatoriError
from ..models import Playbook
from ..utils import options as opts
from ..utils.arguments import Source, _SourceParam
from ..utils.console import stdout, wait_job_until_finished
from ..utils.format import is_json_output
from ..utils.misc import list_jobs, remove_none_values
from ..utils.repo import is_wildcard_repo, normalize_repo_target
from ..utils.wrappers import JobWrapper
from ..utils.public_id import is_public_id


def _print_status(scan_id: str, status: str, message: str) -> None:
    if is_json_output():
        stdout.print_json(data={"id": scan_id, "status": status})
    else:
        stdout.print(message)


def _require_scan_id(scan_id: Optional[str]) -> str:
    if scan_id is None:
        raise click.UsageError("Missing argument 'SCAN-ID'.")
    return scan_id


class ScanGroup(click.Group):
    def parse_args(self, ctx, args):
        # `scan ID`, `scan ID status` and `scan ID --json` manage a scan; anything else
        # creates one (an ID would otherwise become the `ID/*` wildcard). A bare owner
        # that looks like an ID (21 letters and digits) needs the explicit `owner/*`
        if args and is_public_id(args[0]) and (
            len(args) == 1 or args[1] in self.commands or args[1].startswith("-")
        ):
            ctx.obj = args.pop(0)
        return super().parse_args(ctx, args)

    def resolve_command(self, ctx, args):
        if ctx.obj is None and args:
            # Do not treat manage subcommands as repository create targets
            if args[0] in self.commands and args[0] != "create":
                return super().resolve_command(ctx, args)
            return "create", self.commands["create"], args
        return super().resolve_command(ctx, args)

    def list_commands(self, ctx):
        return [name for name in super().list_commands(ctx) if name != "create"]


@click.command("scans")
@click.option("--public", "visibility", flag_value="PUBLIC")
@opts.json_opt
@opts.pagination_opts
def list_scans(page: int, quantity: int, visibility: Optional[str], **kwargs):
    return list_jobs(page, quantity, "SCAN", visibility)


@click.group(cls=ScanGroup, invoke_without_command=True)
@opts.json_opt
@click.pass_context
def scan(ctx, **kwargs):
    """Start a repository scan or manage an existing scan.

    Create: scan REPOSITORY [SOURCE] [OPTIONS]
            scan REPOSITORY --playbook SOURCE [OPTIONS]

    When SOURCE / --playbook is omitted, the API uses the repository root
    .satori.yml.

    REPOSITORY may be owner/* (or owner) to scan the HEAD of every repository
    of owner in one job, each with its own root .satori.yml unless a playbook
    is given.

    Manage: scan SCAN_ID [status|pause|resume|stop|clean|delete]
    """
    if ctx.invoked_subcommand is None and ctx.obj is not None:
        res = client.get(f"/jobs/{ctx.obj}")
        stdout.print(JobWrapper(res.json()))


@scan.command(name="create", hidden=True)
@click.argument("repository")
@click.argument("source", type=_SourceParam(), required=False)
@opts.playbook_opt
@click.option("-q", "--quantity", type=int)
@opts.region_filter_opt
@opts.sync_opt
@opts.input_opt
@opts.split_opt
@opts.data_file_opt
@opts.env_opt
@opts.memory_opt
@opts.cpu_opt
@opts.image_opt
@opts.os_opt
@opts.timeout_opt
@opts.json_opt
@opts.visibility_opt
def scan_create(
    repository: str,
    source: Optional[Source],
    playbook: Optional[Playbook],
    sync: bool,
    region_filter: tuple[str],
    quantity: Optional[int],
    input: Optional[dict[str, list[str]]],
    split: Optional[dict[str, str]],
    data_file: Optional[tuple[str]],
    env: Optional[dict[str, str]],
    cpu: Optional[int],
    memory: Optional[int],
    image: Optional[str],
    os_: str | None,
    timeout: int | None,
    visibility: Optional[str],
    **kwargs,
):
    if source and source.type == "DIR":
        raise SatoriError("Directory sources are not compatible with scan")

    repository = normalize_repo_target(repository)
    if is_wildcard_repo(repository) and quantity is not None and quantity > 1:
        raise click.UsageError(
            "Wildcard scans run each repository's HEAD only; --quantity must be 1"
        )

    input = opts.apply_splits(input, split)
    input = opts.apply_data_files(input, data_file)

    container_settings = {}

    local_playbook = playbook or (source.playbook if source else None)
    if local_playbook:
        input = local_playbook.get_inputs_from_env(input)
        container_settings = remove_none_values(local_playbook.container_settings)

        if timeout is None:
            timeout = local_playbook.execution_timeout

    container_settings.update(
        remove_none_values(
            {
                "cpu": cpu,
                "memory": memory,
                "image": image,
                "os": os_.lower() if os_ else None,
                "environment_variables": env,
            }
        )
    )

    if playbook:
        playbook_data = playbook.playbook_data()
    elif source:
        playbook_data = source.playbook_data()
    else:
        playbook_data = None

    body = {
        "parameters": input,
        "regions": list(region_filter),
        "repository_data": {"repository": repository},
        "criteria": {"quantity": quantity},
        "container_settings": remove_none_values(container_settings),
        "visibility": visibility or "PRIVATE",
        "execution_timeout": timeout,
    }
    if playbook_data is not None:
        body["playbook_source"] = playbook_data

    res = client.post("/jobs/scans", json=body)
    scan_job = res.json()

    stdout.print(JobWrapper(scan_job))

    if sync:
        wait_job_until_finished(scan_job["id"])


@scan.command(name="status")
@opts.json_opt
@click.pass_obj
def scan_status(scan_id: Optional[str], **kwargs):
    scan_id = _require_scan_id(scan_id)
    res = client.get(f"/jobs/{scan_id}")
    stdout.print(JobWrapper(res.json()))


@scan.command(name="pause")
@opts.json_opt
@click.pass_obj
def scan_pause(scan_id: str | None, **kwargs):
    """Pause a RUNNING scan: no new executions until it is resumed."""
    scan_id = _require_scan_id(scan_id)
    client.patch(f"/jobs/scans/{scan_id}", json={"status": "PAUSED"})
    _print_status(scan_id, "PAUSED", "Scan paused")


@scan.command(name="resume")
@opts.json_opt
@click.pass_obj
def scan_resume(scan_id: str | None, **kwargs):
    """Resume a PAUSED scan."""
    scan_id = _require_scan_id(scan_id)
    client.patch(f"/jobs/scans/{scan_id}", json={"status": "RUNNING"})
    _print_status(scan_id, "RUNNING", "Scan resumed")


@scan.command(name="stop")
@opts.json_opt
@click.pass_obj
def scan_stop(scan_id: Optional[str], **kwargs):
    scan_id = _require_scan_id(scan_id)
    client.patch(f"/jobs/scans/{scan_id}", json={"status": "CANCELED"})
    _print_status(scan_id, "CANCELED", "Scan stopped")


@scan.command(name="clean")
@click.pass_obj
def scan_clean(scan_id: Optional[str]):
    scan_id = _require_scan_id(scan_id)
    execution_ids: list[str] = []
    page = 1

    while True:
        res = client.get(
            "/executions",
            params={"job_id": scan_id, "quantity": 100, "page": page},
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


@scan.command(name="delete")
@opts.json_opt
@click.pass_obj
def scan_delete(scan_id: Optional[str], **kwargs):
    scan_id = _require_scan_id(scan_id)
    client.delete(f"/jobs/{scan_id}")
    _print_status(scan_id, "DELETED", "Scan deleted")
