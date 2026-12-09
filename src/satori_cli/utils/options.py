import logging
from collections import defaultdict
from pathlib import Path

import click
from rich.logging import RichHandler

from ..api import client
from ..config import config
from ..models import Playbook
from .console import stderr
from .repo import is_github_repo


def configure_logging(debug: bool) -> None:
    if not debug:
        return
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    if not root.handlers:
        root.addHandler(
            RichHandler(
                console=stderr,
                show_path=False,
                markup=True,
                show_time=False,
            )
        )
    logging.getLogger("runner").setLevel(logging.DEBUG)


def _input_callback(ctx, name, inputs: tuple[str]):
    if inputs:
        parameters = defaultdict(list)

        for input in inputs:
            if "=" not in input:
                raise click.BadParameter(
                    f"invalid format '{input}', expected KEY=VALUE"
                )

            k, v = input.split("=", 1)

            parameters[k].extend(v.splitlines() if v else [""])

        return dict(parameters)


def _split_callback(ctx, name, splits: tuple[str]):
    if splits:
        result = {}

        for split in splits:
            if "=" not in split:
                raise click.BadParameter(
                    f"invalid format '{split}', expected KEY=DELIMITER"
                )

            k, v = split.split("=", 1)
            result[k] = v

        return result


def _data_file_callback(ctx, name, data_files: tuple[str]):
    if data_files:
        for data_file in data_files:
            if "=" not in data_file:
                raise click.BadParameter(
                    f"invalid format '{data_file}', expected KEY=PATH"
                )
        return data_files


def apply_splits(
    parameters: dict[str, list[str]] | None,
    splits: dict[str, str] | None,
) -> dict[str, list[str]] | None:
    if not parameters or not splits:
        return parameters

    result = dict(parameters)

    for key, delimiter in splits.items():
        if key not in result:
            continue

        values = []
        for value in result[key]:
            values.extend(part for part in value.split(delimiter) if part)

        result[key] = values

    return result


def apply_data_files(
    parameters: dict[str, list[str]] | None,
    data_files: tuple[str] | None,
) -> dict[str, list[str]] | None:
    if not data_files:
        return parameters

    result: dict[str, list[str]] = (
        {k: list(v) for k, v in parameters.items()} if parameters else {}
    )

    for data_file in data_files:
        if "=" not in data_file:
            raise click.BadParameter(f"invalid format '{data_file}', expected KEY=PATH")

        key, path_str = data_file.split("=", 1)
        path = Path(path_str)

        if not path.is_file():
            raise click.BadParameter(f"file not found: {path_str}")

        lines = [
            line.rstrip("\r")
            for line in path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        result.setdefault(key, []).extend(lines)

    return result


def _env_callback(ctx, name, envs):
    if envs:
        return {k: v for k, v in envs}


def _json_callback(ctx, name, json_):
    config["json"] = json_
    if json_:
        config["format"] = "json"
    return json_


def _format_callback(ctx, name, value):
    if value:
        config["format"] = value
    return value


def organization_label(org: dict) -> str:
    """An organization's name, `Personal (owner)` for a personal account"""
    if not org.get("personal"):
        return org.get("name") or ""
    owner = (org.get("owner") or {}).get("name")
    return f"Personal ({owner})" if owner else "Personal"


def resolve_organization(value: str) -> int:
    """The ID of the organization VALUE, an ID or the name of one of yours"""
    if value.isdigit():
        return int(value)

    # names are not unique, so a name must match exactly one of your organizations;
    # listed on your own account, not scoped to a saved organization. Personal
    # accounts are all named Personal: they go by ID.
    config["organization"] = None
    matches = [
        org
        for org in client.get("/organizations").json()
        if not org.get("personal")
        and (org.get("name") or "").casefold() == value.casefold()
    ]
    if not matches:
        raise click.BadParameter(f"no organization named '{value}'")
    if len(matches) > 1:
        ids = ", ".join(str(org["id"]) for org in matches)
        raise click.BadParameter(
            f"'{value}' matches several organizations ({ids}), use the ID"
        )
    return matches[0]["id"]


def _org_callback(ctx, name, value: str | None):
    if value is not None:
        config["organization"] = resolve_organization(value)


def _playbook_callback(ctx, name, value):
    if value:
        return Playbook(value)


input_opt = click.option(
    "--data", "-d", "input", multiple=True, callback=_input_callback
)
split_opt = click.option("--split", "split", multiple=True, callback=_split_callback)
data_file_opt = click.option(
    "--data-file",
    "-df",
    "data_file",
    multiple=True,
    callback=_data_file_callback,
)
env_opt = click.option(
    "--env", "-e", type=(str, str), multiple=True, callback=_env_callback
)
region_filter_opt = click.option("--region-filter", "-r", multiple=True)
sync_opt = click.option("--sync", "-s", is_flag=True, default=False)
profile_opt = click.option("--profile", default="default")
debug_opt = click.option(
    "--debug", is_flag=True, default=False, help="Enable debug logging"
)
cpu_opt = click.option("--cpu", type=int)
memory_opt = click.option("--memory", type=int)
image_opt = click.option("--image")
os_opt = click.option(
    "--os",
    "os_",
    type=click.Choice(["linux", "windows"], case_sensitive=False),
    help="Operating system of the execution container",
)
timeout_opt = click.option("--timeout", type=int, help="Execution timeout in seconds")
json_opt = click.option(
    "--json", "json_", is_flag=True, default=False, callback=_json_callback
)
format_opt = click.option(
    "--format",
    type=click.Choice(["json", "md"], case_sensitive=False),
    default=None,
    callback=_format_callback,
)


def output_format_opts(fn):
    fn = format_opt(fn)
    fn = json_opt(fn)
    return fn


page_opt = click.option("--page", default=1, type=int)
def quantity_opt(default: int = 10):
    return click.option("--quantity", "-q", "--limit", "-l", default=default, type=int)


def pagination_opts(fn=None, *, default: int = 10):
    def decorate(f):
        f = quantity_opt(default)(f)
        return page_opt(f)

    return decorate if fn is None else decorate(fn)


playbook_opt = click.option("--playbook", "-p", callback=_playbook_callback)
visibility_opt = click.option(
    "--visibility",
    type=click.Choice(["PUBLIC", "PRIVATE", "UNLISTED"], case_sensitive=False),
)


def _saved_repo_callback(ctx, param, value: str | None):
    if value is not None and not is_github_repo(value.strip().strip("/")):
        raise click.BadParameter(
            "must be owner/repo, wildcards can't have saved values"
        )
    return value and value.strip().strip("/")


saved_repo_opt = click.option(
    "--repo",
    "repository",
    callback=_saved_repo_callback,
    help="Values for this owner/repo only, over yours",
)


def add_org_option(group: click.Group) -> None:
    """Add `--org ID` to every subcommand of GROUP, so it goes at the end of a command"""
    for command in group.commands.values():
        if not any(param.name == "org" for param in command.params):
            command.params.append(
                click.Option(
                    ["--org"],
                    expose_value=False,
                    is_eager=True,
                    callback=_org_callback,
                    help="Organization ID or name to act on",
                )
            )
        if isinstance(command, click.Group):
            add_org_option(command)
