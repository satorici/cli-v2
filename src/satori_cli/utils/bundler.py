from collections.abc import Collection, Generator
from io import BytesIO
from pathlib import Path
from typing import Union

import yaml
from repro_zipfile import ReproducibleZipFile as ZipFile


def dump_file_uris(playbook_obj: dict) -> Generator[str, None, None]:
    for value in playbook_obj.values():
        if isinstance(value, dict):
            yield from dump_file_uris(value)
        elif isinstance(value, list):
            if len(value) == 1 and isinstance(value[0], list):
                yield from (
                    i["file"]
                    for i in value[0]
                    if isinstance(i, dict)
                    and isinstance(i.get("file"), str)
                    and i["file"].startswith("file://")
                )
            elif all(
                isinstance(i, str) and i.startswith(("file://", "satori://"))
                for i in value
            ):
                yield from (i for i in value if i.startswith("file://"))


def is_input_node(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) > 0
        and all(isinstance(i, list) for i in value)
    )


def drop_root_inputs(playbook_raw: bytes, names: Collection[str]) -> bytes:
    """The playbook without its top-level input definitions named ``names``.

    The server resolves a variable from the closest definition, so an input defined at the
    root of the playbook wins over a job parameter of the same name (in an imported playbook
    the parameter wins). Dropping the root definition lets the parameter replace it; the
    YAML is only rewritten when something is dropped.
    """
    playbook_obj = yaml.safe_load(playbook_raw)
    if not isinstance(playbook_obj, dict):
        return playbook_raw
    drop = [k for k in names if is_input_node(playbook_obj.get(k))]
    if not drop:
        return playbook_raw
    for key in drop:
        del playbook_obj[key]
    return yaml.safe_dump(playbook_obj, sort_keys=False, allow_unicode=True).encode()


def make_bundle(
    playbook_path: Union[str, Path], drop_inputs: Collection[str] = ()
) -> bytes:
    """Zip the playbook (as ``.satori.yml``) with the files it references.

    ``drop_inputs``: top-level inputs to remove, see ``drop_root_inputs``.
    """
    with open(playbook_path, "rb") as f:
        playbook_raw = f.read()
        playbook_obj = yaml.safe_load(playbook_raw)

    if drop_inputs:
        playbook_raw = drop_root_inputs(playbook_raw, drop_inputs)

    playbook_dir = Path(playbook_path).parent
    # Imported playbooks may import other files too; follow them
    pending = [playbook_obj]

    with BytesIO() as obj:
        with ZipFile(obj, "x") as zf:
            zf.writestr(".satori.yml", playbook_raw)

            while pending:
                current = pending.pop()

                if not isinstance(current, dict):
                    continue

                for path in dump_file_uris(current):
                    path = path[7:]

                    if path in zf.namelist():
                        continue

                    zf.write(playbook_dir / path, path)

                    if path.endswith((".yml", ".yaml")):
                        try:
                            pending.append(
                                yaml.safe_load((playbook_dir / path).read_bytes())
                            )
                        except yaml.YAMLError:
                            pass

        return obj.getvalue()
