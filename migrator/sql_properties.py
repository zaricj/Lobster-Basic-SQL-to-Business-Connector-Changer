"""Business Connector .properties generation."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import consts
from migrator.exceptions import SqlPlaceholderSkippedError

logger = logging.getLogger(__name__)


def format_business_connector_sql_properties_file(
    profile_name: str,
    db_alias: str,
    statements: list[str],
    sql_empty_value: str,
    line_ending: str = "\n",
    skip_on_at_placeholder: bool = consts.SKIP_PROFILES_WITH_SQL_PLACEHOLDERS,
) -> str:
    """Format a database alias and SQL statements for a Business Connector .properties file.

    If `skip_on_at_placeholder` is True and any SQL statement contains '@', raises
    `SqlPlaceholderSkippedError` so the caller can skip the profile. Otherwise,
    normalizes parameter placeholders into `@<number>:<type>@` (with numbers >= 100).
    """
    if not db_alias or not db_alias.strip():
        raise ValueError("db_alias cannot be empty")
    if "\n" in db_alias or "\r" in db_alias:
        raise ValueError("db_alias must be on one line")
    if not statements:
        raise ValueError("At least one SQL statement is required")

    for index, sql in enumerate(statements):
        if not isinstance(sql, str) or not sql.strip():
            raise ValueError(f"SQL statement {index} cannot be empty")
        if skip_on_at_placeholder and "@" in sql:
            raise SqlPlaceholderSkippedError(
                f"SQL statement {index} contains '@' placeholder; skipping profile '{profile_name}'."
            )

    valid_types = "ifrdtlvbxs"
    variable_base = 100
    quoted_re = re.compile(r"""(['"])\s*(@[^@\s]*@)\s*\1""")
    placeholder_re = re.compile(r"@\s*(\d+)\s*(?::\s*([A-Za-z])\s*)?@")

    def fix_placeholder(m: re.Match) -> str:
        number, ptype = int(m.group(1)), (m.group(2) or "s").lower()
        if ptype not in valid_types:
            raise ValueError(f"Unsupported placeholder type '{ptype}' in @{number}:{ptype}@")
        if number < variable_base:
            number += variable_base - 1
        return f"@{number}:{ptype}@"

    lines: list[str] = [f"# {profile_name}\n", f"db_alias={db_alias.strip()}", ""]

    for index, sql in enumerate(statements):
        normalized = sql.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        normalized = convert_line_comments_to_block(normalized)
        normalized = sanitize_latin1_text(normalized)
        normalized = placeholder_re.sub(fix_placeholder, quoted_re.sub(r"\2", normalized))
        sql_lines = normalized.split("\n")

        if len(sql_lines) == 1:
            lines.append(f"select.{index}={sql_lines[0]}")
        else:
            continued_lines = [
                f"{line} \\" if not line.endswith("\\") else line
                for line in sql_lines[:-1]
            ]
            continued_lines.append(sql_lines[-1])
            lines.append(f"select.{index}={line_ending.join(continued_lines)}")

    cleaned_empty_value = sql_empty_value.strip() if sql_empty_value else ""
    if cleaned_empty_value:
        lines.append("")
        lines.append("# Dummy record when SQL statement returns no rows")
        lines.append(f"empty.0={cleaned_empty_value}")

    return line_ending.join(lines)


def sanitize_latin1_text(text: str) -> str:
    """Replace common non-ISO-8859-1 characters with closest Latin-1/ASCII equivalents."""
    for src, dst in consts.LATIN1_REPLACEMENTS.items():
        text = text.replace(src, dst)
    return text


def convert_line_comments_to_block(sql: str) -> str:
    """Convert SQL '--' line comments into '/* ... */' comments on the same line,
    while leaving '--' inside single-quoted string literals untouched.
    """
    out: list[str] = []
    in_single_quote = False
    in_block_comment = False
    i = 0
    n = len(sql)

    while i < n:
        ch = sql[i]
        two = sql[i : i + 2]

        if in_block_comment:
            if two == "*/":
                in_block_comment = False
                out.append("*/")
                i += 2
            else:
                out.append(ch)
                i += 1
            continue

        if in_single_quote:
            out.append(ch)
            if two == "''":
                out.append("'")
                i += 2
            elif ch == "'":
                in_single_quote = False
                i += 1
            else:
                i += 1
            continue

        if ch == "'":
            in_single_quote = True
            out.append(ch)
            i += 1
        elif two == "/*":
            in_block_comment = True
            out.append("/*")
            i += 2
        elif two == "--":
            eol = sql.find("\n", i + 2)
            if eol == -1:
                comment_body = sql[i + 2 :]
                i = n
            else:
                comment_body = sql[i + 2 : eol]
                i = eol  # preserve '\n'

            if not comment_body.strip():
                out.append("/* */")
            elif comment_body.startswith(" "):
                out.append(f"/*{comment_body} */")
            else:
                out.append(f"/* {comment_body} */")
        else:
            out.append(ch)
            i += 1

    return "".join(out)


def write_business_connector_properties_file(
    properties_filename: str,
    properties_content: str,
    target_dir: str | Path,
    encoding: str = "iso-8859-1",
) -> Path:
    """Write formatted Business Connector config content to a .properties file."""
    if not properties_filename or not properties_filename.strip():
        raise ValueError("properties_filename cannot be empty")

    clean_name = Path(properties_filename.strip()).name.replace("*", "")
    if not clean_name.endswith(".properties"):
        clean_name = f"{clean_name}.properties"

    output_dir = Path(target_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / clean_name
    with open(output_path, "w", encoding=encoding, errors="backslashreplace", newline="") as f:
        f.write(properties_content)

    logger.info(f"Wrote Business Connector config to {output_path}")
    return output_path


def to_lobster_config_path(
    saved_config_path: Path,
    relative_base_dir: str = consts.LOBSTER_SQL_REL_DIR,
) -> str:
    """Convert a saved config path into Lobster's ./conf/SQL/<filename> path."""
    clean_base = relative_base_dir.rstrip("/")
    return f"{clean_base}/{saved_config_path.name}"
