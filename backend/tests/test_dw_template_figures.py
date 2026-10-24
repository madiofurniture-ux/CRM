"""MADIO's Doors & Windows template (Windows Quotation Template, Oct 2026) figure for figure: the exact area is
billed (W×H / 90,000 × qty × rate, not a rounded one), the discount comes off the subtotal, GST @ 18% is on the
taxable value and the transport, and the net payable ROUNDS DOWN to the hundred (ROUNDDOWN(total, -2)).
A 32-window sample (synthetic names; sizes and MFG rates as quoted) nets ₹19,46,700 on the sheet."""
import lifecycle as lc

# (width mm, height mm, MFG ₹/sft) of the sample's 32 windows.
SAMPLE = [
    (2145, 2130, 945), (1800, 1200, 1075), (2115, 2130, 950), (2436, 1890, 945),
    (2430, 1890, 945), (2115, 2130, 950), (1800, 1200, 1075), (2115, 2130, 950),
    (2115, 1800, 985), (2400, 1890, 945), (2400, 1950, 940), (2400, 1950, 940),
    (2400, 1950, 940), (1800, 1200, 1075), (2115, 1800, 985), (1800, 1200, 1075),
    (1800, 1200, 1075), (1800, 2200, 980), (1800, 1200, 1075), (1800, 1200, 1075),
    (1800, 1200, 1075), (1800, 1200, 1075), (1800, 2100, 975), (1800, 1200, 1075),
    (1800, 1200, 1075), (1800, 1200, 1075), (1800, 1200, 1075), (1800, 1200, 1075),
    (1800, 2100, 990), (1800, 1200, 1075), (1800, 1200, 1075), (1800, 1200, 1075)]


def _lines():
    out = []
    for w, h, mfg in SAMPLE:
        line = {"dim_unit": "mm", "w": w, "h": h, "qty": 1, "rate": lc.markup_rate(mfg, 1.6)}
        out.append(lc.calc_line(line))
    return out


def test_the_template_sample_to_the_rupee():
    lines = _lines()
    sub = lc.lines_subtotal(lines)
    assert sub == 1806471.11                                   # the sheet's 1,806,471.112; the old 2-decimal area gave .92
    assert round(sum(l["sft"] for l in lines), 2) == 1130.11
    t = lc.quote_total(sub, 0, 18, 24000, 100, tax_transport=True, discount_pct=10, round_mode="down")
    assert (t["discount"], t["value"], t["tax_total"]) == (180647.11, 1625824.0, 296968.32)
    assert (t["grand_total"], t["round_off"]) == (1946700, -92.32)       # the sheet: -92.32, 1,946,700


def test_round_down_and_nearest_differ_only_when_asked():
    down = lc.quote_total(1000000, 0, 18, 0, 100, round_mode="down")      # 1,180,000 exactly: untouched
    assert down["grand_total"] == 1180000 and down["round_off"] == 0
    assert lc.quote_total(100460, 0, 0, 0, 100, round_mode="down")["grand_total"] == 100400
    assert lc.quote_total(100460, 0, 0, 0, 100)["grand_total"] == 100500          # nearest, as every other division
    assert lc.quote_total(100450, 0, 0, 0, 0, round_mode="down")["grand_total"] == 100450   # no step: exact
