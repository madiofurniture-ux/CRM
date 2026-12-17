"""Rebrand a partner's brochure as the company's own (Catalogues → Rebrand a
partner brochure; docs/BROCHURE_REBRAND.md).

A manufacturing partner (for MAP: Heuristic Formulations, who print as
"Aarka Paints") sends a finished brochure PDF. MADIO shares the same pages
with its customers, but without the partner's name, logo, addresses, phone
numbers, e-mails, websites or social handles, and with MADIO's own division
logo where the partner's was.

The PDF is edited, not redrawn: every page keeps its pictures, layout and
fonts, and only the partner's marks change.

* **Text** is found in the page's drawing instructions (pages and the forms
  they place), one "run" per text-showing instruction. A run that names the
  partner is rewritten in its own font ("Aarka Primer" → "MAP Primer"); a run
  on a contact line (e-mail, website, phone, street address, a "Write to us
  at:" label, a handle such as "aarkapaints_") is taken out, and the space
  it took is kept so the rest of the line doesn't move. When the font
  doesn't hold a letter the new text needs, the run is taken out and the new
  text drawn in Helvetica at the same place.
* **Pictures**: small see-through pictures on the first and last page (logos),
  small icons beside the partner's contacts (Instagram, globe, Facebook …)
  and any picture removed from an earlier brochure (remembered by its bytes)
  are suggested for removal. The company's logo goes where the partner's
  logo was, light or dark to suit the logo it replaces.
* **Contacts**: where the partner's contact details were, the company's own
  (name, address, phone, e-mail, website) are offered in their place.
* **What a picture shows** can't be read here (a logo printed on a bucket in a
  product photo). The reviewer draws a box over it: filled with a colour,
  a blurred copy of what is under it (made in the browser), and/or the logo.
* The partner's hidden traces go too: document title / author / XMP
  metadata, Illustrator / InDesign private data, the tagged-text tree (which
  repeats the words) and links to the partner's website or e-mail.

Pure functions (pypdf, reportlab, Pillow); the routes are server.py's
"Brochure rebrand" block.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import math
import re
from pathlib import Path
from typing import Iterable, Optional

import brochure_scripts
from vendor_catalogue import (CITY_RE, EMAIL_RE, GSTIN_RE, PHONE_RE, URL_RE,
                              _is_contact_line, remove_terms)

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 50 * 1024 * 1024        # = catalogues.MAX_CATALOGUE_BYTES
MAX_PAGES = 80
MAX_STREAM_BYTES = 4_000_000          # a page's drawing instructions; heavier ones are left as they are
MAX_BOXES = 60
BUCKET_SIDE = 2400        # a photo with a bucket made black is kept up to this size (px)
MAX_PATCH_BYTES = 3 * 1024 * 1024
THUMB_PX = 160
LOGO_PAGE_SHARE = 0.05                # a logo covers under 5 % of the page
CONTACT_REACH = 46.0                  # points around the partner's contact lines that count as their block

LABEL_RE = re.compile(r"^\s*(write\s+to\s+us|find\s+us|follow\s+us|connect\s+with\s+us|contact\s+us|reach\s+us|"
                      r"visit\s+us|get\s+in\s+touch|call\s+us|e-?mail\s+us|mail\s+us|our\s+address|address|"
                      r"registered\s+office|head\s+office|factory|works|corporate\s+office|customer\s+care|"
                      r"for\s+enquiries|enquiries)\b[^A-Za-z0-9]*(at|on)?\s*[:\-–]?\s*$", re.I)
HANDLE_RE = re.compile(r"^\s*@?[A-Za-z0-9._]{3,40}_?\s*$")
JURIS_RE = re.compile(r"jurisdiction", re.I)

# Matrices are [a, b, c, d, e, f], applied to row vectors (as PDF does).
IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def _mult(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return [a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F]


def _apply(m, x, y):
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


def _box_of(m, x0, y0, x1, y1):
    pts = [_apply(m, x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _overlap(a, b, pad=0.0) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


# ── fonts: reading and writing the codes a run is drawn with ────────────────
_HEX = re.compile(rb"<([0-9A-Fa-f\s]*)>")


def _hexint(b: bytes) -> int:
    return int(re.sub(rb"\s", b"", b) or b"0", 16)


def _hexstr(b: bytes) -> str:
    raw = bytes.fromhex(re.sub(rb"\s", b"", b).decode() or "")
    if len(raw) % 2:
        raw = b"\x00" + raw
    try:
        return raw.decode("utf-16-be")
    except UnicodeDecodeError:
        return ""


def parse_tounicode(data: bytes) -> dict:
    """{code: text} from a ToUnicode CMap (bfchar and bfrange)."""
    out: dict = {}
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        hexes = _HEX.findall(block)
        for i in range(0, len(hexes) - 1, 2):
            out[_hexint(hexes[i])] = _hexstr(hexes[i + 1])
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for m in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f\s]*>|\[[^\]]*\])", block):
            lo, hi = _hexint(m.group(1)), _hexint(m.group(2))
            if hi - lo > 65535 or hi < lo:
                continue
            dst = m.group(3)
            if dst.startswith(b"["):
                for k, h in enumerate(_HEX.findall(dst)):
                    if lo + k <= hi:
                        out[lo + k] = _hexstr(h)
            else:
                base = _hexstr(dst[1:-1])
                if not base:
                    continue
                for k in range(hi - lo + 1):
                    out[lo + k] = base[:-1] + chr(ord(base[-1]) + k)
    return out


class Font:
    """What a run's bytes say and how wide they are, and the bytes for new text."""

    def __init__(self, font):
        self.ok = font is not None
        font = font or {}
        self.two_byte = font.get("/Subtype") == "/Type0"
        self.uni: dict = {}
        try:
            tu = font.get("/ToUnicode")
            if tu is not None:
                self.uni = parse_tounicode(tu.get_object().get_data())
        except Exception:
            self.uni = {}
        self.widths: dict = {}
        self.default_w = 1000.0 if self.two_byte else 500.0
        self.base = str(font.get("/BaseFont") or "")
        try:
            if self.two_byte:
                d = font["/DescendantFonts"][0].get_object()
                self.default_w = _num(d.get("/DW"), 1000.0)
                w = d.get("/W") or []
                w = [x.get_object() if hasattr(x, "get_object") else x for x in w]
                i = 0
                while i < len(w):
                    first = int(w[i])
                    nxt = w[i + 1] if i + 1 < len(w) else None
                    if isinstance(nxt, list):
                        for k, v in enumerate(nxt):
                            self.widths[first + k] = _num(v)
                        i += 2
                    else:
                        last, v = int(nxt), _num(w[i + 2] if i + 2 < len(w) else 0)
                        for c in range(first, min(last, first + 65535) + 1):
                            self.widths[c] = v
                        i += 3
            else:
                first = int(font.get("/FirstChar") or 0)
                for k, v in enumerate(font.get("/Widths") or []):
                    self.widths[first + k] = _num(v)
                fd = font.get("/FontDescriptor")
                if fd is not None:
                    self.default_w = _num(fd.get_object().get("/MissingWidth"), 0.0) or 500.0
        except Exception:
            pass
        if not self.two_byte and not self.widths:
            self._standard_widths()
        self.diffs: dict = {}
        enc = font.get("/Encoding")
        try:
            enc = enc.get_object() if enc is not None else None
            if hasattr(enc, "get") and enc.get("/Differences"):
                code = 0
                for x in enc["/Differences"]:
                    if isinstance(x, (int, float)) or str(x).lstrip("-").isdigit():
                        code = int(x)
                    else:
                        self.diffs[code] = _glyph_char(str(x))
                        code += 1
        except Exception:
            self.diffs = {}
        self._rev: Optional[dict] = None

    def _standard_widths(self) -> None:
        """The 14 standard fonts (Helvetica, Times …) carry no widths: take them from reportlab's metrics."""
        name = self.base.lstrip("/").split("+")[-1]
        try:
            from reportlab.pdfbase.pdfmetrics import standardFonts, stringWidth
            if name not in standardFonts:
                return
            for code in range(32, 256):
                try:
                    ch = bytes([code]).decode("cp1252")
                except UnicodeDecodeError:
                    continue
                w = stringWidth(ch, name, 1000)
                if w > 0:
                    self.widths[code] = w
        except Exception:
            pass

    def codes(self, raw: bytes) -> list:
        if self.two_byte:
            return [raw[i] << 8 | raw[i + 1] for i in range(0, len(raw) - 1, 2)]
        return list(raw)

    def char(self, code: int) -> str:
        if code in self.uni:
            return self.uni[code]
        if not self.two_byte:
            if code in self.diffs:
                return self.diffs[code]
            try:
                return bytes([code]).decode("cp1252")
            except UnicodeDecodeError:
                return ""
        return ""

    def width(self, code: int) -> float:
        return self.widths.get(code, self.default_w)

    def decode(self, raw: bytes) -> str:
        return "".join(self.char(c) for c in self.codes(raw))

    def encode(self, text: str) -> Optional[bytes]:
        """The bytes that draw `text` in this font, or None when the font
        (often a subset) lacks one of its letters."""
        if self._rev is None:
            rev: dict = {}
            for code, s in sorted(self.uni.items(), key=lambda kv: kv[0], reverse=True):
                if len(s) == 1:
                    rev[s] = code
            if not self.two_byte and not self.uni:
                for code in range(32, 256):
                    ch = self.char(code)
                    if len(ch) == 1 and (self.widths.get(code, 0) > 0 or ch == " "):
                        rev.setdefault(ch, code)
            self._rev = rev
        out = bytearray()
        for ch in text:
            code = self._rev.get(ch)
            if code is None:
                return None
            if not self.two_byte and self.widths and self.widths.get(code, 0) <= 0 and ch != " ":
                return None
            out += bytes([code >> 8, code & 255]) if self.two_byte else bytes([code])
        return bytes(out)


def _glyph_char(name: str) -> str:
    name = name.lstrip("/")
    try:
        from pypdf._codecs.adobe_glyphs import adobe_glyphs  # type: ignore
        v = adobe_glyphs.get("/" + name)
        if v:
            return v
    except Exception:
        pass
    m = re.fullmatch(r"uni([0-9A-Fa-f]{4})", name)
    return chr(int(m.group(1), 16)) if m else ""


def _raw(obj) -> bytes:
    """The stored bytes of a PDF string operand."""
    if isinstance(obj, bytes):
        return bytes(obj)
    ob = getattr(obj, "original_bytes", None)
    if ob is not None:
        return bytes(ob)
    try:
        return str(obj).encode("latin-1")
    except UnicodeEncodeError:
        return str(obj).encode("utf-8", "ignore")


# ── reading a page: text runs and pictures, with where they are ─────────────
def _stream_ops(content, reader):
    from pypdf.generic import ContentStream
    return ContentStream(content, reader).operations


def _color(operands, op) -> Optional[list]:
    try:
        vals = [float(v) for v in operands if isinstance(v, (int, float)) or str(v).replace(".", "", 1).lstrip("-").isdigit()]
    except (TypeError, ValueError):
        return None
    if op == b"g" and len(vals) >= 1:
        return [vals[0]] * 3
    if op == b"rg" and len(vals) >= 3:
        return vals[:3]
    if op == b"k" and len(vals) >= 4:
        c, m, y, k = vals[:4]
        return [(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)]
    if op in (b"sc", b"scn"):
        if len(vals) == 1:
            return [vals[0]] * 3
        if len(vals) == 3:
            return vals
        if len(vals) == 4:
            c, m, y, k = vals
            return [(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)]
    return None


class _Owner:
    """One stream of drawing instructions: a page's contents or a form."""

    def __init__(self, key: str, obj, ops, resources, is_page: bool, page_index: int, base=None):
        self.key, self.obj, self.ops, self.resources = key, obj, ops, resources
        self.is_page, self.page_index = is_page, page_index
        self.base = list(base or IDENTITY)       # its own space → page space


def _walk(writer, page_index: int, page, owners: dict, runs: list, images: list, fonts: dict) -> None:
    """Every text run and picture the page draws (following its forms), with
    page-space boxes. A form already read from an earlier page isn't read
    again: its runs belong to the page that first showed it."""

    def font_of(resources, name):
        try:
            fdict = resources["/Font"].get_object()
            ref = fdict.raw_get(name)
            key = getattr(ref, "idnum", None) or id(ref)
            if key not in fonts:
                fonts[key] = Font(ref.get_object())
            return fonts[key]
        except Exception:
            return Font(None)

    def walk(owner: _Owner, base_ctm, depth):
        resources = owner.resources
        try:
            xo = resources.get("/XObject") if resources is not None else None
            xobjs = xo.get_object() if xo is not None else {}
        except Exception:
            xobjs = {}
        ctm, stack = list(base_ctm), []
        tm = tlm = list(IDENTITY)
        font, fname, fs = Font(None), "", 0.0
        tc = tw = rise = 0.0
        th, tl = 1.0, 0.0
        fill = [0.0, 0.0, 0.0]
        gs, alpha = "", 1.0                  # the last ExtGState set, and its fill opacity (/ca)
        for i, (operands, op) in enumerate(owner.ops):
            if op == b"q":
                stack.append((ctm, fill, gs, alpha))
            elif op == b"Q":
                if stack:
                    ctm, fill, gs, alpha = stack.pop()
            elif op == b"gs" and operands:
                gs = str(operands[0])
                try:
                    st = resources["/ExtGState"].get_object()[operands[0]].get_object()
                    if "/ca" in st:
                        alpha = max(0.0, min(1.0, _num(st["/ca"], 1.0)))
                except Exception:
                    pass
            elif op == b"cm" and len(operands) == 6:
                ctm = _mult([_num(v) for v in operands], ctm)
            elif op in (b"g", b"rg", b"k", b"sc", b"scn"):
                c = _color(operands, op)
                if c:
                    fill = c
            elif op == b"BT":
                tm, tlm = list(IDENTITY), list(IDENTITY)
            elif op == b"Tf" and len(operands) >= 2:
                fname, fs = operands[0], _num(operands[1])
                font = font_of(resources, fname)
            elif op == b"Tc" and operands:
                tc = _num(operands[0])
            elif op == b"Tw" and operands:
                tw = _num(operands[0])
            elif op == b"Tz" and operands:
                th = _num(operands[0], 100.0) / 100.0
            elif op == b"TL" and operands:
                tl = _num(operands[0])
            elif op == b"Ts" and operands:
                rise = _num(operands[0])
            elif op in (b"Td", b"TD") and len(operands) >= 2:
                tx, ty = _num(operands[0]), _num(operands[1])
                if op == b"TD":
                    tl = -ty
                tlm = _mult([1, 0, 0, 1, tx, ty], tlm)
                tm = list(tlm)
            elif op == b"Tm" and len(operands) == 6:
                tlm = [_num(v) for v in operands]
                tm = list(tlm)
            elif op == b"T*":
                tlm = _mult([1, 0, 0, 1, 0, -tl], tlm)
                tm = list(tlm)
            elif op in (b"Tj", b"TJ", b"'", b'"'):
                if op in (b"'", b'"'):
                    if op == b'"' and len(operands) >= 3:
                        tw, tc = _num(operands[0]), _num(operands[1])
                    tlm = _mult([1, 0, 0, 1, 0, -tl], tlm)
                    tm = list(tlm)
                parts = operands[-1] if op == b"TJ" and operands else (operands[-1:] if operands else [])
                start = list(tm)
                text, adv = "", 0.0
                for part in (parts if op == b"TJ" else parts):
                    if isinstance(part, (int, float)) or (not isinstance(part, (bytes, str)) and
                                                         str(part).replace(".", "", 1).lstrip("-").isdigit()):
                        adv -= _num(part) / 1000.0 * fs * th
                        continue
                    raw = _raw(part)
                    for code in font.codes(raw):
                        ch = font.char(code)
                        text += ch
                        adv += (font.width(code) / 1000.0 * fs + tc + (tw if (code == 32 and not font.two_byte) else 0)) * th
                tm = _mult([1, 0, 0, 1, adv, 0], tm)
                full = _mult(start, ctm)
                bbox = _box_of(full, min(0, adv), rise - 0.22 * fs, max(0, adv), rise + 0.78 * fs)
                ox, oy = _apply(full, 0, rise)
                # The run's size on the page (its Tm/CTM scale) and direction.
                scale = (full[2] ** 2 + full[3] ** 2) ** 0.5 * fs
                runs.append({
                    "owner": owner.key, "op": i, "page": page_index, "text": text, "bbox": [round(v, 2) for v in bbox],
                    "x": round(ox, 2), "y": round(oy, 2), "size": round(scale, 2), "adv": adv,
                    "fs": fs, "th": th, "font_name": str(fname), "font": font,
                    "upright": abs(full[1]) < 1e-3 and abs(full[2]) < 1e-3 and full[0] > 0,
                    "angle": round(math.degrees(math.atan2(full[1], full[0]))),
                    "color": [round(v, 3) for v in fill], "gs": gs, "alpha": alpha,
                    "kind": op.decode(),
                })
            elif op == b"Do" and operands and operands[0] in xobjs:
                ref = xobjs.raw_get(operands[0])
                try:
                    obj = ref.get_object()
                except Exception:
                    continue
                sub = obj.get("/Subtype")
                if sub == "/Image":
                    images.append({"owner": owner.key, "op": i, "page": page_index, "obj": obj,
                                   "idnum": getattr(ref, "idnum", None), "bbox": [round(v, 2) for v in _box_of(ctm, 0, 0, 1, 1)],
                                   "ctm": [float(v) for v in ctm][:6], "name": str(operands[0])})
                elif sub == "/Form" and depth < 4:
                    key = f"f{getattr(ref, 'idnum', None) or id(obj)}"
                    m = [_num(v) for v in (obj.get("/Matrix") or IDENTITY)]
                    if key in owners:
                        continue
                    try:
                        data = obj.get_data()
                        if len(data) > MAX_STREAM_BYTES:
                            continue
                        ops = _stream_ops(obj, writer)
                    except Exception:
                        continue
                    sub_owner = _Owner(key, obj, ops, obj.get("/Resources") or resources, False, page_index,
                                       _mult(m, ctm))
                    owners[key] = sub_owner
                    walk(sub_owner, sub_owner.base, depth + 1)

    try:
        contents = page.get_contents()
        if contents is None:
            return
        if len(contents.get_data()) > MAX_STREAM_BYTES:
            return
        ops = _stream_ops(contents, writer)
    except Exception:
        return
    key = f"p{page_index}"
    mb = page.mediabox
    owner = _Owner(key, page, ops, page.get("/Resources"), True, page_index,
                   [1, 0, 0, 1, -float(mb.left), -float(mb.bottom)])
    owners[key] = owner
    walk(owner, owner.base, 0)


def _lines(runs: list) -> list:
    """Runs grouped into printed lines (same stream, same baseline, close together)."""
    order = sorted(range(len(runs)), key=lambda k: (runs[k]["page"], runs[k]["owner"], -round(runs[k]["y"]), runs[k]["x"]))
    lines: list = []
    for k in order:
        r = runs[k]
        last = lines[-1] if lines else None
        if last:
            p = runs[last[-1]]
            if (p["page"] == r["page"] and p["owner"] == r["owner"] and r["upright"] and p["upright"]
                    and abs(p["y"] - r["y"]) <= 2.5 and -3 <= r["bbox"][0] - p["bbox"][2] <= 3 * max(r["size"], p["size"], 1)):
                last.append(k)
                continue
        lines.append([k])
    return lines


# ── deciding what changes ───────────────────────────────────────────────────
def term_list(terms: Iterable[str] | str) -> list:
    """The partner's names to take out, longest first ("Aarka Paints" before "Aarka")."""
    if isinstance(terms, str):
        terms = terms.split(",")
    return remove_terms(None, ",".join(str(t) for t in terms or []))


def _distinct(terms: list) -> list:
    """Single words long enough to spot inside handles and web names ("aarkapaints_")."""
    out = []
    for t in terms:
        for w in re.findall(r"[A-Za-z]{4,}", t):
            if w.lower() not in {"paints", "paint", "coatings", "private", "limited", "formulations"} and w.lower() not in out:
                out.append(w.lower())
    return out


def rewrite(text: str, terms: list, replacement: str) -> tuple[str, bool]:
    """(the run's text with the partner's names replaced, whether it should go
    altogether). Handles and web names built on a name go with it."""
    original = text
    words = _distinct(terms)
    # A handle or web name glued to the brand ("aarkapaints_", "@aarka.paints") goes entirely.
    for w in words:
        text = re.sub(rf"[@#]?[\w.]*{re.escape(w)}[\w.]*", lambda m: m.group(0) if m.group(0).lower() == w else "",
                      text, flags=re.I)
    for t in terms:
        text = re.sub(rf"(?<![\w]){re.escape(t)}(?![\w])", replacement, text, flags=re.I)
    if replacement:
        # "MAP MAP" when both the brand and its maker were named side by side.
        text = re.sub(rf"\b({re.escape(replacement)})(\s+\1\b)+", r"\1", text)
    # The same name in Hindi or Telugu ("आरका पेंट्स").
    text = brochure_scripts.rewrite(text, terms, replacement)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text, bool(original.strip()) and not re.search(r"[^\W_]", text)


def _city(address: str) -> str:
    m = CITY_RE.search(str(address or ""))
    return m.group(0).title() if m and m.group(0).lower() not in {"india", "telangana"} else ""


def _contact_run(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    if EMAIL_RE.search(t) or URL_RE.search(t) or GSTIN_RE.search(t):
        return True
    digits = re.sub(r"\D", "", t)
    if len(digits) >= 8 and PHONE_RE.search(t) and not re.search(r"\b(mm|kg|kgs|ltr|sq|ft)\b", t, re.I):
        return True
    return False


class Refused(ValueError):
    """A brochure this tool won't read, with the reason in words staff can act on."""


def mb(n: int) -> str:
    """Bytes as megabytes for a person: 74.3 MB."""
    return f"{n / (1024 * 1024):.1f} MB"


def pdf_start(data: bytes) -> int:
    """Where the PDF begins: '%PDF' may follow a few stray bytes (PDF readers look in the first 1 KB). -1 if it isn't a PDF."""
    return data.find(b"%PDF", 0, 1024)


def check_upload(name: str, data: bytes) -> bytes:
    """The PDF part of an upload, or Refused with why. Size is checked by the caller before the bytes are kept."""
    if not (name or "").lower().endswith(".pdf"):
        raise Refused("Upload the partner's brochure as a PDF")
    start = pdf_start(data)
    if start < 0:
        raise Refused("That file isn't a PDF. Save or export the brochure as a PDF and try again.")
    return data[start:] if start else data


def open_pdf(data: bytes):
    """pypdf's reader for the brochure, or Refused: locked with a password, too many pages, or not readable."""
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Many brochures are "locked" only against editing, with an empty password to open: that opens here.
            try:
                ok = reader.decrypt("")
            except Exception:
                ok = 0
            if not ok:
                raise Refused("This brochure is locked with a password. Ask the partner for an unlocked copy, "
                              "or open it and save a copy without the password, then try again.")
        pages = len(reader.pages)
    except Refused:
        raise
    except Exception as e:
        logger.info(f"Brochure open failed: {type(e).__name__}: {e}")
        raise Refused("Couldn't open that PDF. It may be damaged or still downloading; "
                      "open it on the computer, save a fresh copy as PDF and try again.") from e
    if pages > MAX_PAGES:
        raise Refused(f"This brochure has {pages} pages; up to {MAX_PAGES} can be rebranded at once. "
                      f"Split it into parts of {MAX_PAGES} pages or fewer and rebrand each part.")
    if pages == 0:
        raise Refused("That PDF has no pages.")
    return reader


def analyse(data: bytes, terms, replacement: str = "", company: Optional[dict] = None,
            known_marks: Iterable[str] = (), covers: Iterable[dict] = (), logo_aspect: float = 3.0,
            look: bool = True, photo_sink: Optional[list] = None) -> dict:
    """What the brochure says and shows, with the suggested change for each
    part. Nothing is changed. `company` = {name, address, phone, email,
    website} for the contact block; `known_marks` = hashes of pictures taken
    out of this partner's earlier brochures."""
    terms = term_list(terms)
    replacement = re.sub(r"\s+", " ", str(replacement or "")).strip()[:60]
    reader = open_pdf(data)
    owners, runs, images, fonts = {}, [], [], {}
    sizes = []
    for n, page in enumerate(reader.pages):
        mb = page.mediabox
        sizes.append((float(mb.width), float(mb.height)))
        _walk(reader, n, page, owners, runs, images, fonts)
    plan = _plan(reader, runs, images, sizes, terms, replacement, company or {}, set(known_marks or ()), logo_aspect)
    # Covers the partner's photos had last time (the same photo, by its bytes), and our look.
    plan["boxes"] = remembered_covers(images, sizes, covers)
    if look:
        import brochure_look
        plan["look"] = brochure_look.suggest(runs, images, sizes, plan, company or {}, _photo)
    if photo_sink is not None:
        # The photos to search for logos printed inside them (brochure_finder), less those already covered.
        import brochure_finder
        photo_sink.extend(brochure_finder.photos(images, sizes, _photo, {b["picture"] for b in plan["boxes"]}))
    return plan


def _image_hash(obj) -> str:
    data = getattr(obj, "_data", None)
    if data is None:
        try:
            data = obj.get_data()
        except Exception:
            data = b""
    return hashlib.md5(data).hexdigest()


def _thumb(obj) -> tuple[str, float]:
    """(a small PNG data URL of a picture with its transparency, its mean
    brightness 0–1 over the visible part)."""
    try:
        img = obj.decode_as_image()
        if img is None:
            return "", 0.5
        img.thumbnail((THUMB_PX, THUMB_PX))
    except Exception:
        return "", 0.5
    try:
        if img.mode not in ("RGBA", "LA"):
            img = img.convert("RGBA")
        img.thumbnail((THUMB_PX, THUMB_PX))
        rgba = img.convert("RGBA")
        px = list(rgba.getdata()) if not hasattr(rgba, "get_flattened_data") else list(rgba.get_flattened_data())
        vis = [p for p in px if p[3] > 64]
        light = (sum(0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2] for p in vis) / (255 * len(vis))) if vis else 0.5
        out = io.BytesIO()
        rgba.save(out, "PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode(), round(light, 3)
    except Exception:
        return "", 0.5


def _plan(reader, runs, images, sizes, terms, replacement, company, known, logo_aspect: float = 3.0) -> dict:
    pages = [{"n": n, "width": round(w, 2), "height": round(h, 2), "runs": [], "images": [], "blocks": []}
             for n, (w, h) in enumerate(sizes)]
    lines = _lines(runs)
    for r in runs:
        r["action"], r["new_text"], r["why"] = "keep", r["text"], ""
    # 1) Contact lines go: e-mail, website, phone, address, GSTIN; on a line, every run goes with it.
    for line in lines:
        text = " ".join(runs[k]["text"].strip() for k in line).strip()
        if not text:
            continue
        if _is_contact_line(text) or any(_contact_run(runs[k]["text"]) for k in line):
            for k in line:
                runs[k].update(action="remove", new_text="", why="contact")
    # 2) The partner's names are replaced; handles and web names built on them go.
    words = _distinct(terms)
    for r in runs:
        if r["action"] != "keep":
            continue
        new, gone = rewrite(r["text"], terms, replacement)
        if re.sub(r"\s+", " ", new).strip() != re.sub(r"\s+", " ", r["text"]).strip():
            if gone:
                r.update(action="remove", new_text="", why="name")
            else:
                r.update(action="replace", new_text=new.rstrip() + (" " if r["text"].endswith(" ") else ""), why="name")
        elif words and any(w in r["text"].lower() for w in words):
            r.update(action="remove", new_text="", why="name")
    # 3) The partner's contact block: labels ("Write to us at:"), their names and handles around their contacts.
    for p in pages:
        contact = [r for r in runs if r["page"] == p["n"] and r["why"] == "contact"]
        if not contact:
            continue
        zone = _union([r["bbox"] for r in contact])
        zone = [zone[0] - CONTACT_REACH, zone[1] - CONTACT_REACH, zone[2] + CONTACT_REACH, zone[3] + CONTACT_REACH]
        for r in runs:
            if r["page"] != p["n"] or r["action"] == "remove" or not _overlap(r["bbox"], zone):
                continue
            t = r["text"].strip()
            named = r["why"] == "name" and len(re.sub(rf"(?i){re.escape(replacement)}", "", r["new_text"]).strip(" .,-&")) < 3 \
                if replacement else r["why"] == "name"
            if LABEL_RE.match(t) or named or (HANDLE_RE.match(t) and "_" in t):
                r.update(action="remove", new_text="", why="contact")
    # 4) A court's city ("subject to Mumbai Jurisdiction") becomes the company's own.
    city = _city(company.get("address", ""))
    if city:
        for r in runs:
            if r["action"] != "remove" and JURIS_RE.search(r["new_text"]):
                m = CITY_RE.search(r["new_text"])
                if m and m.group(0).lower() != city.lower() and m.group(0).lower() not in {"india"}:
                    r.update(action="replace", new_text=r["new_text"][:m.start()] + city + r["new_text"][m.end():],
                             why=r["why"] or "jurisdiction")
    # Pictures.
    by_hash: dict = {}
    for im in images:
        im["hash"] = _image_hash(im["obj"])
        by_hash.setdefault(im["hash"], []).append(im)
    last = len(sizes) - 1
    seen_ids = set()
    for k, im in enumerate(images):
        n = im["page"]
        pw, ph = sizes[n]
        b = im["bbox"]
        area = max(0.0, (b[2] - b[0])) * max(0.0, (b[3] - b[1]))
        obj = im["obj"]
        see_through = "/SMask" in obj or "/Mask" in obj
        small = area <= LOGO_PAGE_SHARE * pw * ph
        contact_zone = [r["bbox"] for r in runs if r["page"] == n and r["why"] == "contact"]
        near_contact = small and max(b[2] - b[0], b[3] - b[1]) <= 40 and any(_overlap(b, z, 14) for z in contact_zone)
        why = ""
        if im["hash"] in known:
            why = "remembered"
        elif near_contact:
            why = "contact"
        elif small and see_through and n in (0, last) and max(b[2] - b[0], b[3] - b[1]) >= 6:
            why = "logo"
        im["id"] = f"i{k}"
        im["remove"] = bool(why)
        im["why"] = why
        thumb, light = ("", 0.5)
        if small and im["hash"] not in seen_ids:
            thumb, light = _thumb(obj)
        im["thumb"], im["light"] = thumb, light
        seen_ids.add(im["hash"])
    # Where the company's logo goes: clusters of removed logos (not contact icons).
    for p in pages:
        logos = [im for im in images if im["page"] == p["n"] and im["remove"] and im["why"] in ("logo", "remembered")]
        clusters: list = []
        for im in sorted(logos, key=lambda i: (-i["bbox"][3], i["bbox"][0])):
            for c in clusters:
                if _overlap(c["bbox"], im["bbox"], 12):
                    c["bbox"] = _union([c["bbox"], im["bbox"]])
                    c["members"].append(im)
                    break
            else:
                clusters.append({"bbox": list(im["bbox"]), "members": [im]})
        for j, c in enumerate(clusters):
            b = c["bbox"]
            lights = [m["light"] for m in c["members"] if m["thumb"]]
            light = sum(lights) / len(lights) if lights else 0.3
            # Text that stays and pictures drawn over their mark are in the way; pictures under it are not.
            order = {id(im): k for k, im in enumerate(images)}
            top = max(order[id(m)] for m in c["members"])
            kept = [r["bbox"] for r in runs if r["page"] == p["n"] and r["action"] != "remove" and r["text"].strip()] + \
                   [im["bbox"] for k, im in enumerate(images) if im["page"] == p["n"] and k > top and not im["remove"]]
            angle = _beside_angle(b, [r for r in runs if r["page"] == p["n"]])
            spot = _logo_spot(b, sizes[p["n"]], kept, logo_aspect, angle)
            # Every mark of theirs gets ours: the small ones too (a sideways icon on a spine gets a sideways logo).
            p["blocks"].append({"id": f"L{p['n']}-{j}", "kind": "logo", "box": [round(v, 2) for v in b],
                                "spot": [round(v, 2) for v in spot], "angle": angle,
                                "tone": "light" if light >= 0.72 else "dark", "on": True})
    # The company's own contacts where the partner's were.
    lines_out = contact_lines(company)
    for p in pages:
        gone = sorted((r for r in runs if r["page"] == p["n"] and r["why"] == "contact" and r["upright"]),
                      key=lambda r: (-r["y"], r["x"]))
        if not gone or not lines_out:
            continue
        sizes_ = sorted(r["size"] for r in gone)
        size = sizes_[len(sizes_) // 2]
        top = gone[0]
        zone = _union([r["bbox"] for r in gone])
        tmpl = max(gone, key=lambda r: sum(1 for o in gone if o["font"] is r["font"]))
        p["blocks"].append({"id": f"C{p['n']}", "kind": "contact", "on": True, "lines": lines_out,
                            "x": round(min(r["x"] for r in gone), 2), "y": round(top["y"], 2),
                            "size": round(size, 2), "leading": round(size * 1.55, 2),
                            "width": round(max(zone[2] - zone[0], 120), 2),
                            "color": tmpl["color"], "template": f"{tmpl['owner']}:{tmpl['op']}"})
    for r in runs:
        pages[r["page"]]["runs"].append({
            "id": f"{r['owner']}:{r['op']}", "text": r["text"], "new_text": r["new_text"], "action": r["action"],
            "why": r["why"], "bbox": r["bbox"], "size": r["size"]})
    for im in images:
        pages[im["page"]]["images"].append({
            "id": im["id"], "key": f"{im['owner']}:{im['op']}", "bbox": im["bbox"], "hash": im["hash"],
            "remove": im["remove"], "why": im["why"], "thumb": im["thumb"]})
    links = []
    for n, page in enumerate(reader.pages):
        for a in _annots(page):
            uri = _uri(a)
            if uri:
                links.append({"page": n, "uri": uri[:200], "remove": True})
    found = sum(1 for r in runs if r["action"] != "keep")
    return {"pages": pages, "links": links, "terms": terms, "replacement": replacement,
            "summary": {"pages": len(pages), "text_changes": found,
                        "pictures_out": sum(1 for im in images if im["remove"]),
                        "remembered": sum(1 for im in images if im["why"] == "remembered")}}


def _beside_angle(box, runs) -> int:
    """0, or ±90 when the text beside a mark runs up or down the page (a brochure's spine)."""
    near = [r for r in runs if r["action"] != "remove" and _overlap(r["bbox"], box, 60) and r["text"].strip()]
    if not near:
        return 0
    turned = [r.get("angle", 0) for r in near if abs(abs(r.get("angle", 0)) - 90) < 10]
    if len(turned) * 2 > len(near):
        return 90 if sum(1 for a in turned if a > 0) * 2 >= len(turned) else -90
    return 0


def _logo_spot(box, size, obstacles, aspect: float, angle: int = 0) -> list:
    """Where our logo goes in place of their mark: as tall as their mark, as wide as the logo needs (up to 3.5
    times their mark), centred on it, else starting at either end of it, never over text or pictures that stay
    and never nearer the page edge than 12 pt (or than their mark was). Sideways for a sideways mark."""
    x0, y0, x1, y1 = box
    turned = abs(angle) == 90
    lo, hi = (y0, y1) if turned else (x0, x1)              # along the logo's length
    thick = (x1 - x0) if turned else (y1 - y0)
    edge = size[1] if turned else size[0]
    floor_, ceil_ = min(lo, 12.0), edge - min(edge - hi, 12.0)
    own = hi - lo
    want = min(thick * max(aspect, 0.2), own * 3.5)
    if want <= own:
        return list(box)

    def place(a, b):
        return [x0, a, x1, b] if turned else [a, y0, b, y1]

    while want > own + 0.5:
        mid = (lo + hi) / 2
        for a in (mid - want / 2, lo, hi - want):
            a = max(floor_, min(a, ceil_ - want))
            cand = place(a, a + want)
            if a >= floor_ - 1e-6 and a + want <= ceil_ + 1e-6 and not any(_overlap(cand, o, 3) for o in obstacles):
                return cand
        want *= 0.88
    return list(box)


def contact_lines(company: dict) -> list:
    out = []
    for k in ("name", "address", "phone", "email", "website"):
        v = re.sub(r"\s+", " ", str((company or {}).get(k) or "")).strip()
        if v and v != "Hyderabad, Telangana":
            out.append(v)
    return out


def _annots(page) -> list:
    try:
        return [a.get_object() for a in (page.get("/Annots") or [])]
    except Exception:
        return []


def _uri(a) -> str:
    try:
        act = a.get("/A")
        act = act.get_object() if act is not None else None
        if act is not None and act.get("/S") == "/URI":
            return str(act.get("/URI") or "")
    except Exception:
        pass
    return ""


# ── making the new PDF ──────────────────────────────────────────────────────
def _spacer(adv: float, fs: float, th: float):
    """A TJ that moves the pen as far as the removed run did, drawing nothing."""
    from pypdf.generic import ArrayObject, FloatObject
    if not fs or not th:
        return ArrayObject([])
    return ArrayObject([FloatObject(round(-adv * 1000.0 / (fs * th), 3))])


def _string(raw: bytes):
    from pypdf.generic import ByteStringObject
    return ByteStringObject(raw)


def _ascii(text: str) -> str:
    return (text.replace("–", "-").replace("—", "-").replace("•", "|").replace("’", "'").replace("‘", "'")
            .replace("“", '"').replace("”", '"').replace("₹", "Rs ").replace(" ", " "))


def _wrap(text: str, width: float, measure) -> list:
    words, out, cur = text.split(" "), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if cur and measure(trial) > width:
            out.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        out.append(cur)
    return out


def build(data: bytes, decisions: dict, logos: dict, title: str = "", known_terms: Iterable[str] = ()) -> tuple[bytes, dict]:
    """The rebranded PDF and a report. `decisions` (from the review):
        runs:   {run id: {"action": keep|replace|remove, "text": str}}
        images: {picture id: bool remove}
        blocks: [{kind: logo, page, box, tone, on} | {kind: contact, page, lines, x, y, size, leading, width,
                  color, template, on}]
        boxes:  [{page, box:[x0,y0,x1,y1], fill:"#rrggbb"|"", patch:data URL|"", logo:""|light|dark}]
        links:  bool, take out links to web / e-mail (default True)
        drop_pages: [page numbers from 0]
    `logos` = {"dark": png bytes, "light": png bytes}."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, ContentStream, NameObject

    reader = open_pdf(data)
    writer = PdfWriter(clone_from=reader)
    owners, runs, images, fonts = {}, [], [], {}
    sizes = []
    for n, page in enumerate(writer.pages):
        mb = page.mediabox
        sizes.append((float(mb.width), float(mb.height)))
        _walk(writer, n, page, owners, runs, images, fonts)
    run_by = {f"{r['owner']}:{r['op']}": r for r in runs}
    for k, im in enumerate(images):
        im["id"] = f"i{k}"
    want_runs = dict((decisions or {}).get("runs") or {})
    want_imgs = (decisions or {}).get("images") or {}
    report = {"replaced": 0, "removed": 0, "redrawn": 0, "pictures_out": 0, "links_out": 0, "boxes": 0}
    look = (decisions or {}).get("look") if isinstance((decisions or {}).get("look"), dict) else {}
    # The partner's codes (ASL 01 + APC) take ours, in whatever each line now says.
    code_set = look.get("codes") if isinstance(look.get("codes"), dict) else {}
    if code_set.get("on") and code_set.get("pairs"):
        import brochure_look
        pairs = [p for p in code_set["pairs"][:20] if isinstance(p, dict) and p.get("on", True)]
        for rid, r in run_by.items():
            want = want_runs.get(rid) if isinstance(want_runs.get(rid), dict) else {"action": "keep"}
            if want.get("action") == "remove":
                continue
            base = str(want.get("text") or "") if want.get("action") == "replace" else r["text"]
            new = brochure_look.apply_codes(base, pairs)
            if new != base:
                want_runs[rid] = {"action": "replace", "text": new}
                report["codes"] = report.get("codes", 0) + 1
    edits: dict = {}            # owner key -> {op index: [new (operands, op) ...]}
    fallback: list = []         # text to draw in Helvetica: {page, x, y, size, text, color}
    for rid, want in want_runs.items():
        r = run_by.get(rid)
        if not r or not isinstance(want, dict):
            continue
        action = want.get("action")
        new = str(want.get("text") or "")[:400]
        operands, op = owners[r["owner"]].ops[r["op"]]
        if action == "replace" and new.strip() and new != r["text"]:
            raw = r["font"].encode(new) or r["font"].encode(_ascii(new))
            if raw is not None:
                if op == b"TJ":
                    edits.setdefault(r["owner"], {})[r["op"]] = [([_string(raw)], b"Tj")]
                else:
                    edits.setdefault(r["owner"], {})[r["op"]] = [(list(operands[:-1]) + [_string(raw)], op)]
                report["replaced"] += 1
                continue
            segs = _segments(new, _same_style(r, owners[r["owner"]], fonts))
            if segs:
                pre = []
                if op == b"'":
                    pre = [([], b"T*")]
                elif op == b'"':
                    pre = [(list(operands[:1]), b"Tw"), (list(operands[1:2]), b"Tc"), ([], b"T*")]
                edits.setdefault(r["owner"], {})[r["op"]] = pre + _segment_ops(segs, r["font_name"], r["fs"])
                report["replaced"] += 1
                continue
            fallback.append(r | {"new": new})
            report["redrawn"] += 1
            action = "remove"
        if action == "remove":
            spacer = [([_spacer(r["adv"], r["fs"], r["th"])], b"TJ")]
            if op == b"'":
                spacer = [([], b"T*")] + spacer
            elif op == b'"':
                spacer = [(list(operands[:1]), b"Tw"), (list(operands[1:2]), b"Tc"), ([], b"T*")] + spacer
            edits.setdefault(r["owner"], {})[r["op"]] = spacer
            report["removed"] += 1
    gone_marks = []
    for im in images:
        if want_imgs.get(im["id"]):
            edits.setdefault(im["owner"], {})[im["op"]] = []
            report["pictures_out"] += 1
            gone_marks.append(_image_hash(im["obj"]))
    # New text in the brochure's own font goes at the end of the stream it belongs to.
    additions: dict = {}
    overlays: dict = {}
    for b in (decisions or {}).get("blocks") or []:
        if not isinstance(b, dict) or not b.get("on"):
            continue
        n = int(_num(b.get("page"), -1))
        if not 0 <= n < len(sizes):
            continue
        if b.get("kind") == "logo":
            box = [_num(v) for v in (b.get("box") or [])][:4]
            spot = [_num(v) for v in (b.get("spot") or [])][:4]
            if len(spot) == 4 and spot[2] > spot[0] and spot[3] > spot[1]:
                overlays.setdefault(n, []).append({"logo": "light" if b.get("tone") == "light" else "dark", "box": spot,
                                                   "angle": _turn(b.get("angle"))})
            elif len(box) == 4:
                overlays.setdefault(n, []).append({"logo": "light" if b.get("tone") == "light" else "dark", "box": box,
                                                   "widen": True})
        elif b.get("kind") == "contact":
            _contact_block(b, n, run_by, owners, additions, overlays, fonts)
    for r in fallback:
        _draw_text(r, run_by, owners, [(r["x"], r["y"], r["new"].rstrip())], r["size"], r["color"],
                   additions, overlays, r["page"], fonts)
    covers_used: list = []
    # Paint buckets made black first (brochure_bucket), so a cover healed over the bucket's label is made from the
    # black bucket, and a logo on it prints white.
    for im in images:                                  # as the partner's photo was, to know it again next time
        if not im.get("hash0") and any(isinstance(b, dict) and b.get("mode") == "black"
                                       for b in (decisions or {}).get("boxes") or []):
            im["hash0"] = _image_hash(im["obj"])
    blackened = _blacken_buckets((decisions or {}).get("boxes") or [], images, sizes, report)
    for b in ((decisions or {}).get("boxes") or [])[:MAX_BOXES]:
        if not isinstance(b, dict):
            continue
        n = int(_num(b.get("page"), -1))
        box = [_num(v) for v in (b.get("box") or [])][:4]
        if not 0 <= n < len(sizes) or len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
            continue
        patch = str(b.get("patch") or "")
        raw = b""
        logo = b.get("logo")
        under = _box_picture(b, box, n, images)
        if b.get("mode") == "black":
            patch = ""
        elif under and under["id"] in blackened and b.get("mode") in ("heal", "blur"):
            # On a bucket made black: the cover is made from the black bucket, not the white one the screen saw.
            patch = ""
            raw = _photo_patch(under, box, b["mode"], blackened[under["id"]])
            if logo == "dark" and _brightness_under(under, box, blackened[under["id"]]) < 0.45:
                logo = "light"
        elif not patch and b.get("mode") in ("heal", "blur") and b.get("picture"):
            # A cover remembered from the partner's earlier brochure (same photo): made here from the photo itself.
            im = next((i for i in images if i["id"] == b["picture"]), None)
            raw = _photo_patch(im, box, b["mode"]) if im else b""
        if patch or raw or b.get("fill") or b.get("mode") == "flat":
            overlays.setdefault(n, []).append({"cover": {"box": box, "fill": str(b.get("fill") or ""), "patch": patch,
                                                         "raw": raw}})
        if logo in ("light", "dark"):
            overlays.setdefault(n, []).append({"logo": logo, "box": _inset(box, 0.12), "angle": _turn(b.get("angle")),
                                               "alpha": max(0.2, min(1.0, _num(b.get("opacity"), 1.0)))})
        covers_used.append(_cover_memory(b, box, n, images))
        report["boxes"] += 1
    # Write the edited streams.
    for key, owner in owners.items():
        ed, add = edits.get(key), additions.get(key)
        if not ed and not add:
            continue
        ops = []
        for i, item in enumerate(owner.ops):
            if ed and i in ed:
                ops.extend(ed[i])
            else:
                ops.append(item)
        if add:
            ops = [([], b"q")] + ops + [([], b"Q")] + add
        cs = ContentStream(None, writer)
        cs.operations = ops
        if owner.is_page:
            owner.obj.replace_contents(cs)
        else:
            owner.obj.set_data(cs.get_data())
    # Our look: the logo at the top of the inside pages.
    mk = look.get("marks") or {}
    if mk.get("on") and logos:
        if "grey" not in logos and logos.get("dark"):
            logos = {**logos, "grey": recolor(logos["dark"], (128, 128, 128))}
        for m in (mk.get("pages") or [])[:MAX_PAGES]:
            n = int(_num((m or {}).get("page"), -1)) if isinstance(m, dict) else -1
            box = [_num(v) for v in (m.get("box") or [])][:4] if n >= 0 else []
            if m and m.get("on") and 0 <= n < len(sizes) and len(box) == 4 and box[2] > box[0] and box[3] > box[1]:
                overlays.setdefault(n, []).append({"logo": "light" if m.get("tone") == "light" else "grey", "box": box})
                report["page_marks"] = report.get("page_marks", 0) + 1
    # Drawn on top: logos, cover boxes, text the font couldn't hold.
    for n, items in overlays.items():
        _overlay(writer.pages[n], sizes[n], items, logos)
    # MAP's gold tab on every inside page.
    if mk.get("on") and mk.get("tab", True) and len(sizes) > 2:
        import brochure_look
        for n in range(1, len(sizes) - 1):
            brochure_look.page_tab(writer.pages[n], sizes[n], n)
        report["page_tabs"] = len(sizes) - 2
    # Links to the partner's site / e-mail.
    if (decisions or {}).get("links", True):
        for page in writer.pages:
            annots = page.get("/Annots")
            if not annots:
                continue
            keep = ArrayObject()
            for a in annots:
                ao = a.get_object()
                if _uri(ao):
                    report["links_out"] += 1
                    for key in ("/A", "/PA"):           # the object lingers unreferenced: empty it too
                        if key in ao:
                            del ao[key]
                else:
                    keep.append(a)
            page[NameObject("/Annots")] = keep
    import brochure_look
    cover, back = look.get("cover") or {}, look.get("back") or {}
    by_id = {im["id"]: im for im in images if im.get("idnum")}
    # Only pages we will really draw count: no logo or no usable picture = their page stays.
    our_cover = bool(logos) and bool(cover.get("on")) and cover.get("picture") in by_id
    our_back = bool(logos) and bool(back.get("on")) and back.get("picture") in by_id
    drops = {int(_num(x, -1)) for x in (decisions or {}).get("drop_pages") or []}
    if our_cover and cover.get("replace"):
        drops.add(0)                                    # their cover goes; ours comes in its place
    if our_back and back.get("replace") and len(sizes) > 1:
        drops.add(len(sizes) - 1)
    drop = sorted(drops, reverse=True)
    if len([n for n in drop if 0 <= n < len(writer.pages)]) >= len(writer.pages) and not (our_cover or our_back):
        drop = drop[1:]                                 # never an empty brochure
    for n in drop:
        if 0 <= n < len(writer.pages) and (len(writer.pages) > 1 or our_cover or our_back):
            writer.remove_page(n)
    if our_cover or our_back:
        made = brochure_look.apply(writer, look, images, sizes, logos)
        report["look"] = {"cover": made[0], "back": made[1]}
    _scrub_hidden(writer, title)
    try:
        writer.compress_identical_objects(remove_identicals=False, remove_orphans=True)
    except Exception:
        pass
    out = io.BytesIO()
    writer.write(out)
    pdf = out.getvalue()
    own = [str(x) for x in (back.get("lines") or [])] + [str(back.get("link") or "")] + \
          [str(x) for b in (decisions or {}).get("blocks") or [] if isinstance(b, dict) for x in (b.get("lines") or [])]
    report["remaining"] = still_mentions(pdf, known_terms, own)
    import brochure_print
    report["print"] = brochure_print.checks(images, sizes, len(writer.pages),
                                            {k for k, v in want_imgs.items() if v})
    report["marks"] = sorted(set(gone_marks))
    report["covers"] = [c for c in covers_used if c]
    return pdf, report


def _invert(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    if abs(det) < 1e-12:
        return None
    return [d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det]


def _inset(box, share):
    w, h = box[2] - box[0], box[3] - box[1]
    return [box[0] + w * share, box[1] + h * share, box[2] - w * share, box[3] - h * share]


def _style(font) -> str:
    """"Poppins-Regular" from "/DNJHMC+Poppins-Regular": the same face whatever subset it came in."""
    return font.base.lstrip("/").split("+")[-1].lower()


def _same_style(t, owner, fonts) -> list:
    """(font name, Font) pairs in the stream's resources that are the run's own face (its subset first): a
    brochure often embeds the same weight twice, each subset holding different letters."""
    out = [(t["font_name"], t["font"])]
    want = _style(t["font"])
    try:
        fdict = owner.resources["/Font"].get_object()
    except Exception:
        return out
    for name in fdict:
        if str(name) == t["font_name"]:
            continue
        ref = fdict.raw_get(name)
        key = getattr(ref, "idnum", None) or id(ref)
        if fonts is not None and key in fonts:
            f = fonts[key]
        else:
            try:
                f = Font(ref.get_object())
            except Exception:
                continue
            if fonts is not None:
                fonts[key] = f
        if f.ok and want and _style(f) == want:
            out.append((str(name), f))
    return out


def _segments(text: str, cands: list) -> Optional[list]:
    """[(font name, Font, bytes)]: the text split into runs each of the candidate fonts can draw, staying in
    one font as long as it can; None when some letter is in none of them (curly quotes and dashes are tried
    as plain ones)."""
    for attempt in (text, _ascii(text)):
        segs: list = []
        for ch in attempt:
            cur = segs[-1] if segs else None
            if cur and cur[1].encode(ch) is not None:
                cur[2] += cur[1].encode(ch)
                continue
            hit = next(((n, f) for n, f in cands if f.encode(ch) is not None), None)
            if hit is None:
                segs = None
                break
            segs.append([hit[0], hit[1], bytearray(hit[1].encode(ch))])
        if segs:
            return [(n, f, bytes(b)) for n, f, b in segs]
    return None


def _segment_ops(segs: list, home: str, fs) -> list:
    """Tf / Tj operations drawing the segments, ending back in the run's own font."""
    from pypdf.generic import FloatObject, NameObject
    ops, cur = [], home
    for name, _, raw in segs:
        if name != cur:
            ops.append(([NameObject(name), FloatObject(fs)], b"Tf"))
            cur = name
        ops.append(([_string(raw)], b"Tj"))
    if cur != home:
        ops.append(([NameObject(home), FloatObject(fs)], b"Tf"))
    return ops


def _draw_text(t, run_by, owners, placed, size, color, additions, overlays, n, fonts=None) -> None:
    """Lines of new text ([(x, y, text)] in page space, x/y = baseline start):
    in a font the brochure already uses in that stream when one holds every
    letter (the template run's own first), else in Helvetica on top. With a
    width, lines wrap (each next line one leading lower)."""
    from pypdf.generic import FloatObject, NameObject
    owner = owners.get(t["owner"]) if t is not None else None
    if owner is not None and t["upright"]:
        base = owner.base
        scale = (base[0] ** 2 + base[1] ** 2) ** 0.5
        inv = _invert(base)
        if inv is not None and abs(base[1]) < 1e-6 and abs(base[2]) < 1e-6 and scale > 1e-6:
            cands = _same_style(t, owner, fonts)
            encoded = [(x, y, _segments(txt, cands)) for x, y, txt in placed]
            if all(e[2] for e in encoded):
                s_local = size / scale
                ops = [([], b"q"), ([FloatObject(c) for c in color], b"rg")]
                if t.get("gs"):
                    ops.append(([NameObject(t["gs"])], b"gs"))
                ops.append(([], b"BT"))
                for x, y, segs in encoded:
                    lx, ly = _apply(inv, x, y)
                    ops.append(([NameObject(segs[0][0]), FloatObject(1)], b"Tf"))
                    ops.append(([FloatObject(round(v, 4)) for v in (s_local, 0, 0, s_local, lx, ly)], b"Tm"))
                    ops += _segment_ops(segs, segs[0][0], 1)
                ops += [([], b"ET"), ([], b"Q")]
                additions.setdefault(t["owner"], []).extend(ops)
                return
    plain = plain_font(t["font"] if t is not None else None)
    for x, y, txt in placed:
        overlays.setdefault(n, []).append({"text": {"x": x, "y": y, "size": size, "text": txt, "font": plain,
                                                    "color": color, "upright": True,
                                                    "alpha": (t or {}).get("alpha", 1.0)}})


FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts" / "brochure"


def plain_font(font) -> str:
    """The reportlab font to draw new text in when the brochure's own (subset) font lacks a letter: the same
    face from assets/fonts/brochure when it is there (Poppins, which Aarka's brochures use; SIL OFL), else
    Helvetica."""
    if font is None:
        return "Helvetica"
    face = font.base.lstrip("/").split("+")[-1]
    if not re.fullmatch(r"[A-Za-z0-9-]{1,60}", face or ""):
        return "Helvetica"
    path = FONT_DIR / f"{face}.ttf"
    if not path.is_file():
        return "Helvetica"
    name = f"brochure-{face}"
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    try:
        pdfmetrics.getFont(name)
    except KeyError:
        try:
            pdfmetrics.registerFont(TTFont(name, str(path)))
        except Exception:
            return "Helvetica"
    return name


def _measure(t, run_by, size):
    """Width of a string at `size`, in the template's font when it holds it, else the font it will be drawn in."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    font = t["font"] if t is not None else None
    plain = plain_font(font)

    def measure(s):
        raw = font.encode(_ascii(s)) if font is not None else None
        if raw is None:
            return stringWidth(s if plain != "Helvetica" else _ascii(s), plain, size)
        return sum(font.width(c) for c in font.codes(raw)) / 1000.0 * size
    return measure


def _contact_block(b, n, run_by, owners, additions, overlays, fonts=None) -> None:
    """The company's contact lines where the partner's were."""
    lines = [re.sub(r"\s+", " ", str(x)).strip()[:200] for x in (b.get("lines") or []) if str(x).strip()][:12]
    if not lines:
        return
    size = max(4.0, min(_num(b.get("size"), 9.0), 40.0))
    leading = max(size, min(_num(b.get("leading"), size * 1.5), size * 4))
    width = max(60.0, _num(b.get("width"), 240.0))
    x, y = _num(b.get("x")), _num(b.get("y"))
    color = [max(0.0, min(1.0, _num(v))) for v in (b.get("color") or [0, 0, 0])][:3]
    if len(color) != 3:
        color = [0.0, 0.0, 0.0]
    t = run_by.get(str(b.get("template") or ""))
    measure = _measure(t, run_by, size)
    wrapped = [w for ln in lines for w in _wrap(ln, width, measure)]
    placed = [(x, y - k * leading, w) for k, w in enumerate(wrapped)]
    _draw_text(t, run_by, owners, placed, size, color, additions, overlays, n, fonts)


def _hex_color(s: str):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(s or "").strip())
    if not m:
        return None
    v = m.group(1)
    return tuple(int(v[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _overlay(page, size, items, logos) -> None:
    from pypdf import PdfReader
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    w, h = size
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    for it in items:                         # covers first, then logos and text on top
        if "cover" not in it:
            continue
        x0, y0, x1, y1 = it["cover"]["box"]
        patch = it["cover"]["patch"]
        raw = it["cover"].get("raw") or b""
        m = None if raw else re.match(r"data:image/(png|jpeg|jpg|webp);base64,(.+)$", patch or "", re.S)
        if m:
            try:
                raw = base64.b64decode(m.group(2))
            except Exception:
                raw = b""
        if raw and len(raw) <= MAX_PATCH_BYTES:
            try:
                c.drawImage(ImageReader(io.BytesIO(raw)), x0, y0, x1 - x0, y1 - y0, mask="auto")
                continue
            except Exception:
                pass
        col = _hex_color(it["cover"]["fill"]) or (1, 1, 1)
        c.setFillColorRGB(*col)
        c.rect(x0, y0, x1 - x0, y1 - y0, stroke=0, fill=1)
    for it in items:
        if "logo" in it:
            raw = logos.get(it["logo"]) or logos.get("dark")
            if not raw:
                continue
            x0, y0, x1, y1 = it["box"]
            img = ImageReader(io.BytesIO(raw))
            iw, ih = img.getSize()
            # An icon-only spot (the partner's mark was square) widens about its centre so a wide
            # logo stays readable: up to 3.5 times its own width.
            if it.get("widen") and (x1 - x0) / max(y1 - y0, 1e-6) < iw / ih:
                cx, want = (x0 + x1) / 2, min((y1 - y0) * iw / ih, (x1 - x0) * 3.5)
                x0, x1 = cx - want / 2, cx + want / 2
            angle = it.get("angle") or 0
            bw, bh = (y1 - y0, x1 - x0) if abs(angle) == 90 else (x1 - x0, y1 - y0)
            if abs(angle) not in (0, 90):            # a turned logo on a cover: fit it inside the box when turned
                rad = math.radians(abs(angle))
                k = min((x1 - x0) / (iw * math.cos(rad) + ih * math.sin(rad)),
                        (y1 - y0) / (iw * math.sin(rad) + ih * math.cos(rad)))
                bw, bh = iw * k, ih * k
            scale = min(bw / iw, bh / ih)
            dw, dh = iw * scale, ih * scale
            c.saveState()
            c.setFillAlpha(it.get("alpha", 1.0))
            c.translate((x0 + x1) / 2, (y0 + y1) / 2)
            if angle:
                c.rotate(angle)
            c.drawImage(img, -dw / 2, -dh / 2, dw, dh, mask="auto")
            c.restoreState()
        elif "text" in it:
            t = it["text"]
            c.setFillColorRGB(*[max(0.0, min(1.0, _num(v))) for v in (t.get("color") or [0, 0, 0])[:3]])
            face = t.get("font") or "Helvetica"
            c.setFillAlpha(max(0.0, min(1.0, _num(t.get("alpha"), 1.0))))
            c.setFont(face, max(3.0, min(_num(t["size"], 9), 72)))
            c.drawString(_num(t["x"]), _num(t["y"]), _ascii(str(t["text"])) if face == "Helvetica" else str(t["text"]))
    c.showPage()
    c.save()
    over = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
    mb = page.mediabox
    if float(mb.left) or float(mb.bottom):
        from pypdf import Transformation
        page.merge_transformed_page(over, Transformation().translate(float(mb.left), float(mb.bottom)))
    else:
        page.merge_page(over)


def _turn(v) -> int:
    """A logo's turn in degrees, -90 to 90 (anticlockwise is positive)."""
    return int(max(-90, min(90, round(_num(v)))))


def _photo(obj, side: int = 1600):
    """A picture as an RGB Pillow image, at most `side` pixels: a JPEG is decoded at a reduced scale (draft),
    so a 30 MB brochure's photos stay light on the server."""
    from PIL import Image
    filters = obj.get("/Filter")
    names = [str(f) for f in (filters if isinstance(filters, list) else [filters])] if filters is not None else []
    img = None
    if names == ["/DCTDecode"]:
        try:
            img = Image.open(io.BytesIO(obj._data if getattr(obj, "_data", None) else obj.get_data()))
            img.draft("RGB", (side, side))
            if img.mode == "CMYK" and "/Decode" in obj:      # an inverted CMYK JPEG
                from PIL import ImageChops
                img = ImageChops.invert(img)
            img = img.convert("RGB")
        except Exception:
            img = None
    if img is None:
        img = obj.decode_as_image()
        if img is None:
            return None
        img = img.convert("RGB")
    img.thumbnail((side, side))
    return img


def _picture_under(images, box):
    """The picture the box sits on (the one drawn last that holds its centre)."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    under = [i for i in images if i["bbox"][0] <= cx <= i["bbox"][2] and i["bbox"][1] <= cy <= i["bbox"][3]]
    return under[-1] if under else None


def _rel(box, frame) -> list:
    fw, fh = max(frame[2] - frame[0], 1e-6), max(frame[3] - frame[1], 1e-6)
    return [round((box[0] - frame[0]) / fw, 5), round((box[1] - frame[1]) / fh, 5),
            round((box[2] - frame[0]) / fw, 5), round((box[3] - frame[1]) / fh, 5)]


def _cover_memory(b, box, n, images) -> Optional[dict]:
    """How a cover sits on its photo, to put the same cover on the same photo in the partner's next brochure."""
    im = _picture_under([i for i in images if i["page"] == n], box)
    mode = b.get("mode") if b.get("mode") in ("heal", "blur", "flat", "black") else ("flat" if b.get("fill") else "heal")
    if not im:
        return None
    return {"hash": im.get("hash0") or _image_hash(im["obj"]), "rel": _rel(box, im["bbox"]), "mode": mode,
            "fill": str(b.get("fill") or "")[:9], "logo": b.get("logo") if b.get("logo") in ("light", "dark") else "",
            "angle": _turn(b.get("angle")), "opacity": max(0.2, min(1.0, _num(b.get("opacity"), 1.0)))}


def remembered_covers(images, sizes, covers) -> list:
    """Covers from the partner's earlier brochures for the photos this one shares with them."""
    by_hash: dict = {}
    for c in covers or []:
        if isinstance(c, dict) and c.get("hash"):
            by_hash.setdefault(c["hash"], []).append(c)
    out = []
    for im in images:
        for c in by_hash.get(im.get("hash") or "", []):
            f, r = im["bbox"], c.get("rel") or [0, 0, 0, 0]
            fw, fh = f[2] - f[0], f[3] - f[1]
            box = [round(f[0] + r[0] * fw, 2), round(f[1] + r[1] * fh, 2), round(f[0] + r[2] * fw, 2), round(f[1] + r[3] * fh, 2)]
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                continue
            out.append({"page": im["page"], "box": box, "mode": c.get("mode") or "heal", "fill": c.get("fill") or "",
                        "patch": "", "picture": im["id"], "logo": c.get("logo") or "", "angle": c.get("angle") or 0,
                        "opacity": c.get("opacity") or 1.0, "remembered": True})
    return out[:MAX_BOXES]


def heal_pixels(img):
    """Each pixel blended from the box's own edges (as lib/patches.js heal): a smooth fill that follows the light
    and colour around it. RGB Pillow image in and out."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    h, w = a.shape[:2]
    fx = (np.arange(w) / max(w - 1, 1))[None, :, None]
    fy = (np.arange(h) / max(h - 1, 1))[:, None, None]
    hz = a[:, :1, :] * (1 - fx) + a[:, -1:, :] * fx
    vt = a[:1, :, :] * (1 - fy) + a[-1:, :, :] * fy
    wh = 1 / (np.minimum(fx, 1 - fx) + 0.05)
    wv = 1 / (np.minimum(fy, 1 - fy) + 0.05)
    out = (hz * wh + vt * wv) / (wh + wv)
    # The grain of what is around it (brushed metal, a plaster wall), so the fill isn't a smooth, flat patch: the
    # fine detail of the box's border, as fine noise of the same strength (always the same for the same picture).
    ring = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    if len(ring) > 8:
        smooth = np.stack([np.convolve(ring[:, ch], np.ones(5) / 5, mode="same") for ch in range(3)], axis=1)
        grain = float(np.clip((ring - smooth)[2:-2].std(), 0, 40))
        if grain > 0.5:
            rng = np.random.default_rng(len(ring))
            noise = rng.normal(0, grain, size=(h, w, 1))
            edge = np.minimum(np.minimum(fx, 1 - fx) * w, np.minimum(fy, 1 - fy) * h)
            out = out + noise * np.clip(edge / 3.0, 0, 1)        # none at the very edge: it meets the photo exactly
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGB")


def _box_picture(b, box, n, images):
    """The picture a cover box is on: the one it names, else the one under it on its page."""
    if b.get("picture"):
        im = next((i for i in images if i["id"] == b["picture"]), None)
        if im:
            return im
    return _picture_under([i for i in images if i["page"] == n], box)


def _pixels(im, box, size) -> tuple:
    """A box on the page as (left, top, right, bottom) pixels of the picture under it, through the picture's own
    placement (a turned or flipped photo too)."""
    W, H = size
    a, b, c, d, e, f = (im.get("ctm") or [0] * 6)[:6] if len(im.get("ctm") or []) == 6 else (0,) * 6
    det = a * d - b * c
    if abs(det) < 1e-9:
        fr = im["bbox"]
        a, b, c, d, e, f = fr[2] - fr[0], 0, 0, fr[3] - fr[1], fr[0], fr[1]
        det = a * d
    us, vs = [], []
    for x, y in ((box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])):
        x, y = x - e, y - f
        us.append((d * x - c * y) / det)
        vs.append((-b * x + a * y) / det)
    clamp = lambda v: max(0.0, min(1.0, v))      # noqa: E731
    return (int(clamp(min(us)) * W), int((1 - clamp(max(vs))) * H), int(clamp(max(us)) * W) + 1,
            int((1 - clamp(min(vs))) * H) + 1)


def _blacken_buckets(boxes, images, sizes, report) -> dict:
    """The paint buckets marked "black" repainted black inside their photos (the picture itself is replaced, so
    every place it is printed shows the black bucket): {picture id: the new RGB image}."""
    import brochure_bucket
    from PIL import Image
    from pypdf.generic import NameObject, NumberObject
    want: dict = {}
    for b in boxes[:MAX_BOXES]:
        if not isinstance(b, dict) or b.get("mode") != "black":
            continue
        n = int(_num(b.get("page"), -1))
        box = [_num(v) for v in (b.get("box") or [])][:4]
        if not 0 <= n < len(sizes) or len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
            continue
        im = _box_picture(b, box, n, images)
        if im is not None:
            # By the picture itself: one photo drawn in several places is made black once, all its boxes together.
            want.setdefault(id(im["obj"]), (im, []))[1].append((im, box))
    done: dict = {}
    for _, (im, bxs) in list(want.items())[:MAX_PAGES]:
        try:
            img = _photo(im["obj"], BUCKET_SIDE)
            if img is None:
                continue
            m = None
            for place, box in bxs:
                one = brochure_bucket.mask(img, _pixels(place, box, img.size))
                if one is not None:
                    from PIL import ImageChops
                    m = one if m is None else ImageChops.lighter(m, one)
            if m is None:
                continue
            new = brochure_bucket.blacken(img, m)
            buf = io.BytesIO()
            new.save(buf, "JPEG", quality=92)
            obj = im["obj"]
            for k in ("/DecodeParms", "/Decode", "/Mask"):
                if k in obj:
                    del obj[k]
            obj[NameObject("/Filter")] = NameObject("/DCTDecode")
            obj[NameObject("/ColorSpace")] = NameObject("/DeviceRGB")
            obj[NameObject("/BitsPerComponent")] = NumberObject(8)
            obj[NameObject("/Width")] = NumberObject(new.size[0])
            obj[NameObject("/Height")] = NumberObject(new.size[1])
            obj._data = buf.getvalue()
            if hasattr(obj, "decoded_self"):
                obj.decoded_self = None
            for other in images:                       # every place the picture is drawn
                if other["obj"] is obj:
                    done[other["id"]] = new
            report["buckets"] = report.get("buckets", 0) + 1
        except Exception as e:
            logger.warning(f"Bucket recolour skipped: {e}")
    return done


def _brightness_under(im, box, img) -> float:
    try:
        from PIL import ImageStat
        crop = img.convert("L").crop(_pixels(im, box, img.size))
        return ImageStat.Stat(crop).mean[0] / 255.0 if crop.size[0] and crop.size[1] else 0.7
    except Exception:
        return 0.7


def _photo_patch(im, box, mode: str, img=None) -> bytes:
    """A cover made from the photo under it (heal or blur), as PNG / JPEG bytes. `img`: the photo as it now is."""
    from PIL import ImageFilter
    try:
        img = img if img is not None else _photo(im["obj"])
        if img is None:
            return b""
        f = im["bbox"]
        W, H = img.size
        sx = lambda x: (x - f[0]) / max(f[2] - f[0], 1e-6) * W      # noqa: E731
        sy = lambda y: (f[3] - y) / max(f[3] - f[1], 1e-6) * H      # noqa: E731
        crop = img.crop((int(sx(box[0])), int(sy(box[3])), max(int(sx(box[2])), int(sx(box[0])) + 2),
                         max(int(sy(box[1])), int(sy(box[3])) + 2)))
        if mode == "blur":
            pad = 8
            wide = img.crop((max(0, int(sx(box[0])) - pad), max(0, int(sy(box[3])) - pad),
                             min(W, int(sx(box[2])) + pad), min(H, int(sy(box[1])) + pad)))
            wide = wide.filter(ImageFilter.GaussianBlur(max(4, min(crop.size) // 6)))
            out_img = wide.resize(crop.size)
            fmt = "JPEG"
        else:
            out_img = heal_pixels(crop.filter(ImageFilter.GaussianBlur(1))).filter(ImageFilter.GaussianBlur(0.6))
            fmt = "PNG"
        buf = io.BytesIO()
        out_img.save(buf, fmt, **({"quality": 88} if fmt == "JPEG" else {}))
        return buf.getvalue()
    except Exception:
        return b""


def _scrub_hidden(writer, title: str) -> None:
    """Metadata, editors' private data, the tagged-text tree and outline titles
    can all carry the partner's name; none of it is needed to show the pages."""
    from pypdf.generic import NameObject
    root = writer._root_object
    for key in ("/Metadata", "/StructTreeRoot", "/PieceInfo", "/Outlines", "/Names", "/OpenAction", "/AA"):
        if key in root:
            if key == "/Names":
                names = root[key].get_object()
                for sub in ("/JavaScript", "/EmbeddedFiles"):
                    if sub in names:
                        del names[sub]
                continue
            del root[key]
    if "/MarkInfo" in root:
        del root["/MarkInfo"]
    for obj in list(_all_objects(writer)):
        for key in ("/Metadata", "/PieceInfo", "/LastModified", "/StructParents", "/StructParent"):
            try:
                if key in obj:
                    del obj[key]
            except Exception:
                pass
    writer._info = None
    writer.add_metadata({"/Title": str(title or "Brochure")[:120], "/Producer": "CRM", "/Creator": "CRM"})
    try:
        root[NameObject("/PageMode")] = NameObject("/UseNone")
    except Exception:
        pass


def _all_objects(writer):
    from pypdf.generic import DictionaryObject, StreamObject
    for obj in writer._objects:
        try:
            o = obj.get_object() if obj is not None else None
        except Exception:
            continue
        if isinstance(o, (DictionaryObject, StreamObject)):
            yield o


def still_mentions(pdf: bytes, terms: Iterable[str], own: Iterable[str] = ()) -> list:
    """[{page, text}] lines of the new PDF that still name the partner or
    carry a contact (e-mail, website): what the reviewer should look at.
    Our own website / e-mail (`own`) are left out."""
    from pypdf import PdfReader
    terms = term_list(terms) if terms else []
    words = _distinct(terms)
    mine = {m.group(0).lower().removeprefix("www.") for v in own or () for m in
            re.finditer(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:www\.)?[\w-]+(?:\.[\w-]+)+", str(v or ""))}
    out = []
    try:
        reader = PdfReader(io.BytesIO(pdf))
    except Exception:
        return out
    for n, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception:
            continue
        for line in text.splitlines():
            low = line.lower()
            if any(w in low for w in words) or brochure_scripts.rewrite(line, terms, "\x00") != line:
                out.append({"page": n, "text": line.strip()[:160]})
                continue
            if mine and any(m in low for m in mine):
                low = low.replace("www.", "")
                for m in mine:
                    low = low.replace(m, "")
            if EMAIL_RE.search(low) or re.search(r"\bwww\.|https?://", low, re.I):
                out.append({"page": n, "text": line.strip()[:160]})
    return out[:60]


def recolor(png: bytes, rgb=(255, 255, 255)) -> bytes:
    """A one-colour copy of a logo (its transparency kept): white for dark backgrounds."""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    solid = Image.new("RGBA", im.size, rgb + (255,))
    solid.putalpha(im.getchannel("A"))
    out = io.BytesIO()
    solid.save(out, "PNG")
    return out.getvalue()
