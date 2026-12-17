"""Brochure rebrand (docs/BROCHURE_REBRAND.md): a partner's finished brochure shared as MADIO's own: the partner's
name rewritten in the brochure's own font, their contacts, logos, links and hidden metadata taken out, the division's
logo and contact details put in, then saved as a catalogue."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import brochure_rebrand as br  # noqa: E402
import server  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin", "username": "g"}
TERMS = "Aarka Paints, Aarka, Heuristic Formulations"


@pytest.fixture(autouse=True)
def _db(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["rebrand"])
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)
    monkeypatch.setenv("STORAGE_BACKEND", "local")


def run(c):
    return asyncio.run(c)


def _logo_png(rgba=(200, 30, 30, 255)) -> bytes:
    from PIL import Image
    im = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    for x in range(20, 60):
        for y in range(20, 60):
            im.putpixel((x, y), rgba)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def _photo() -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (400, 300), (120, 110, 100)).save(out, "JPEG")
    return out.getvalue()


def brochure() -> bytes:
    """Three pages like Aarka's: a cover with their logo, a text page naming them, a back page with contacts."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.setTitle("Aarka Paints Silcol 2024")
    c.setAuthor("Aarka Paints")
    c.drawImage(ImageReader(io.BytesIO(_photo())), 0, 300, 595, 542)
    c.drawImage(ImageReader(io.BytesIO(_logo_png())), 90, 50, 60, 60, mask="auto")
    c.setFont("Helvetica-Bold", 40)
    c.drawString(90, 150, "Silcol")
    c.showPage()
    c.setFont("Helvetica", 14)
    c.drawString(90, 700, "Aarka Paints Silcol is a premium texture paint.")
    c.drawString(90, 680, "APC: Aarka Protective Coat")
    c.drawString(90, 660, "Apply 2 coats of Aarka Primer.")
    c.drawString(90, 640, "Coverage: 80-90 sq ft per 28 kgs")
    c.showPage()
    c.drawImage(ImageReader(io.BytesIO(_logo_png((20, 90, 200, 255)))), 270, 700, 50, 50, mask="auto")
    c.setFont("Helvetica", 10)
    c.drawString(130, 600, "Quality Manufacturers of Water-Based Coatings.")
    c.drawString(130, 560, "Write to us at:")
    c.drawString(130, 545, "aarkapaints@gmail.com")
    c.drawString(130, 530, "heuristicformulations@gmail.com")
    c.drawString(130, 505, "Find us on :")
    c.drawImage(ImageReader(io.BytesIO(_logo_png((0, 0, 0, 255)))), 130, 486, 12, 12, mask="auto")
    c.drawString(148, 488, "aarkapaints_")
    c.drawString(148, 472, "www.aarkapaints.com")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(130, 440, "Heuristic Formulations")
    c.setFont("Helvetica", 9)
    c.drawString(130, 426, "101, Cosmos Industrial Estate, Naik Pada, Waliv, Vasai East,")
    c.drawString(130, 414, "District Palghar, Pin code 401208, Maharashtra, India.")
    c.drawString(130, 380, "Any Disputes are subject to Mumbai Jurisdiction.")
    c.linkURL("https://www.aarkapaints.com", (148, 470, 260, 482))
    c.showPage()
    c.save()
    return buf.getvalue()


COMPANY = {"name": "MAP - Madio Architectural Plasters", "address": "Kondapur, Hyderabad - 500 084",
           "phone": "040-3520 9199", "email": "", "website": ""}


def _text(pdf: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)


def _decisions(plan: dict) -> dict:
    return {"runs": {r["id"]: {"action": r["action"], "text": r["new_text"]}
                     for p in plan["pages"] for r in p["runs"] if r["action"] != "keep"},
            "images": {im["id"]: im["remove"] for p in plan["pages"] for im in p["images"]},
            "blocks": [dict(b, page=p["n"]) for p in plan["pages"] for b in p["blocks"]]}


def _changes(plan: dict) -> dict:
    return {r["text"].strip(): (r["action"], r["new_text"].strip(), r["why"])
            for p in plan["pages"] for r in p["runs"]}


def test_the_partners_name_is_reworded_and_their_contacts_found():
    plan = br.analyse(brochure(), TERMS, "MAP", COMPANY)
    ch = _changes(plan)
    assert ch["Aarka Paints Silcol is a premium texture paint."][:2] == ("replace", "MAP Silcol is a premium texture paint.")
    assert ch["APC: Aarka Protective Coat"][:2] == ("replace", "APC: MAP Protective Coat")
    assert ch["Apply 2 coats of Aarka Primer."][:2] == ("replace", "Apply 2 coats of MAP Primer.")
    for gone in ("aarkapaints@gmail.com", "heuristicformulations@gmail.com", "www.aarkapaints.com", "aarkapaints_",
                 "Write to us at:", "Find us on :", "Heuristic Formulations",
                 "101, Cosmos Industrial Estate, Naik Pada, Waliv, Vasai East,",
                 "District Palghar, Pin code 401208, Maharashtra, India."):
        assert ch[gone][0] == "remove", gone
    # Product facts, the product's name and a description stay as they are.
    for kept in ("Silcol", "Coverage: 80-90 sq ft per 28 kgs", "Quality Manufacturers of Water-Based Coatings."):
        assert ch[kept][0] == "keep", kept
    # The court is the company's own city.
    assert ch["Any Disputes are subject to Mumbai Jurisdiction."][1] == "Any Disputes are subject to Hyderabad Jurisdiction."


def test_logos_and_contact_icons_are_suggested_and_the_logo_goes_where_theirs_was():
    plan = br.analyse(brochure(), TERMS, "MAP", COMPANY)
    cover, inside, back = plan["pages"]
    assert [im["why"] for im in cover["images"]] == ["", "logo"]          # the photo stays, the logo goes
    assert sorted(im["why"] for im in back["images"]) == ["contact", "logo"]
    logos = [b for b in cover["blocks"] + back["blocks"] if b["kind"] == "logo"]
    assert len(logos) == 2 and all(b["on"] for b in logos)
    contact = [b for b in back["blocks"] if b["kind"] == "contact"]
    assert contact and contact[0]["lines"] == ["MAP - Madio Architectural Plasters", "Kondapur, Hyderabad - 500 084",
                                               "040-3520 9199"]
    assert plan["links"] and plan["links"][0]["uri"] == "https://www.aarkapaints.com"
    assert not inside["images"] and not inside["blocks"]


def test_the_rebranded_pdf_has_no_trace_of_the_partner():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    logo = _logo_png((30, 30, 30, 255))
    pdf, report = br.build(data, _decisions(plan), {"dark": logo, "light": br.recolor(logo)}, title="MAP Silcol",
                           known_terms=plan["terms"])
    text = _text(pdf)
    assert "MAP Silcol is a premium texture paint." in text and "APC: MAP Protective Coat" in text
    assert "MAP - Madio Architectural Plasters" in text and "Hyderabad Jurisdiction" in text
    low = text.lower()
    for trace in ("aarka", "heuristic", "@gmail", "www.", "palghar", "mumbai"):
        assert trace not in low, trace
    assert "Coverage: 80-90 sq ft per 28 kgs" in text and "Silcol" in text
    assert report["remaining"] == [] and report["pictures_out"] == 3 and report["links_out"] == 1
    assert report["replaced"] >= 3 and report["removed"] >= 9
    raw = pdf.lower()
    assert b"aarka" not in raw and b"heuristic" not in raw        # not in the metadata either
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf))
    assert reader.metadata.title == "MAP Silcol" and "/Author" not in reader.metadata
    assert not any(a.get_object().get("/A") for p in reader.pages for a in (p.get("/Annots") or []))
    # The pictures the partner's logo was drawn with are gone, the company's logo is drawn in their place.
    assert len(report["marks"]) == 3


def test_a_replacement_the_font_cant_draw_is_redrawn_and_pages_can_be_left_out():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    dec = _decisions(plan)
    rid = next(r["id"] for p in plan["pages"] for r in p["runs"] if r["text"].startswith("APC:"))
    dec["runs"][rid] = {"action": "replace", "text": "APC: MAP Protective Coat ✓"}
    dec["drop_pages"] = [0]
    dec["boxes"] = [{"page": 1, "box": [80, 630, 300, 655], "fill": "#ffffff", "logo": "dark"}]
    pdf, report = br.build(data, dec, {"dark": _logo_png()}, title="t")
    from pypdf import PdfReader
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 2
    assert report["redrawn"] == 1 and report["boxes"] == 1
    assert "APC: MAP Protective Coat" in _text(pdf)


def test_remembered_logos_are_taken_out_of_the_next_brochure():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    mark = next(im["hash"] for im in plan["pages"][0]["images"] if im["why"] == "logo")
    again = br.analyse(data, TERMS, "MAP", COMPANY, known_marks=[mark])
    assert next(im["why"] for im in again["pages"][0]["images"] if im["hash"] == mark) == "remembered"
    assert again["summary"]["remembered"] == 1


def test_font_codes_round_trip():
    tu = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap 1 begincodespacerange <0000> <FFFF> "
          b"endcodespacerange 2 beginbfchar <0003> <0020> <0024> <0041> endbfchar 1 beginbfrange <0030> <0032> <004D> "
          b"endbfrange endcmap")
    m = br.parse_tounicode(tu)
    assert m[3] == " " and m[0x24] == "A" and m[0x30] == "M" and m[0x32] == "O"


def _upload(name="Silcol_Aarka.pdf", data=None):
    return UploadFile(filename=name, file=io.BytesIO(data if data is not None else brochure()),
                      headers={"content-type": "application/pdf"})


def test_read_build_save_publishes_a_catalogue_and_remembers_the_partner():
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    assert job["company"]["name"].startswith("MAP") and job["has_logo"]
    built = run(server.rebrand_build(job["id"], {**_decisions(job), "title": "MAP Silcol"}, user=ADMIN))
    assert built["report"]["remaining"] == []
    cat = run(server.rebrand_save(job["id"], {"title": "MAP Silcol", "kind": "", "audience": "external"}, user=ADMIN))
    assert cat["origin"] == "rebranded" and cat["division"] == "MAP" and cat["status"] == "Current"
    resp = run(server.catalogue_file(cat["id"], user=ADMIN))
    data = Path(resp.path).read_bytes()
    assert b"aarka" not in data.lower() and "MAP Silcol" in _text(data)
    # Saved once; the partner's own PDF is gone, the rebranded one stays (it is the catalogue's file).
    with pytest.raises(HTTPException):
        run(server.rebrand_save(job["id"], {"title": "Again"}, user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(server.rebrand_file(job["id"], which="original", user=ADMIN))
    assert e.value.status_code == 404
    # The next brochure starts with this partner's names and knows their logo.
    d = run(server.rebrand_defaults(division="MAP", user=ADMIN))
    assert d["terms"] == TERMS and d["replacement"] == "MAP"
    again = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    assert again["summary"]["remembered"] >= 1


def test_another_company_cant_see_a_rebrand_and_bad_files_are_refused():
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(server.rebrand_build(job["id"], {}, user=OTHER))
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):
        run(server.rebrand_read(division="MAP", terms=TERMS, file=_upload("x.pdf", b"not a pdf"), user=ADMIN))
    with pytest.raises(HTTPException):
        run(server.rebrand_read(division="MAP", terms="", file=_upload(), user=ADMIN))
    with pytest.raises(HTTPException):
        run(server.rebrand_save(job["id"], {"title": "Not made yet"}, user=ADMIN))


# ── Our look (docs/BROCHURE_REBRAND.md "Our look") and logos everywhere ────────────────────────────────────────────

def _page_photos(pdf: bytes, n: int) -> list:
    from pypdf import PdfReader
    res = PdfReader(io.BytesIO(pdf)).pages[n].get("/Resources") or {}
    return list((res.get("/XObject") or {}).keys())


def test_our_cover_back_cover_and_page_logo_replace_theirs():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    look = plan["look"]
    assert look["cover"]["on"] and look["cover"]["title"] == "Silcol" and look["cover"]["picture"]
    assert look["back"]["on"] and look["back"]["lines"][0] == "040-3520 9199"
    assert look["pictures"] and look["pictures"][0]["thumb"].startswith("data:image/jpeg")
    assert "slate" in look["palette"]
    # The page between gets our small logo where nothing is printed.
    assert [m["page"] for m in look["marks"]["pages"] if m["on"]] == [1]
    dec = _decisions(plan)
    dec["look"] = {k: v for k, v in look.items() if k not in ("pictures", "palette")}
    dec["look"]["back"]["link"] = "www.madio.in"
    logo = _logo_png((30, 30, 30, 255))
    pdf, report = br.build(data, dec, {"dark": logo, "light": br.recolor(logo)}, title="MAP Silcol",
                           known_terms=plan["terms"])
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) == 3                       # their cover and back page replaced, not added to
    assert report["look"] == {"cover": True, "back": True} and report["page_marks"] == 1
    assert "/MapPhoto" in _page_photos(pdf, 0) and "/MapPhoto" in _page_photos(pdf, 2)
    first, last = reader.pages[0].extract_text(), reader.pages[2].extract_text()
    assert "Silcol" in first and "040-3520 9199" in last and "CONNECT" in last     # the QR code to our site
    assert report["remaining"] == []                    # our own website isn't flagged as the partner's
    assert b"aarka" not in pdf.lower() and "MAP Silcol is a premium texture paint." in _text(pdf)


def test_without_our_look_the_brochure_keeps_its_own_cover():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    dec = _decisions(plan)
    dec["look"] = {"cover": {**plan["look"]["cover"], "on": False}, "back": {**plan["look"]["back"], "on": False},
                   "marks": {"on": False, "pages": []}}
    pdf, report = br.build(data, dec, {"dark": _logo_png()}, title="t")
    assert "look" not in report and "/MapPhoto" not in _page_photos(pdf, 0)
    assert "Silcol" in _text(pdf)


def test_with_no_logo_their_cover_and_back_page_stay():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    dec = _decisions(plan)
    dec["look"] = {k: v for k, v in plan["look"].items() if k not in ("pictures", "palette")}
    dec["look"]["marks"] = {"on": False, "pages": []}
    from pypdf import PdfReader
    pdf, report = br.build(data, dec, {}, title="t")
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 3 and "look" not in report     # nothing taken away unreplaced


def test_a_small_sideways_mark_gets_a_sideways_logo_clear_of_the_text():
    runs = [{"page": 0, "action": "keep", "text": "A Tactile Experience", "angle": 90,
             "bbox": [24, 500, 40, 770]}]
    box = [22, 782, 43, 802]
    assert br._beside_angle(box, runs) == 90
    spot = br._logo_spot(box, (595, 842), [r["bbox"] for r in runs], 3.0, 90)
    assert spot[0] == 22 and spot[2] == 43                  # as wide as their mark
    assert spot[3] - spot[1] > 40 and spot[1] >= 770 and spot[3] <= 830   # longer, away from the text, off the edge
    # Upright, with room either side: centred on their mark.
    spot = br._logo_spot([100, 100, 120, 120], (595, 842), [], 3.0, 0)
    assert spot == [80.0, 100, 140.0, 120]


def test_a_cover_on_a_photo_is_remembered_for_the_partners_next_brochure():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    photo = next(im for im in plan["pages"][0]["images"] if im["why"] == "")
    dec = _decisions(plan)
    dec["boxes"] = [{"page": 0, "box": [200, 500, 300, 560], "mode": "heal", "fill": "", "patch": "",
                     "picture": photo["id"], "logo": "dark", "angle": -15, "opacity": 0.5}]
    pdf, report = br.build(data, dec, {"dark": _logo_png()}, title="t")
    assert report["boxes"] == 1
    (mem,) = report["covers"]
    assert mem["hash"] == photo["hash"] and mem["mode"] == "heal" and mem["angle"] == -15 and mem["logo"] == "dark"
    again = br.analyse(data, TERMS, "MAP", COMPANY, covers=[mem])
    (box,) = again["boxes"]
    assert box["page"] == 0 and box["remembered"] and box["patch"] == "" and box["picture"] == photo["id"]
    assert [round(v) for v in box["box"]] == [200, 500, 300, 560]
    # The heal is made from the photo itself when the screen sent none: a plain photo stays plain.
    from PIL import Image
    healed = br.heal_pixels(Image.new("RGB", (6, 6), (120, 110, 100)))
    assert healed.getpixel((3, 3)) == (120, 110, 100)


def test_saving_remembers_the_covers():
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    photo = next(im for im in job["pages"][0]["images"] if im["why"] == "")
    dec = {**_decisions(job), "title": "MAP Silcol",
           "boxes": [{"page": 0, "box": [200, 500, 300, 560], "mode": "blur", "picture": photo["id"], "logo": ""}]}
    run(server.rebrand_build(job["id"], dec, user=ADMIN))
    run(server.rebrand_save(job["id"], {"title": "MAP Silcol", "kind": "", "audience": "external"}, user=ADMIN))
    again = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    assert [b["mode"] for b in again["boxes"]] == ["blur"]
    other = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=OTHER))
    assert other["boxes"] == []                          # another company's covers stay theirs


# ── Strengthened (docs/BROCHURE_REBRAND.md): names in Hindi / Telugu, codes, page tab, logos inside photos ────────

def test_the_partners_name_in_hindi_or_telugu_becomes_ours():
    import brochure_scripts as bs
    terms = br.term_list(TERMS)
    assert br.rewrite("आरका पेंट्स द्वारा निर्मित", terms, "MAP") == ("MAP द्वारा निर्मित", False)
    assert br.rewrite("आर्का", terms, "MAP")[0] == "MAP"
    assert br.rewrite("ఆర్కా పెయింట్స్", terms, "MAP")[0] == "MAP"                       # Telugu
    assert br.rewrite("ह्यूरिस्टिक फॉर्मूलेशन्स", terms, "MAP")[0] == "MAP"
    # Other Hindi words are left alone, and a line left only in Hindi isn't thrown away.
    assert br.rewrite("सिलकॉल टेक्सचर आरती", terms, "MAP") == ("सिलकॉल टेक्सचर आरती", False)
    assert br.rewrite("आरका द्वारा", terms, "") == (" द्वारा", False)
    assert bs.latin_sound("Aarka") == bs.indic_sound("आरका") == "Vrk"


def test_codes_on_the_partners_initials_become_ours():
    import brochure_look as bl
    runs = [{"text": t, "action": "keep"} for t in ("ASL 01 + APC", "ASL 02 + APC", "APC: MAP Protective Coat",
                                                     "Coverage 80 SQ ft", "MM 12", "MM 14", "HD 4")]
    pairs = bl.codes(runs, br.term_list(TERMS), "MAP")
    assert pairs == [{"from": "APC", "to": "MPC", "count": 3}, {"from": "ASL", "to": "MSL", "count": 2}]
    assert bl.apply_codes("ASL 01 + APC; CASL 3", pairs) == "MSL 01 + MPC; CASL 3"
    assert bl.apply_codes("ASL 01", [{"from": "ASL", "to": "M<b>"}]) == "ASL 01"           # only plain codes go in


def test_inside_pages_get_the_gold_tab_and_codes_are_written():
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    dec = _decisions(plan)
    dec["look"] = {k: v for k, v in plan["look"].items() if k not in ("pictures", "palette")}
    dec["look"]["codes"] = {"on": True, "pairs": [{"from": "MAP", "to": "XYZ", "on": False}]}
    pdf, report = br.build(data, dec, {"dark": _logo_png()}, title="t", known_terms=plan["terms"])
    assert report["page_tabs"] == 1 and "codes" not in report        # a code turned off isn't changed
    dec["look"]["marks"]["tab"] = False
    _, report = br.build(data, dec, {"dark": _logo_png()}, title="t", known_terms=plan["terms"])
    assert "page_tabs" not in report


def test_logos_inside_photos_found_by_the_reader_are_covered(monkeypatch):
    import brochure_finder as bf
    shots = []
    br.analyse(brochure(), TERMS, "MAP", COMPANY, photo_sink=shots)
    assert shots and shots[0]["jpeg"][:2] == b"\xff\xd8"
    # The reader's box (0–1000 of the photo, from the top-left) lands on the page, our logo on it.
    s = shots[0]
    boxes = bf.boxes([{"picture": s["id"], "kind": "logo", "text": "AARKA PAINTS", "box": [100, 100, 300, 200]},
                      {"picture": s["id"], "kind": "qr", "text": "", "box": [0, 0, 1000, 1000]},    # the whole photo: no
                      {"picture": "nope", "kind": "logo", "text": "", "box": [1, 1, 2, 2]}], shots)
    assert len(boxes) == 1 and boxes[0]["found"] == "logo" and boxes[0]["logo"] in ("dark", "light")
    f, b = s["bbox"], boxes[0]["box"]
    assert f[0] < b[0] < b[2] < f[2] and f[1] < b[1] < b[3] < f[3]
    # Through the screen: only when the key is set, and a failing reader never stops the read.
    monkeypatch.setattr(bf, "available", lambda: True)

    async def find(shots, terms, replacement):
        assert "Aarka" in terms and replacement == "MAP"
        return [{"picture": shots[0]["id"], "kind": "name", "text": "आरका", "box": [400, 400, 600, 500]}]
    monkeypatch.setattr(bf, "find", find)
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    assert job["finder"]["on"] and job["finder"]["found"] == 1 and any(x.get("found") == "name" for x in job["boxes"])

    async def broken(*a):
        raise server.po_reader.ReadError("busy")
    monkeypatch.setattr(bf, "find", broken)
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    assert job["finder"]["error"] == "busy" and job["pages"]


def test_a_found_mark_follows_a_turned_photo_and_every_copy_of_it():
    import brochure_finder as bf
    shot = {"id": "i1", "page": 0, "bbox": [0, 0, 100, 200], "w": 10, "h": 10, "jpeg": b"",
            "places": [{"id": "i1", "page": 0, "bbox": [0, 0, 100, 200], "ctm": [100, 0, 0, 200, 0, 0]},
                       # the same photo on page 3, turned a quarter (its top along the page's right side)
                       {"id": "i7", "page": 2, "bbox": [0, 0, 200, 100], "ctm": [0, -100, 200, 0, 0, 100]}]}
    out = bf.boxes([{"picture": "i1", "kind": "qr", "text": "", "box": [0, 0, 100, 100]}], [shot])
    assert [b["page"] for b in out] == [0, 2] and [b["picture"] for b in out] == ["i1", "i7"]
    first, turned = out[0]["box"], out[1]["box"]
    assert first[0] == 0 and first[3] == 200 and first[1] > 170          # top-left of the upright photo
    assert turned[2] == 200 and turned[3] == 100 and turned[0] > 170     # top-right corner, as the photo is turned


def test_the_print_copy_has_bleed_crop_marks_and_print_checks():
    import brochure_print as bp
    from pypdf import PdfReader
    data = brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY)
    pdf, report = br.build(data, _decisions(plan), {"dark": _logo_png()}, title="t", known_terms=plan["terms"])
    assert report["print"]["pages"] == 3 and report["print"]["booklet"] is False
    out = PdfReader(io.BytesIO(bp.print_ready(pdf)))
    page = out.pages[0]
    trim, bleed, media = page.trimbox, page.bleedbox, page.mediabox
    assert abs(float(trim.width) - 595.28) < 0.5 and abs(float(bleed.width) - float(trim.width) - 2 * bp.BLEED) < 0.01
    assert float(media.width) > float(bleed.width)
    assert "MAP Silcol is a premium texture paint." in out.pages[1].extract_text()
    # Through the screen: the print copy of the made PDF.
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(), user=ADMIN))
    run(server.rebrand_build(job["id"], _decisions(job), user=ADMIN))
    resp = run(server.rebrand_file(job["id"], which="print", user=ADMIN))
    assert resp.body[:4] == b"%PDF" and "print.pdf" in resp.headers["content-disposition"]


def test_map_prints_its_own_numbers_and_website():
    import quotation_templates as qt
    p = qt.division_preset("madio", "MAP", {})
    assert "99486 01799" in p["phone"] and p["website"] == "www.madio.in/map"


def _bucket_brochure() -> bytes:
    """One page with a product shot: a white bucket (navy lettering on it) on an off-white background."""
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    img = Image.new("RGB", (600, 400), (228, 229, 222))
    d = ImageDraw.Draw(img)
    d.polygon([(200, 60), (400, 60), (390, 340), (210, 340)], fill=(246, 247, 249))
    d.rectangle((240, 150, 360, 170), fill=(40, 60, 90))          # the name on its label
    d.rectangle((250, 250, 350, 270), fill=(150, 90, 70))         # a texture swatch
    jpg = io.BytesIO()
    img.save(jpg, "JPEG", quality=95)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.drawImage(ImageReader(io.BytesIO(jpg.getvalue())), 0, 400, 600, 400)
    c.setFont("Helvetica", 14)
    c.drawString(60, 300, "Silcol by Aarka Paints")
    c.showPage()
    c.save()
    return buf.getvalue()


def test_a_paint_bucket_is_made_black_and_its_logo_prints_white():
    from PIL import Image
    import brochure_bucket
    data = _bucket_brochure()
    plan = br.analyse(data, TERMS, "MAP", COMPANY, look=False)
    photo = next(im for p in plan["pages"] for im in p["images"])
    dec = _decisions(plan)
    # The bucket's box (page points: photo 600 x 400 at y 400), and a heal over its label with our dark logo.
    dec["boxes"] = [{"page": 0, "box": [170, 430, 430, 770], "mode": "black", "picture": photo["id"]},
                    {"page": 0, "box": [235, 620, 365, 660], "mode": "heal", "patch": "", "logo": "dark"}]
    pdf, report = br.build(data, dec, {"dark": _logo_png(), "light": _logo_png((255, 255, 255, 255))}, title="t")
    assert report["buckets"] == 1
    from pypdf import PdfReader
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    img = max(page.images, key=lambda i: i.image.size[0]).image.convert("RGB")
    W, H = img.size
    sx, sy = W / 600, H / 400
    lum = lambda p: sum(p) / 3      # noqa: E731
    assert lum(img.getpixel((int(300 * sx), int(100 * sy)))) < 70        # the bucket's plastic: black
    assert lum(img.getpixel((int(20 * sx), int(20 * sy)))) > 200         # the background: as it was
    assert lum(img.getpixel((int(300 * sx), int(160 * sy)))) > 150       # navy lettering now reads light
    r, g, b = img.getpixel((int(300 * sx), int(260 * sy)))
    assert r > b + 30                                                    # the swatch keeps its colour
    # The cover over the black label is made from the black bucket and carries the white logo; the photo is
    # remembered as the partner's original, to be made black again next time.
    mem = [c for c in report["covers"] if c]
    assert {c["mode"] for c in mem} == {"black", "heal"} and all(c["hash"] == photo["hash"] for c in mem)
    again = br.analyse(data, TERMS, "MAP", COMPANY, covers=mem, look=False)
    assert any(b["mode"] == "black" and b["remembered"] for b in again["boxes"])
    # Nothing stands out on a plain photo: no bucket, nothing changed.
    assert brochure_bucket.mask(Image.new("RGB", (100, 100), (200, 200, 200))) is None


def test_the_photo_search_marks_paint_buckets_to_make_black(monkeypatch):
    import brochure_finder as bf
    shot = {"id": "i1", "page": 0, "bbox": [0, 0, 100, 200], "w": 10, "h": 10, "jpeg": b"", "places": []}
    out = bf.boxes([{"picture": "i1", "kind": "bucket", "text": "bucket", "box": [100, 50, 900, 950]}], [shot])
    assert len(out) == 1 and out[0]["mode"] == "black" and out[0]["logo"] == "" and out[0]["found"] == "bucket"
    assert "bucket" in bf.prompt(["Aarka"], "MAP") and "bucket" in bf.SCHEMA["properties"]["marks"]["items"]["properties"]["kind"]["enum"]
    monkeypatch.setattr(bf, "available", lambda: True)

    async def find(shots, terms, replacement):
        return [{"picture": shots[0]["id"], "kind": "bucket", "text": "bucket", "box": [100, 100, 900, 900]},
                {"picture": shots[0]["id"], "kind": "logo", "text": "AARKA", "box": [400, 400, 600, 500]}]
    monkeypatch.setattr(bf, "find", find)
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP", file=_upload(data=_bucket_brochure()),
                                  user=ADMIN))
    assert job["finder"]["buckets"] == 1 and job["finder"]["found"] == 1
    assert any(b["mode"] == "black" for b in job["boxes"])


def test_one_photo_printed_twice_is_made_black_once():
    """The photo search gives a bucket box for every place the same photo is printed: it is repainted once."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader
    one = PdfReader(io.BytesIO(_bucket_brochure())).pages[0]
    jpg = max(one.images, key=lambda i: i.image.size[0]).data
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for _ in range(2):
        c.drawImage(ImageReader(io.BytesIO(jpg)), 0, 400, 600, 400)
        c.showPage()
    c.save()
    data = buf.getvalue()
    plan = br.analyse(data, TERMS, "MAP", COMPANY, look=False)
    pics = [im for p in plan["pages"] for im in p["images"]]
    dec = _decisions(plan)
    dec["boxes"] = [{"page": im["page"] if "page" in im else k, "box": [170, 430, 430, 770], "mode": "black",
                     "picture": im["id"]} for k, im in enumerate(pics)]
    pdf, report = br.build(data, dec, {"dark": _logo_png()}, title="t")
    assert report["buckets"] == 1
    for page in PdfReader(io.BytesIO(pdf)).pages:
        img = max(page.images, key=lambda i: i.image.size[0]).image.convert("RGB")
        W, H = img.size
        assert sum(img.getpixel((W // 2, H // 4))) / 3 < 70          # black, not turned back to light


# ── Refusals say why (17 Dec: a partner brochure was refused with a bare "status code 400") ──────────────────────

def _refusal(data, name="Artesoul artefacts (26-27 collection).pdf", size=None):
    up = UploadFile(filename=name, file=io.BytesIO(data), size=size, headers={"content-type": "application/pdf"})
    with pytest.raises(HTTPException) as e:
        run(server.rebrand_read(division="Furniture", terms="ArteSoul", replacement="Madio", file=up, user=ADMIN))
    assert e.value.status_code == 400
    return e.value.detail


def _pages(n: int) -> bytes:
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(200, 200))
    for i in range(n):
        c.drawString(20, 100, f"ArteSoul page {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


def test_a_brochure_over_the_size_limit_is_refused_with_its_size(monkeypatch):
    monkeypatch.setattr(server.catx, "MAX_CATALOGUE_BYTES", 1024 * 1024)
    big = b"%PDF-1.7\n" + b"0" * (3 * 1024 * 1024)
    assert _refusal(big, size=len(big)).startswith("This brochure is 3.0 MB; up to 1.0 MB can be read")
    # No size from the browser: still refused once more than the limit has come in.
    assert "over 1.0 MB" in _refusal(big)


def test_too_many_pages_are_refused_with_the_count(monkeypatch):
    monkeypatch.setattr(br, "MAX_PAGES", 3)
    assert _refusal(_pages(5)).startswith("This brochure has 5 pages; up to 3 can be rebranded at once")


def test_a_password_locked_or_damaged_pdf_is_refused_in_words():
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_pages(1))))
    w.encrypt(user_password="secret", owner_password="secret")
    locked = io.BytesIO()
    w.write(locked)
    assert "locked with a password" in _refusal(locked.getvalue())
    assert "Couldn't open that PDF" in _refusal(b"%PDF-1.4\n garbage, no pages, no trailer")
    assert "isn't a PDF" in _refusal(b"PK\x03\x04 a zip file")
    assert "as a PDF" in _refusal(_pages(1), name="brochure.docx")


def test_stray_bytes_before_the_pdf_and_an_open_lock_are_still_read():
    # Some exporters put a few bytes before "%PDF"; PDF readers accept that, so this does too.
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP",
                                  file=_upload(data=b"\xef\xbb\xbf\r\n" + brochure()), user=ADMIN))
    assert job["summary"]["pages"] == 3
    # Locked only against editing (no password to open): read and rebranded like any other.
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(brochure())))
    w.encrypt(user_password="", owner_password="owner-only")
    out = io.BytesIO()
    w.write(out)
    job = run(server.rebrand_read(division="MAP", terms=TERMS, replacement="MAP",
                                  file=_upload(data=out.getvalue()), user=ADMIN))
    assert job["summary"]["text_changes"] >= 1
    made = run(server.rebrand_build(job["id"], {}, user=ADMIN))
    assert made["size_bytes"] > 0
