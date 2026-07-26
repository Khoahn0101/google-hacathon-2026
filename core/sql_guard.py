"""Runtime SQL guardrails for NL-to-SQL and ad-hoc BigQuery execution.

Prompt rules are not enough: every query that reaches BigQuery must pass here.
"""
from __future__ import annotations

import re

DEFAULT_LIMIT = 500

# Blocked as whole-word tokens (case-insensitive). SELECT/WITH are allowed.
_BLOCKED = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|MERGE|TRUNCATE|DROP|CREATE|ALTER|REPLACE|"
    r"GRANT|REVOKE|EXECUTE|CALL|EXPORT|LOAD|COPY|"
    r"SCRIPT|BEGIN|COMMIT|ROLLBACK|DECLARE|SET\s+@"
    r")\b",
    re.IGNORECASE,
)

_LIMIT_RE = re.compile(r"\bLIMIT\s+\d+\b", re.IGNORECASE)
_LEADING_WS_COMMENTS = re.compile(
    r"^(\s|--[^\n]*\n|/\*.*?\*/)*",
    re.DOTALL,
)


class SqlGuardError(ValueError):
    """Raised when SQL fails validation and must not be executed."""


def strip_comments(sql: str) -> str:
    """Remove /* */ and -- line comments (naive but sufficient for guard checks)."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    return no_line


def validate_sql(sql: str, max_limit: int = DEFAULT_LIMIT) -> str:
    """Validate and normalize a single SELECT/WITH query.

    Returns cleaned SQL with an enforced LIMIT <= max_limit.
    Raises SqlGuardError on rejection.
    """
    if not sql or not str(sql).strip():
        raise SqlGuardError("Empty SQL")

    cleaned = strip_comments(str(sql)).strip().rstrip(";").strip()
    if not cleaned:
        raise SqlGuardError("Empty SQL after stripping comments")

    # Multi-statement: any remaining semicolon is a hard reject.
    if ";" in cleaned:
        raise SqlGuardError("Multi-statement SQL is not allowed")

    if _BLOCKED.search(cleaned):
        raise SqlGuardError("Only read-only SELECT queries are allowed")

    # After leading whitespace, must start with SELECT or WITH.
    head = cleaned.lstrip()
    if not re.match(r"^(SELECT|WITH)\b", head, re.IGNORECASE):
        raise SqlGuardError("Query must start with SELECT or WITH")

    # Enforce / cap LIMIT.
    match = _LIMIT_RE.search(cleaned)
    if match:
        num = int(re.search(r"\d+", match.group(0)).group(0))
        if num > max_limit:
            cleaned = _LIMIT_RE.sub(f"LIMIT {max_limit}", cleaned, count=1)
    else:
        cleaned = f"{cleaned.rstrip()}\nLIMIT {max_limit}"

    return cleaned
