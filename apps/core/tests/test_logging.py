import json
import logging

from apps.core.logging import JsonFormatter


def test_json_formatter_includes_extra_fields_but_not_record_internals():
    logger = logging.getLogger("t")
    record = logger.makeRecord(
        "t",
        logging.INFO,
        __file__,
        1,
        "search",
        (),
        None,
        extra={"layer": "L3", "cache_hit": False},
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "search"
    assert payload["layer"] == "L3" and payload["cache_hit"] is False
    assert "lineno" not in payload and "args" not in payload
