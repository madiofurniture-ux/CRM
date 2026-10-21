"""Does a masked record still show a hidden amount? Used by the privacy-mask tests.

Searching str(record) for the digits (as those tests did) also matched random ids and timestamps that happen to
contain them (a uuid with "5000" in it), so the tests failed now and then for no reason. This looks at what can
actually reveal the figure: any number field equal to it, or the figure written in any text, but not digits that are
part of an id, a timestamp or a longer number."""
import re


def shows_amount(obj, amount) -> bool:
    figure = re.compile(r"(?<![\w.\-])" + re.escape(str(int(amount))) + r"(?:\.0+)?(?![\w\-])")
    if isinstance(obj, bool):
        return False
    if isinstance(obj, (int, float)):
        return float(obj) == float(amount)
    if isinstance(obj, str):
        return bool(figure.search(obj))
    if isinstance(obj, dict):
        return any(shows_amount(v, amount) for v in obj.values())
    if isinstance(obj, (list, tuple, set)):
        return any(shows_amount(v, amount) for v in obj)
    return False
