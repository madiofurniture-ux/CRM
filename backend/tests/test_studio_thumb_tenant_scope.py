"""Architect Studio's process-wide thumbnail cache (_THUMBS) used to be keyed on (sku, picture
length) alone. A SKU is not guaranteed unique across tenants, and two tenants' stock photos can
easily land on the same encoded length — so whichever tenant's request populated the cache first
would have its product photo served to the OTHER tenant as that SKU's thumbnail, until the cache
cleared. Fixed by keying the cache on (tenant_id, sku, length) as well.

Unit-level, not HTTP: this is a single in-process dict, so the clearest regression test calls
_studio_thumb directly rather than standing up two tenants' worth of catalogue fixtures."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402


def _data_url(fill: str, n: int) -> str:
    return "data:image/png;base64," + (fill * n)


def test_same_sku_and_length_do_not_cross_tenants(monkeypatch):
    server._THUMBS.clear()
    rendered = []

    def fake_thumb(src):
        rendered.append(src)
        return f"thumb-of:{src}"

    monkeypatch.setattr(server.vcat, "thumb", fake_thumb)

    # Two different tenants, same SKU, two DIFFERENT pictures that happen to encode to the
    # same length — the exact collision the bug depended on.
    img_a = _data_url("A", 40)
    img_b = _data_url("B", 40)
    assert len(img_a) == len(img_b) and img_a != img_b

    thumb_a = server._studio_thumb({"sku": "SKU-001", "image_url": img_a}, "tenant-a")
    thumb_b = server._studio_thumb({"sku": "SKU-001", "image_url": img_b}, "tenant-b")

    # Tenant B must get a thumbnail made from ITS OWN picture, never tenant A's cached one.
    assert thumb_a == f"thumb-of:{img_a}"
    assert thumb_b == f"thumb-of:{img_b}"
    assert thumb_a != thumb_b
    assert rendered == [img_a, img_b]          # both rendered: no cross-tenant cache hit


def test_same_tenant_still_reuses_the_cache(monkeypatch):
    server._THUMBS.clear()
    rendered = []
    monkeypatch.setattr(server.vcat, "thumb", lambda src: rendered.append(src) or f"thumb-of:{src}")

    img = _data_url("A", 40)
    p = {"sku": "SKU-001", "image_url": img}
    first = server._studio_thumb(p, "tenant-a")
    second = server._studio_thumb(p, "tenant-a")

    assert first == second == f"thumb-of:{img}"
    assert rendered == [img]                   # only rendered once: the cache still works within a tenant


def test_an_items_own_thumb_short_circuits_the_cache(monkeypatch):
    monkeypatch.setattr(server.vcat, "thumb", lambda src: (_ for _ in ()).throw(AssertionError("should not render")))
    assert server._studio_thumb({"sku": "SKU-002", "thumb": "already-made"}, "tenant-a") == "already-made"
