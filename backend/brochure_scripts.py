"""The partner's name written in an Indian script (docs/BROCHURE_REBRAND.md "Names in Hindi or Telugu").

A partner's brochure can print its name in Hindi (Devanagari) or Telugu ("आरका पेंट्स"), which a search for
"Aarka" never finds. Each word in those scripts is read out loud into its consonants (आरका → vowel, r, k), the
partner's names the same way (Aarka → vowel, r, k), and words that sound the same are the partner's name.

Devanagari and Telugu share one layout (Telugu = Devanagari + 0x300), so one table serves both. Pure functions.
"""
from __future__ import annotations

import re

# Devanagari block offsets → the consonant they sound as ("" = a vowel sign or mark, not counted).
_CONSONANTS = {
    0x15: "k", 0x16: "k", 0x17: "g", 0x18: "g", 0x19: "n",
    0x1A: "c", 0x1B: "c", 0x1C: "j", 0x1D: "j", 0x1E: "n",
    0x1F: "t", 0x20: "t", 0x21: "d", 0x22: "d", 0x23: "n",
    0x24: "t", 0x25: "t", 0x26: "d", 0x27: "d", 0x28: "n", 0x29: "n",
    0x2A: "p", 0x2B: "f", 0x2C: "b", 0x2D: "b", 0x2E: "m",
    0x2F: "y", 0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "l", 0x35: "v",
    0x36: "s", 0x37: "s", 0x38: "s", 0x39: "h",
    0x58: "k", 0x59: "k", 0x5A: "g", 0x5B: "j", 0x5C: "d", 0x5D: "d", 0x5E: "f", 0x5F: "y",
}
_NASAL = {0x01, 0x02}                     # chandrabindu, anusvara: an n before the next consonant
_VOWELS = set(range(0x05, 0x15)) | {0x60, 0x61, 0x72, 0x73, 0x74, 0x75, 0x76, 0x77}
_BLOCKS = (0x0900, 0x0C00)                # Devanagari, Telugu
INDIC = re.compile(r"[ऀ-ॿఀ-౿]")
_WORD = re.compile(r"[ऀ-ॿఀ-౿]+")
GENERIC = {"paints", "paint", "coatings", "coating", "private", "limited", "pvt", "ltd", "formulations", "industries"}


def _squash(s: str) -> str:
    """Doubled consonants once (tt → t), y and h inside a word dropped (they come and go between spellings)."""
    s = re.sub(r"(.)\1+", r"\1", s)
    return s[:1] + re.sub(r"[yh]", "", s[1:])


def indic_sound(word: str) -> str:
    """'आरका' → 'Vrk': V when the word starts with a vowel, then its consonants."""
    out = []
    for i, ch in enumerate(word):
        cp = ord(ch)
        base = next((b for b in _BLOCKS if b <= cp < b + 0x80), None)
        if base is None:
            continue
        off = cp - base
        if off in _VOWELS:
            if i == 0:
                out.append("V")
        elif off in _NASAL:
            out.append("n")
        elif off in _CONSONANTS:
            out.append(_CONSONANTS[off])
    return _squash("".join(out))


def latin_sound(word: str) -> str:
    """'Aarka' → 'Vrk', 'Heuristic' → 'hrstk', 'Paints' → 'pnts'."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return ""
    lead = "V" if w[0] in "aeiou" else ""
    for a, b in (("ph", "f"), ("ch", "c"), ("sh", "s"), ("th", "t"), ("kh", "k"), ("gh", "g"), ("dh", "d"),
                 ("bh", "b"), ("ck", "k"), ("qu", "k"), ("q", "k"), ("x", "ks"), ("z", "j"), ("w", "v")):
        w = w.replace(a, b)
    w = re.sub(r"t(?=io)", "s", w)          # -tion sounds -shun
    w = re.sub(r"c(?=[eiy])", "s", w)
    w = w.replace("c", "k")
    return _squash(lead + re.sub(r"[aeiou]", "", w))


def name_sounds(terms) -> tuple[set, set]:
    """(how the partner's own names sound, how the generic words with them sound: "Paints")."""
    brand, generic = set(), set()
    for t in terms or []:
        for w in re.findall(r"[A-Za-z]{3,}", str(t)):
            s = latin_sound(w)
            if len(s) >= 3:
                (generic if w.lower() in GENERIC else brand).add(s)
    return brand, generic - brand


def rewrite(text: str, terms, replacement: str) -> str:
    """The text with the partner's name in Hindi / Telugu replaced (and "Paints" in that script after it taken
    out). Text without those scripts comes back as it was."""
    if not INDIC.search(text or ""):
        return text
    brand, generic = name_sounds(terms)
    if not brand:
        return text
    out, last, after_name = [], 0, False
    for m in _WORD.finditer(text):
        sound = indic_sound(m.group(0))
        between = text[last:m.start()]
        if sound in brand:
            out.append(between + replacement)
            after_name = True
        elif after_name and sound in generic and not between.strip():
            out.append("")                  # "आरका पेंट्स" → "MAP": the generic word goes with the name
            after_name = False
        else:
            out.append(between + m.group(0))
            after_name = False
        last = m.end()
    out.append(text[last:])
    return "".join(out)
