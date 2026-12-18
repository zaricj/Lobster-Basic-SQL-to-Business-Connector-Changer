import csv
import math
from pathlib import Path


def split_csv(input_file, number_of_parts, delimiter=";"):
    input_file = Path(input_file)

    with open(input_file, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)

        header = next(reader)
        rows = list(reader)

    total_rows = len(rows)
    rows_per_file = math.ceil(total_rows / number_of_parts)

    print(f"Total rows: {total_rows}")
    print(f"Splitting into {number_of_parts} parts")
    print(f"Rows per file: {rows_per_file}")

    for batch_no in range(number_of_parts):
        start = batch_no * rows_per_file
        end = start + rows_per_file

        chunk = rows[start:end]

        if not chunk:
            break

        output_file = input_file.with_name(
            f"{input_file.stem}-Batch{batch_no + 1}{input_file.suffix}"
        )

        with open(output_file, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, delimiter=delimiter)

            # Keep header
            writer.writerow(header)

            # Write chunk rows
            writer.writerows(chunk)

        print(f"Created {output_file.name} with {len(chunk)} data rows")


if __name__ == "__main__":
    csv_input_file = "data/LOG/NESISNCT01-LOG.csv"
    split_csv(input_file=csv_input_file, number_of_parts=8)
