import json
import pytest
from botocore.exceptions import ClientError
from common.repo import Repo, utc_now
from conftest import api_event, load_handler

def test_stale_read_race_has_exactly_one_winner(aws):
    reg = json.loads(load_handler("register")(api_event("POST", "/api/register", {"name": "Ada Lovelace", "email": "ada@example.com"}), None)["body"])
    repo = Repo()
    stale_a = repo.attendee_by_reg(reg["reg_id"])
    stale_b = repo.attendee_by_reg(reg["reg_id"])
    assert "checked_in_at" not in stale_a and "checked_in_at" not in stale_b
    repo.checkin(stale_a, "scannerA", "North", "req-A", utc_now())
    with pytest.raises(ClientError) as exc:
        repo.checkin(stale_b, "scannerB", "South", "req-B", utc_now())
    reasons = [r.get("Code") for r in exc.value.response["CancellationReasons"]]
    assert "ConditionalCheckFailed" in reasons
    assert repo.stats()["checked_in"] == 1
    assert repo.request("req-B") is None
