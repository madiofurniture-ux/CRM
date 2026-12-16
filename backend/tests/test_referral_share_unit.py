"""Unit checks for referral_share.summary (review fixes on PR #165)."""
import referral_share as rs


def test_with_gst_payout_keeps_its_own_amount_and_base():
    sale = {"value": 118000, "tax_total": 18000, "paid_amount": 0}
    payout = {"commission_amount": 3540, "base_amount": 118000, "status": "Earned"}
    view = rs.summary(sale, 3, payout)
    assert view["share"] == 3540
    assert view["base"] == 118000
    assert view["base_kind"] == "with_gst"


def test_before_gst_share_is_worked_on_value_less_tax():
    sale = {"value": 118000, "tax_total": 18000, "paid_amount": 0}
    payout = {"commission_amount": 10000, "base_kind": rs.BASE_BEFORE_GST, "status": "Earned"}
    view = rs.summary(sale, 10, payout)
    assert view["share"] == 10000
    assert view["base"] == 100000
    assert view["base_kind"] == rs.BASE_BEFORE_GST
