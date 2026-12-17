"""Division packs (flow_packs.py, docs/FLOWS.md "Division packs"): each MADIO division gets ready flows, added
switched off and limited to that division, never twice, and a flow on a stage the company no longer has is left out."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import flow_packs as fp  # noqa: E402
import flows as fl  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "other-co", "name": "Other Admin", "role": "admin", "username": "other"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["flow_packs_test"])
    yield


def run(c):
    return asyncio.run(c)


def test_every_pack_flow_is_valid_off_and_limited_to_its_division():
    stages = {e: tenancy.default_workflow(e) for e in ("lead", "quote", "sale")}
    for pid, pack in fp.PACKS.items():
        flows, skipped = fp.flows_for(pid, stages)
        assert skipped == [] and len(flows) == len(pack["flows"])
        for f in flows:
            v = fl.validate_flow(f, stages[f["entity"]])
            assert v["active"] is False
            assert v["conditions"] == [{"field": "division", "op": "equals", "value": pack["division"]}]
            # No amounts in what a pack writes.
            assert "₹" not in str(v) and "{value}" not in str(v) and "{grand_total}" not in str(v)
            assert fl.conditions_met(v, {"division": pack["division"]})
            assert not fl.conditions_met(v, {"division": "Furniture" if pack["division"] != "Furniture" else "MAP"})


def test_adding_a_pack_saves_its_flows_switched_off_and_only_once():
    async def go():
        listed = await server.flow_packs_list(user=ADMIN)
        assert {p["id"] for p in listed} == {"furniture", "map", "dw"}
        assert all(not f["added"] for p in listed for f in p["flows"])

        res = await server.flow_pack_install("map", user=ADMIN)
        assert len(res["added"]) == len(fp.PACKS["map"]["flows"]) and res["skipped"] == []
        saved = await server.db.flows.find({"tenant_id": "acme"}, {"_id": 0}).to_list(100)
        assert saved and all(f["active"] is False and f["pack"] == "map" for f in saved)

        again = await server.flow_pack_install("map", user=ADMIN)
        assert again["added"] == []
        assert await server.db.flows.count_documents({"tenant_id": "acme"}) == len(saved)

        listed = await server.flow_packs_list(user=ADMIN)
        added = {p["id"]: all(f["added"] for f in p["flows"]) for p in listed}
        assert added == {"furniture": False, "map": True, "dw": False}
        # Another company starts with nothing added.
        assert all(not f["added"] for p in await server.flow_packs_list(user=OTHER) for f in p["flows"])
    run(go())


def test_a_stage_the_company_removed_leaves_that_flow_out():
    async def go():
        stages = [s for s in tenancy.default_workflow("lead") if s["key"] != "negotiation"]
        await server.db.workflows.insert_one({"tenant_id": "acme", "entity": "lead", "stages": stages,
                                              "enforced": False})
        res = await server.flow_pack_install("map", user=ADMIN)
        assert res["skipped"] == ["Plasters: negotiation quiet for 7 days"]
        assert len(res["added"]) == len(fp.PACKS["map"]["flows"]) - 1
    run(go())


def test_unknown_pack_is_refused():
    with pytest.raises(server.HTTPException) as e:
        run(server.flow_pack_install("nope", user=ADMIN))
    assert e.value.status_code == 404
