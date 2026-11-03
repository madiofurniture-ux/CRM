"""The Doors & Windows typology library: every code has a drawing the quotation can carry, and the drawings are the
ones tools/gen_typologies.py makes (so a change to the library and to its pictures cannot drift apart)."""
import base64
import io
import re
import sys
from pathlib import Path

from PIL import Image

import server

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "tools"))
import gen_typologies as gen  # noqa: E402

LIB = server.QUOTE_TYPOLOGY_DEFAULTS["madio"]


def test_library_and_drawings_name_the_same_typologies():
    assert [t["code"] for t in LIB] == list(gen.SPECS)
    assert [t["name"] for t in LIB] == [v[0] for v in gen.SPECS.values()]


def test_every_typology_has_a_picture_that_fits_the_quotation():
    for t in LIB:
        url = server._default_typology_image("madio", t["code"])
        assert url.startswith("data:image/png;base64,"), t["code"]
        assert len(url) <= server.MAX_TYPOLOGY_IMAGE, t["code"]
        im = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        assert max(im.size) == gen.LONG and im.mode == "RGBA", t["code"]


def test_the_template_patterns_are_all_in_the_library():
    patterns = {t["pattern"] for t in LIB}
    for p in ("3 Track 2 Shutter+1 Shutter", "4 Track 3 Shutter+1 Shutter", "1 Shutter Openable 1 Shutter Fixed",
              "R40 Fixed Exhaust Fan Gap", "Fixed 2 Shutter", "Fixed 3 Shutter", "Fixed 1 Shutter"):
        assert p in patterns, p
    assert len({t["code"] for t in LIB}) == len(LIB) <= server.MAX_TYPOLOGIES
    assert all(re.fullmatch(r"T-\d\d", t["code"]) for t in LIB)


def test_every_typology_has_a_category_from_the_design_library():
    categories = set(server.PICKLIST_COMPANY_DEFAULTS["madio"]["dw_categories"])
    assert len(categories) == 9
    for t in LIB:
        assert t["category"] in categories, t["code"]


def test_series_from_the_template_are_offered():
    series = server.PICKLIST_COMPANY_DEFAULTS["madio"]["dw_series"]
    # Madio Aero 26 is a real, currently quoted series (AF-2610-194 /1) that was missing from this strict list.
    assert "Madio Aero 26" in series
    for s in ("27x65 Mm Domal", "R-40 Series", "Bathroom Ventilation"):
        assert s in series
