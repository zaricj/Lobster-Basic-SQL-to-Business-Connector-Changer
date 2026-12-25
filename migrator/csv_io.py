"""CSV input and failure report."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import consts


def load_csv_data(csv_filepath: Path, delimiter: str) -> list[dict[str, str]]:
    """Load profile rows (ProfileName, ProfileEditURL, ...) from a CSV file."""
    # utf-8-sig strips the BOM that Excel adds; plain UTF-8 files are read unchanged
    csv.field_size_limit(sys.maxsize)
    with open(csv_filepath, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def log_failed_profile(
    filename: str, profile_name: str, reason: str, profile_url: str
) -> None:
    """Append a single failed profile record to a CSV file."""
    output_dir = consts.DATA_DIR / "Failed"
    output_dir.mkdir(exist_ok=True)
    output_file = output_dir / filename

    file_exists = output_file.exists()

    # Collapse newlines, tabs and repeated spaces
    reason = " ".join(str(reason).split())

    with open(output_file, "a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        if not file_exists:
            writer.writerow(["ProfileName", "Reason", "ProfileEditURL"])
        writer.writerow([profile_name, reason, profile_url])


def get_files_in_folder(
    folder: str | Path, file_pattern: str = "*.csv"
) -> list[Path]:
    folder_path = Path(folder)
    pattern = file_pattern if file_pattern.startswith("*") else f"*{file_pattern}"
    return list(folder_path.glob(pattern))
