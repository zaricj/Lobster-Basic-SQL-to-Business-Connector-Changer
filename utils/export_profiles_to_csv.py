from __future__ import annotations

import argparse
import csv
from pathlib import Path
import re
import xml.etree.ElementTree as ET

PROFILE_URL_PREFIX = "https://nesis002/_data/mod.profiles/"
CSV_HEADERS = ["ProfileName", "SQLQuery", "DBAlias", "ProfileEditURL"]


def format_business_connector_sql_config(
    db_alias: str,
    statements: list[str],
    line_ending: str = "\n",
) -> str:
    """Format a database alias and SQL statements for a Business Connector config file."""
    if not db_alias or not db_alias.strip():
        raise ValueError("db_alias cannot be empty")
    if "\n" in db_alias or "\r" in db_alias:
        raise ValueError("db_alias must be on one line")
    if not statements:
        raise ValueError("At least one SQL statement is required")

    lines: list[str] = [f"db_alias={db_alias.strip()}"]

    for index, sql in enumerate(statements):
        if not isinstance(sql, str) or not sql.strip():
            raise ValueError(f"SQL statement {index} cannot be empty")

        normalized = sql.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        # Ensure every '\' is followed by a single newline (avoiding double newlines if already broken)
        broken_sql = re.sub(r"\\(?!\n)", f"\\{line_ending}", normalized)
        lines.append(f"select.{index}={broken_sql}")

    return line_ending.join(lines)


def _extract_first_text(root: ET.Element, tag_name: str) -> str:
    """Equivalent to //<tag_name>/text() for the first matching element."""
    elem = root.find(f".//{tag_name}")
    if elem is None or elem.text is None:
        return ""
    return elem.text


def extract_profile_row(xml_path: Path) -> dict[str, str]:
    tree = ET.parse(xml_path)
    root = tree.getroot()

    profile_name = xml_path.stem
    sql_query = _extract_first_text(root, "source_sql")
    db_alias = _extract_first_text(root, "source_alias")
    profile_id = _extract_first_text(root, "id").strip()

    profile_edit_url = f"{PROFILE_URL_PREFIX}{profile_id}" if profile_id else ""

    return {
        "ProfileName": profile_name,
        "SQLQuerry": sql_query,
        "DBAlias": db_alias,
        "ProfileEditURL": profile_edit_url,
    }


def export_xml_folder_to_csv(
    input_dir: Path,
    output_csv: Path,
    recursive: bool = False,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> int:
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    pattern = "**/*.xml" if recursive else "*.xml"
    xml_files = sorted(
        (p for p in input_dir.glob(pattern) if p.is_file()),
        key=lambda p: p.name.lower(),
    )

    output_csv.parent.mkdir(parents=True, exist_ok=True)

    # newline="" is required by Python's csv module so embedded newlines are not altered
    with output_csv.open("w", encoding=encoding, newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=CSV_HEADERS,
            delimiter=delimiter,
            quotechar='"',
            quoting=csv.QUOTE_MINIMAL,
        )
        writer.writeheader()

        for xml_file in xml_files:
            row = extract_profile_row(xml_file)
            writer.writerow(row)

    return len(xml_files)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract profile fields from XML files into a semicolon-delimited CSV."
    )
    parser.add_argument("input_dir", type=Path, help="Folder containing XML profile files")
    parser.add_argument("output_csv", type=Path, help="Path for the output CSV file")
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Search subdirectories for XML files as well",
    )
    parser.add_argument(
        "--delimiter",
        default=";",
        help="CSV field delimiter (default: ';')",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Output CSV file encoding (default: 'utf-8')",
    )

    args = parser.parse_args()
    count = export_xml_folder_to_csv(
        input_dir=args.input_dir,
        output_csv=args.output_csv,
        recursive=args.recursive,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )
    print(f"Processed {count} XML file(s) -> {args.output_csv}")


if __name__ == "__main__":
    main()