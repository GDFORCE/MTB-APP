"""Remote audit is switched off (owner, 2026-12-25): its addresses answer as if they did not exist."""
import pytest
from fastapi import HTTPException

import server  # noqa: F401  (loads the routes in the right order)
import remote_audit_routes as routes


@pytest.mark.parametrize("value, on", [(None, False), ("false", False), ("", False), ("true", True), ("1", True)])
def test_off_unless_the_setting_turns_it_on(monkeypatch, value, on):
    monkeypatch.delenv("REMOTE_AUDIT_ENABLED", raising=False)
    if value is not None:
        monkeypatch.setenv("REMOTE_AUDIT_ENABLED", value)
    if on:
        assert routes._switched_on() is None
    else:
        with pytest.raises(HTTPException) as refused:
            routes._switched_on()
        assert refused.value.status_code == 404


def test_every_address_asks_the_switch():
    assert routes.router.routes
    for route in routes.router.routes:
        assert routes._switched_on in [d.call for d in route.dependant.dependencies], route.path
