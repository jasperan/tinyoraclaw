"""Shared helper for normalising Oracle LOB values to plain strings.

The async thin driver returns CLOB columns as ``oracledb.AsyncLOB`` objects
that must be awaited to read, but depending on driver configuration the same
column can arrive as a plain ``str``. This helper handles both cases so the
service row-mappers don't each carry their own copy.
"""

import oracledb


async def read_lob(val):
    """Read a LOB value to a string, or return it unchanged if already a str/None."""
    if val is None:
        return None
    if isinstance(val, (oracledb.AsyncLOB,)):
        return await val.read()
    if hasattr(val, "read") and not isinstance(val, str):
        result = val.read()
        if hasattr(result, "__await__"):
            return await result
        return result
    return val
