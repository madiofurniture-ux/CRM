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
