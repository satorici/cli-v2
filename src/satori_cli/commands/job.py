from typing import Optional

import rich_click as click

from ..api import client
from ..utils import options as opts
from ..utils.console import stdout
from ..utils.format import is_json_output
from ..utils.misc import list_jobs
from ..utils.wrappers import ExecutionListWrapper, JobWrapper
from ..utils.public_id import JOB_ID

@click.command("jobs")
@click.option("--public", "visibility", flag_value="PUBLIC")
@opts.json_opt
@opts.pagination_opts
def jobs(page: int, quantity: int, visibility: Optional[str], **kwargs):
    return list_jobs(page, quantity, None, visibility)


@click.command()
@click.argument("job-id", type=JOB_ID)
@opts.json_opt
def job(job_id: str, **kwargs):
    res = client.get(f"/jobs/{job_id}")
    if is_json_output():
        executions = client.get(
            "/executions", params={"job_id": job_id, "quantity": 5}
        ).json()["items"]
        stdout.print_json(data={**res.json(), "executions": executions})
        return
    stdout.print(JobWrapper(res.json()))
    res = client.get("/executions", params={"job_id": job_id, "quantity": 5})
    stdout.print("[b]Last 5 executions[/b]")
    stdout.print(ExecutionListWrapper(res.json()["items"]))
