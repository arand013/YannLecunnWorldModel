import json
import logging

import pytest

from cti.config import CTIConfig
from cti.logging import JsonFormatter, configure_logging


def test_config_has_safe_defaults():
    config = CTIConfig.from_env({})

    assert str(config.database_path) == "results/cti.sqlite3"
    assert config.stale_after_seconds == 300
    assert config.log_level == "INFO"


def test_config_reads_environment_values():
    config = CTIConfig.from_env({
        "CTI_DATABASE_PATH": "/tmp/cti-test.sqlite3",
        "CTI_STALE_AFTER_SECONDS": "45",
        "CTI_LOG_LEVEL": "debug",
    })

    assert str(config.database_path) == "/tmp/cti-test.sqlite3"
    assert config.stale_after_seconds == 45
    assert config.log_level == "DEBUG"


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "invalid"])
def test_config_rejects_invalid_staleness_threshold(value):
    with pytest.raises(ValueError, match="positive number"):
        CTIConfig.from_env({"CTI_STALE_AFTER_SECONDS": value})


def test_config_rejects_unknown_log_level():
    with pytest.raises(ValueError, match="logging level"):
        CTIConfig.from_env({"CTI_LOG_LEVEL": "VERBOSE"})


def test_json_formatter_emits_only_whitelisted_context():
    record = logging.LogRecord("cti.test", logging.INFO, "", 1, "loaded", (), None)
    record.source_id = "fixture"
    record.secret = "must not be logged"

    payload = json.loads(JsonFormatter().format(record))

    assert payload["message"] == "loaded"
    assert payload["source_id"] == "fixture"
    assert "secret" not in payload


def test_configure_logging_rejects_invalid_level():
    with pytest.raises(ValueError, match="standard logging level"):
        configure_logging("LOUD")