import pytest

from satori_cli.config import config


@pytest.fixture(autouse=True)
def _reset_output_format():
    """--json sets the output format on the process-wide config; a real command is one
    process, so only the tests have to undo it"""
    yield
    # get_all() merges in place, so the flag also lands in the "default" profile
    for values in (config._current_config, config._config.get("default", {})):
        for key in ("json", "format"):
            values.pop(key, None)
