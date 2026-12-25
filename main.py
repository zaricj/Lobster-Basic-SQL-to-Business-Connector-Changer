"""Automates migration of Lobster Data channel profiles from the 'Basic SQL'
input agent to 'Business Connector', writes the corresponding .properties
SQL configuration files, and updates source structure node delimiters from
',' to ';' via the Lobster web UI (Playwright).
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

import consts
from migrator.csv_io import get_files_in_folder, load_csv_data
from migrator.logging_setup import setup_logging
from migrator.orchestration import run

logger = logging.getLogger(__name__)


def main() -> None:
    setup_logging(consts.LOG_DIR, consts.LOG_FILE)
    load_dotenv(consts.ENV_FILEPATH)

    lobster_user = os.getenv("LOB_USER")
    lobster_pass = os.getenv("LOB_PASS")

    if not lobster_user or not lobster_pass:
        logger.error(
            "Error: Extraction of authentication data failed from the environment."
        )
        return

    total_failed = 0

    with sync_playwright() as playwright:
        if not consts.MULTI_FILE_RUN:
            profiles = load_csv_data(consts.CSV_FILENAME, ";")
            logger.info("=====  Starting script in single file run mode =====")
            logger.info(f"Loaded {len(profiles)} profile records from {consts.CSV_FILENAME}")
            total_failed = run(playwright, lobster_user, lobster_pass, profiles, consts.CSV_FILENAME)
        else:
            logger.info("=====  Starting script in multi file run mode =====")
            csv_files = get_files_in_folder(consts.DATA_DIR)
            logger.info(f"Loaded {len(csv_files)} CSV files...")
            for file in csv_files:
                profiles = load_csv_data(file, ";")
                logger.info(f"Loaded {len(profiles)} profile records from {file}")
                total_failed += run(playwright, lobster_user, lobster_pass, profiles, file)

    if total_failed == 0:
        logger.info("===== Script execution finished successfully. =====")
    else:
        logger.warning(
            f"===== Script execution finished with {total_failed} failed/skipped profile(s). ====="
        )


if __name__ == "__main__":
    main()
