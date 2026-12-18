"""Phone tabs on a Role (role.mobile_tabs): up to four menu page ids, cleaned, in the order picked."""
from models import RoleCreate


def test_mobile_tabs_are_cleaned_deduped_and_capped_at_four():
    r = RoleCreate(name="Sales", mobile_tabs=[" Leads ", "leads", "bad id!", "", "quotes", "store-walk", "dashboard", "inventory"])
    assert r.mobile_tabs == ["leads", "quotes", "store-walk", "dashboard"]


def test_mobile_tabs_default_empty_and_ignore_non_lists():
    assert RoleCreate(name="A").mobile_tabs == []
    assert RoleCreate(name="B", mobile_tabs="leads").mobile_tabs == []
