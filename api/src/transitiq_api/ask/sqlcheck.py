"""Accept one read-only SELECT over the public gold tables, or refuse it with a reason (D-040).

This is the first of three walls; the read-only role (no rights outside gold, no writes) and a
READ ONLY transaction with a statement timeout are the other two, so a query that slipped
past this parser still could not change or read anything private.
"""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp

from transitiq_api.ask.catalog import ALLOWED

MAX_SQL_CHARS = 4000
# functions that run SQL text, touch files or the server, sleep, or change settings
BLOCKED_FUNC = re.compile(
    r"^(pg_|lo_|dblink|current_setting|set_config|query_to_xml|query_to_xml_and_xmlschema|"
    r"cursor_to_xml|table_to_xml|schema_to_xml|database_to_xml|txid_|nextval|setval|"
    r"currval|has_.*_privilege|copy|version$)",
    re.IGNORECASE,
)
WRITES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Merge,
)
TABLE_FUNCS = (exp.ExplodingGenerateSeries, exp.Unnest, exp.GenerateSeries)


class UnsafeSql(ValueError):
    """The query is not a single read-only SELECT over the allowed tables."""


def check_sql(sql: str) -> str:
    """The query text to run (trimmed, no trailing semicolon) or UnsafeSql."""
    text = (sql or "").strip()
    text = re.sub(r"^```(?:sql)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    text = text.rstrip(";").strip()
    if not text:
        raise UnsafeSql("empty query")
    if len(text) > MAX_SQL_CHARS:
        raise UnsafeSql("query too long")
    try:
        statements = [s for s in sqlglot.parse(text, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSql(f"could not parse the query: {str(exc).splitlines()[0][:200]}") from exc
    if len(statements) != 1:
        raise UnsafeSql("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSql(f"only SELECT is allowed, not {tree.key.upper()}")
    if tree.find(exp.Into):
        raise UnsafeSql("SELECT INTO is not allowed")
    if tree.find(exp.Lock):
        raise UnsafeSql("locking clauses are not allowed")
    for node in tree.walk():
        if isinstance(node, WRITES):
            raise UnsafeSql(f"{node.key.upper()} is not allowed")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if isinstance(table.this, TABLE_FUNCS):
            continue
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeSql("table functions are not allowed")
        name, schema = table.name.lower(), (table.db or "").lower()
        if table.catalog:
            raise UnsafeSql("cross-database references are not allowed")
        if not schema and name in ctes:
            continue
        if schema == "gold" and name in ALLOWED:
            continue
        shown = f"{schema}.{name}" if schema else name
        raise UnsafeSql(f"table {shown} is not one of the public gold tables")
    for func in tree.find_all(exp.Anonymous):
        if BLOCKED_FUNC.match(func.name or ""):
            raise UnsafeSql(f"function {func.name} is not allowed")
    return text
