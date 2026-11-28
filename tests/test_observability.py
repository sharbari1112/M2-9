from __future__ import annotations

import json
import logging

from mf_faq.observability import configure_logging, log_event


def test_log_event_drops_blocked_and_pii_fields(caplog):
    configure_logging(level=logging.INFO)
    with caplog.at_level(logging.INFO, logger="mf_faq"):
        log_event(
            "unit_test",
            intent="factual_lookup",
            raw_query="My PAN is ABCDE1234F",
            query="secret should not appear",
            scheme_id="hdfc-mid-cap-fund-direct-growth",
            note="safe metadata",
        )

    assert caplog.records
    payload = json.loads(caplog.records[-1].message)
    assert payload["event"] == "unit_test"
    assert payload["intent"] == "factual_lookup"
    assert payload["scheme_id"] == "hdfc-mid-cap-fund-direct-growth"
    assert "raw_query" not in payload
    assert "query" not in payload
    assert "ABCDE1234F" not in caplog.records[-1].message
