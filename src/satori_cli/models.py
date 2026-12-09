import os
import re
import tarfile
import time
from collections.abc import Collection
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Any, Literal, Optional, TypedDict, Union

import httpx2
import yaml
from repro_zipfile import ReproducibleZipFile as ZipFile

from satori_cli.constants import SATORI_HOME

from .api import client
from .exceptions import SatoriError
from .utils.bundler import make_bundle

VARIABLE_REGEX = re.compile(r"\${{([\w-]+)}}")


class ContainerSettings(TypedDict):
    image: Union[str, None]
    memory: Union[int, None]
    cpu: Union[int, None]
    storage: Union[int, None]


Inputs = dict[str, list[str]]


def flatten_dict(d: dict[str, Any], parent_key="") -> dict[str, Any]:
    flat_dict = {}

    for k, v in d.items():
        new_key = f"{parent_key}.{k}" if parent_key else k

        if isinstance(v, dict):
            flat_dict.update(flatten_dict(v, new_key))
        else:
            flat_dict[new_key] = v

    return flat_dict


class BundleCache:
    CACHE_DIR = SATORI_HOME / "bundle_cache"
    VALID_TIME = 24 * 60 * 60

    @classmethod
    def get_bundle_id(cls, bundle_sha256: str):
        cls.CACHE_DIR.mkdir(exist_ok=True)

        cutoff_time = time.time() - cls.VALID_TIME

        for file_path in cls.CACHE_DIR.iterdir():
            if file_path.is_file() and file_path.stat().st_mtime < cutoff_time:
                file_path.unlink()

        try:
            return (cls.CACHE_DIR / bundle_sha256).read_text()
        except FileNotFoundError:
            return

    @classmethod
    def set_bundle_id(cls, bundle_sha256: str, bundle_id: str):
        cls.CACHE_DIR.mkdir(exist_ok=True)

        with (cls.CACHE_DIR / bundle_sha256).open("w") as f:
            f.write(bundle_id)


class Playbook:
    def __init__(self, arg: str):
        self._arg = arg

        if "://" not in arg:
            self.type = "FILE"

            try:
                with open(arg) as f:
                    self._obj: dict = yaml.safe_load(f)
            except (yaml.YAMLError, UnicodeDecodeError):
                raise SatoriError(f"Could not parse playbook '{arg}': invalid format")

            if not isinstance(self._obj, dict):
                raise SatoriError(f"Playbook '{arg}' is empty or invalid")

            self._flat = flatten_dict(self._obj)
        else:
            self.type = "URL"

    @property
    def variables(self) -> set[str]:
        if self.type == "URL":
            return set()

        names: set[str] = set()

        def is_cmd_group(value):
            if isinstance(value, list) and len(value) > 0:
                if all(
                    isinstance(i, str) and not i.startswith(("file://", "satori://"))
                    for i in value
                ):
                    return True

        for key, value in self._flat.items():
            if is_cmd_group(value):
                names.update(VARIABLE_REGEX.findall("\n".join(value)))

        return names

    @property
    def container_settings(self) -> ContainerSettings:
        settings = self._obj.get("settings", {}) if self.type == "FILE" else {}

        # Only image is sent from YAML; cpu/memory/storage are applied server-side
        # for PRO and ENTERPRISE tenants so COMMUNITY playbooks with settings.cpu
        # do not trip the API gate.
        return {
            "cpu": None,
            "memory": None,
            "image": settings.get("image"),
            "storage": None,
        }

    @property
    def execution_timeout(self) -> Optional[int]:
        """Returns ``settings.timeout`` (in seconds) or None if not set."""

        if self.type != "FILE":
            return None

        settings = self._obj.get("settings", {})

        if not isinstance(settings, dict):
            return None

        if (timeout := settings.get("timeout")) is None:
            return None

        try:
            return int(timeout)
        except (TypeError, ValueError):
            raise SatoriError(f"Invalid settings.timeout value: {timeout!r}")

    @property
    def monitor_expression(self) -> Optional[str]:
        """Returns the schedule expression for a monitor playbook.

        Reads ``settings.rate``/``settings.cron`` (wrapping them in
        ``rate(...)``/``cron(...)``) or an already-formatted ``settings.monitor``
        expression. Cron is 5-field standard cron in UTC (AWS 6-field syntax is
        rejected by the API). Returns ``None`` for non-monitor playbooks.
        """

        if self.type != "FILE":
            return None

        settings = self._obj.get("settings", {})

        if not isinstance(settings, dict):
            return None

        if monitor := settings.get("monitor"):
            return str(monitor)

        if rate := settings.get("rate"):
            return f"rate({rate})"

        if cron := settings.get("cron"):
            return f"cron({cron})"

        return None

    def playbook_data(self, drop_inputs: Collection[str] = ()):
        """``drop_inputs``: top-level inputs the job passes as parameters, see
        ``bundler.drop_root_inputs``."""
        if self.type == "URL":
            return self._arg

        bundle = make_bundle(self._arg, drop_inputs)
        bundle_sha256 = sha256(bundle).hexdigest()

        if not (bundle_id := BundleCache.get_bundle_id(bundle_sha256)):
            res = client.post("/bundles", files={"bundle": bundle})
            bundle_id = res.text
            BundleCache.set_bundle_id(bundle_sha256, bundle_id)

        return f"bundle://{bundle_id}"

    def get_inputs_from_env(self, inputs: Optional[Inputs] = None) -> Optional[Inputs]:
        """Gets playbook variables values from environment variables

        Args:
            inputs: Merge with given inputs

        Returns:
            None: If no variables are found
        """

        env_params = {k: [v] for k, v in os.environ.items() if k in self.variables}

        if inputs and env_params | inputs:
            return env_params | inputs

        if env_params:
            return env_params


class Source:
    type: Literal["URL", "FILE", "DIR", "SCRIPT", "REPO"]
    playbook: Optional[Playbook] = None

    def __init__(self, arg: str):
        self._arg = arg
        path = Path(arg)

        if "://" in arg:
            self.type = "URL"
            self.playbook = Playbook(arg)
        elif path.is_file() and path.name.endswith((".yml", ".yaml")):
            self.type = "FILE"
            self.playbook = Playbook(arg)
        elif path.is_file() and path.name.endswith(".sh"):
            self.type = "SCRIPT"
        elif path.is_dir():
            self.type = "DIR"
            playbook_path = path / ".satori.yml"

            if playbook_path.is_file():
                self.playbook = Playbook(str(playbook_path))
        else:
            raise SatoriError("Source not supported")

    @classmethod
    def as_repo(cls, arg: str) -> "Source":
        source = cls.__new__(cls)
        source._arg = arg
        source.type = "REPO"
        source.playbook = None
        return source

    def upload_files(self, data: dict):
        if self.type == "SCRIPT":
            with SpooledTemporaryFile() as f:
                with tarfile.open(fileobj=f, mode="w:gz") as tf:
                    tf.add(self._arg, Path(self._arg).name)

                f.seek(0)
                res = httpx2.post(data["url"], data=data["fields"], files={"file": f})
                res.raise_for_status()

            return

        ignore_file = Path(self._arg, ".satorignore")

        if ignore_file.is_file():
            ignore_list = tuple(i for i in ignore_file.read_text().splitlines() if i)
        else:
            ignore_list = None

        def tar_filter(info: tarfile.TarInfo):
            if ignore_list and info.path != ".":
                if info.path.removeprefix("./").startswith(ignore_list):
                    return None

            return info

        with SpooledTemporaryFile() as f:
            with tarfile.open(fileobj=f, mode="w:gz") as tf:
                tf.add(self._arg, ".", filter=tar_filter)

            f.seek(0)
            res = httpx2.post(data["url"], data=data["fields"], files={"file": f})
            res.raise_for_status()

    def playbook_data(self, drop_inputs: Collection[str] = ()):
        if self.type == "URL":
            return self._arg
        elif self.type == "SCRIPT":
            obj = BytesIO()

            with ZipFile(obj, "x") as zf:
                zf.writestr(".satori.yml", f"{{ cmd: [ sh {Path(self._arg).name} ] }}")

            bundle_sha256 = sha256(obj.getvalue()).hexdigest()

            if not (bundle_id := BundleCache.get_bundle_id(bundle_sha256)):
                res = client.post("/bundles", files={"bundle": obj.getvalue()})
                bundle_id = res.text
                BundleCache.set_bundle_id(bundle_sha256, bundle_id)

            return f"bundle://{bundle_id}"
        elif self.playbook:
            return self.playbook.playbook_data(drop_inputs)
        else:
            raise SatoriError("No playbook provided")
