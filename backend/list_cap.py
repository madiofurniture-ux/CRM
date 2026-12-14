"""The list-cap guard (docs/PERFORMANCE.md "Lists that stop short").

Lists are read whole and filtered in the browser, so each list read stops at a fixed number of rows (3,000 for the
make_crud lists). Before this guard a list that reached its limit simply ended, and nobody could tell the rest of
the records were missing. Now the read asks for one row more than the limit: when that extra row is there, the
answer is cut back to the limit and carries two headers the website reads to say so on the page:

- `X-List-Truncated: true`
- `X-List-Limit: <the limit>`

The body stays a plain JSON list, so every caller that reads the list keeps working unchanged. Salesforce and
Dynamics 365 never cut a list silently either (Dynamics shows "5000+" on a very large count); paging on the server
(build plan session 4) replaces this cut for Leads.
"""
import logging

logger = logging.getLogger(__name__)

TRUNCATED_HEADER = "X-List-Truncated"
LIMIT_HEADER = "X-List-Limit"
EXPOSE_HEADERS = [TRUNCATED_HEADER, LIMIT_HEADER]


def cut(rows: list, limit: int) -> tuple:
    """(the rows to send, whether any were left out). `rows` is what the read returned when it asked for limit + 1."""
    if len(rows) > limit:
        return rows[:limit], True
    return rows, False


def mark(response, limit: int, truncated: bool, what: str = "") -> None:
    """Put the cut-off headers on `response` (a fastapi Response, or None when a route is called as a plain
    function in a test). A list that was not cut gets no headers."""
    if not truncated:
        return
    logger.warning("List %s reached its limit of %s rows; the rest were left out", what or "?", limit)
    if response is not None:
        response.headers[TRUNCATED_HEADER] = "true"
        response.headers[LIMIT_HEADER] = str(limit)


async def read(cursor, limit: int, response=None, what: str = "") -> list:
    """Read at most `limit` rows from a Motor cursor and mark `response` when more were there."""
    rows, truncated = cut(await cursor.to_list(limit + 1), limit)
    mark(response, limit, truncated, what)
    return rows
