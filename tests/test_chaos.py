import os
import sys

import pytest

os.environ.setdefault("HARBOR_DB", "/tmp/harbor_test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chaos  # noqa: E402


@pytest.mark.parametrize("part", chaos.PARTS)
def test_harbor_survives_losing(part):
    assert chaos.experiment(part), f"Harbor did not survive losing {part}"


def test_dead_audit_db_still_gives_referral():
    results, _ = chaos.run_round("audit_db")
    crisis = results[0]
    assert crisis["status"] == 200
    assert crisis["body"]["referral_issued"] is True
    assert crisis["body"]["audit_logged"] is False
