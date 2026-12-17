"""Faster JSON responses.

FastAPI turns every plain dict or list a route returns into JSON-safe values with
`jsonable_encoder` before the response class writes it out. That walk copies the
whole payload in pure Python and was most of the time spent sending big lists
(all quotations, all customers): about 0.5 s of CPU for 3,000 quotations on a
full core, several seconds on the small hosted server.

`install()` lets such content go straight to `SafeJSONResponse`, which writes it
with `json.dumps` and a small `default` for the few non-JSON types the CRM stores
(dates, decimals, sets, ids, enums, bytes). Anything else, or a NaN, falls back to
the old path, so the bytes sent are the same as before.
"""
import datetime
import decimal
import enum
import json
import uuid

import fastapi.routing
from fastapi.encoders import jsonable_encoder


class _Unknown(TypeError):
    """A value the fast path doesn't know; the caller falls back to jsonable_encoder."""


def _decimal(value: decimal.Decimal):
    # Same as fastapi.encoders.decimal_encoder.
    if value.as_tuple().exponent >= 0:
        return int(value)
    return float(value)


def _default(value):
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, datetime.timedelta):
        return value.total_seconds()
    if isinstance(value, decimal.Decimal):
        return _decimal(value)
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (set, frozenset)):
        return list(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, bytes):
        return value.decode()
    raise _Unknown(type(value).__name__)


def dumps(content) -> bytes:
    """Starlette JSONResponse's own settings. Raises ValueError on NaN and TypeError on unknown types."""
    return json.dumps(content, ensure_ascii=False, allow_nan=False, indent=None, separators=(",", ":"),
                      default=_default).encode("utf-8")


class Raw:
    """Content a route returned, not yet made JSON-safe. Only SafeJSONResponse reads it."""
    __slots__ = ("content",)

    def __init__(self, content):
        self.content = content


_original_serialize = fastapi.routing.serialize_response


async def _serialize_response(*, field=None, response_content=None, include=None, exclude=None, by_alias=True,
                              exclude_unset=False, exclude_defaults=False, exclude_none=False, is_coroutine=True):
    if (field is None and type(response_content) in (dict, list) and include is None and exclude is None
            and not (exclude_unset or exclude_defaults or exclude_none)):
        return Raw(response_content)
    return await _original_serialize(field=field, response_content=response_content, include=include,
                                     exclude=exclude, by_alias=by_alias, exclude_unset=exclude_unset,
                                     exclude_defaults=exclude_defaults, exclude_none=exclude_none,
                                     is_coroutine=is_coroutine)


def install():
    """Only for apps whose every route answers with SafeJSONResponse (tests/test_fast_json.py checks this)."""
    fastapi.routing.serialize_response = _serialize_response


def unwrap(content):
    """(fast bytes or None, content made JSON-safe the old way when the fast path can't take it)."""
    if not isinstance(content, Raw):
        return None, content
    try:
        return dumps(content.content), None
    except (TypeError, ValueError):
        return None, jsonable_encoder(content.content)
