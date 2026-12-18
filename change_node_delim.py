"""Automates migration of Lobster Data channel profiles from the 'Basic SQL'
input agent to 'Business Connector', writes the corresponding .properties
SQL configuration files, and updates source structure node delimiters from
',' to ';' via the Lobster web UI (Playwright/Firefox).
"""

from __future__ import annotations

import csv
import logging
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PWTimeoutError
from playwright.sync_api import expect, sync_playwright

import consts

if TYPE_CHECKING:
    from playwright.sync_api import Page, Playwright


class SqlPlaceholderSkippedError(Exception):
    """Raised when a SQL statement contains '@' placeholders and skipping is enabled."""


# --------------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------------


def setup_logging(directory: Path, filename: Path) -> logging.Logger:
    """Configure and return the module logger."""
    directory.mkdir(exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s: %(message)s",
        datefmt="%d-%m-%Y %H:%M:%S",
        handlers=[
            logging.FileHandler(filename),
            logging.StreamHandler(),
        ],
    )
    return logging.getLogger(__name__)


logger = setup_logging(consts.LOG_DIR, consts.LOG_FILE)

# --------------------------------------------------------------------------------
# Data loading
# --------------------------------------------------------------------------------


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


# --------------------------------------------------------------------------------
# Checkers & Safeguards
# --------------------------------------------------------------------------------

def match_server(profiles: list[dict[str, str]], server_url: str) -> bool:
    """Check whether the first 10 profiles belong to the specified server."""

    if not profiles or not server_url.strip():
        return False

    raw = server_url.strip().lower()
    host = urlparse(raw if "://" in raw else f"//{raw}").hostname

    if not host:
        return False

    # Check the first 10 rows of the CSV file's 'ProfileEditURL' column, if the hostname matches the server
    for profile_row in profiles[:10]:
        edit_url = profile_row.get("ProfileEditURL", "").strip()
        edit_host = urlparse(edit_url if "://" in edit_url else f"//{edit_url}").hostname

        if host != edit_host:
            return False

    return True


# --------------------------------------------------------------------------------
# Lobster UI interactions
# --------------------------------------------------------------------------------


def dismiss_news_card_popup(page: Page, timeout_ms: int = consts.POPUP_TIMEOUT_MS) -> None:
    """Dismiss the Lobster 'news card' popup if it appears after login."""
    mark_as_read = page.get_by_role("button", name="Mark as read")
    try:
        mark_as_read.wait_for(state="visible", timeout=timeout_ms)
        mark_as_read.click()
    except PWTimeoutError:
        pass  # popup didn't appear this session, continue as usual


def handle_locked_entry_dialog(
    page: Page, timeout_ms: int = consts.POPUP_TIMEOUT_MS
) -> bool:
    """Detects and dismisses the 'Entry is locked' modal dialog if it appears.
    Returns True if a locked entry dialog was encountered and closed, False otherwise.
    """
    dialog_overlay = page.locator("vaadin-dialog-overlay").filter(
        has=page.get_by_role("heading", name="Entry is locked")
    )

    try:
        dialog_overlay.wait_for(state="visible", timeout=timeout_ms)
        logger.warning("Locked entry dialog detected. Attempting to dismiss...")

        cancel_button = dialog_overlay.get_by_role("button", name="Cancel")
        cancel_button.click()

        dialog_overlay.wait_for(state="hidden", timeout=consts.DIALOG_CLOSE_TIMEOUT_MS)
        logger.info("Locked entry dialog successfully dismissed.")
        return True

    except PWTimeoutError:
        return False


def perform_login(page: Page, username: str, password: str) -> None:
    """Log in to Lobster Data and wait for the session to be ready."""
    logger.info("Logging in into Lobster...")
    page.goto(f"{consts.LOBSTER_URL}/_data/")
    page.get_by_role("textbox", name="Login:").fill(username)
    page.get_by_role("textbox", name="Password:").fill(password)
    page.get_by_role("button", name="Login").click()

    page.locator("h4.app-bar__title").filter(has_text="Start").wait_for(
        state="visible", timeout=consts.LOGIN_READY_TIMEOUT_MS
    )
    logger.info("Successfully logged in...")
    dismiss_news_card_popup(page)


def perform_logout(page: Page, username: str) -> bool:
    """Log out of Lobster Data. Returns True on confirmed logout, otherwise False."""
    try:
        logger.info("Logging out...")
        page.get_by_role("img", name=username).click()
        page.get_by_role("option", name="Logout").click()
        page.get_by_role("button", name="Yes").click()
        return True
    except PWTimeoutError as ex:
        logger.error(f"Logout did not complete in time ({type(ex).__name__}): {ex!s}")
        return False


def select_profile_tab(page: Page, tab_name: str = "Phase 1") -> None:
    """Click a Vaadin profile tab by name and wait for it to become selected."""
    tab = page.get_by_role("tab", name=tab_name)
    tab.wait_for(state="visible", timeout=consts.STD_TIMEOUT_MS)
    tab.click()

    page.locator("vaadin-tab[selected]").filter(has_text=tab_name).wait_for(
        state="visible", timeout=consts.TAB_SELECTED_TIMEOUT_MS
    )


def wait_for_profile_loaded(page: Page, timeout_ms: int = consts.STD_TIMEOUT_MS) -> bool:
    """Confirm the profile UI actually rendered after navigation."""
    try:
        save_button = page.get_by_role("button", name="Save & backup & close")
        save_button.wait_for(state="visible", timeout=timeout_ms)
        return True
    except PWTimeoutError:
        return False


def backup_and_save_profile(page: Page, changes_text: str) -> tuple[bool, str]:
    """Trigger a profile backup and save, recording the change description."""
    save_button = page.get_by_role("button", name="Save & backup & close")
    save_button.click()
    try:
        changes_textbox = page.get_by_role("textbox", name="Changes")
        changes_textbox.wait_for(state="visible", timeout=consts.POPUP_TIMEOUT_MS)
        changes_textbox.fill(changes_text)

        page.get_by_role("button", name="Apply").click()
        changes_textbox.wait_for(state="hidden", timeout=consts.STD_TIMEOUT_MS)
        return True, ""
    except PWTimeoutError:
        try:
            current_tab = page.get_by_role("tab", selected=True).first.inner_text(
                timeout=consts.STD_TIMEOUT_MS
            )
            warn_msg = (
                f"Jumped to {current_tab} after trying to press 'Save & backup & close'"
            )
            logger.warning(warn_msg)
            return False, warn_msg
        except PWTimeoutError as exc:
            logger.error(
                "Could not save and could not determine current tab. Page likely failed to load."
            )
            return False, f"Profile page likely failed to load, reason: {exc!s}"


# --------------------------------------------------------------------------------
# Phase 3 Interactions
# --------------------------------------------------------------------------------


def change_node_delimiter(page: Page) -> bool:
    """Change source structure node delimiters from ',' to ';' via batch processing."""
    try:
        select_profile_tab(page, "Phase 3")
    except Exception:
        logger.exception("Could not switch to Phase 3")
        return False
    try:
        page.get_by_role("button", name="Menu").nth(1).click()
        page.get_by_role("option", name="Batch processing").click(timeout=consts.POPUP_TIMEOUT_MS)
        expect(page.get_by_role("heading", name="Batch processing: Source")).to_be_visible(
            timeout=consts.POPUP_TIMEOUT_MS
        )

        page.get_by_role("combobox", name="Attribute").click(timeout=consts.POPUP_TIMEOUT_MS)
        page.get_by_role("option", name="Delimiter column/row").click()

        search_for = page.get_by_role("combobox", name="Search for")
        search_for.click()
        page.get_by_role("option", name=",", exact=True).click()
        expect(search_for).to_have_value(",")

        replace_with = page.get_by_role("combobox", name="Replace with")
        expect(replace_with).to_have_value(";")

        page.get_by_role("button", name="Execute").click()
        expect(page.get_by_text("Do you really want to execute")).to_be_visible(
            timeout=consts.POPUP_TIMEOUT_MS
        )
        page.get_by_role("button", name="Yes").click()
        page.get_by_role("button", name="Close", exact=True).click()
        page.wait_for_timeout(1000) # Wait for 1 second
        logger.info("Node delimiter has been successfully changed to ';'")
        return True
    except Exception:
        logger.exception(
            "An exception occurred while trying to change source tree node delimiters"
        )
        return False


# --------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------


def process_profiles(
    page: Page,
    profiles: list[dict[str, str]],
    csv_filepath: Path,
) -> int:
    """Iterate over all profiles and migrate them from Basic SQL to Business Connector.
    Returns the number of profiles that failed or were skipped.
    """
    total_profiles = len(profiles)
    failed_count = 0
    failed_csv_name = f"{csv_filepath.stem}_Failed_Profiles.csv"

    
    logger.info(f"Change source node delimiter from ',' to ';' - Total profiles to change: {total_profiles}")

    for index, profile in enumerate(profiles, 1):
        profile_name = profile["ProfileName"]
        profile_url = profile["ProfileEditURL"]

        context = (
            f"[{index}/{total_profiles}] - Profile: {profile_name} - URL: {profile_url}"
        )
        logger.info(context)

        try:
            logger.debug("Opening profile...")
            page.goto(profile_url)

            if handle_locked_entry_dialog(page):
                logger.warning("Profile is locked by another user. Skipping...")
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Profile is locked by another user",
                    profile_url,
                )
                failed_count += 1
                continue

            if not wait_for_profile_loaded(page):
                logger.error("Profile did not load correctly. Skipping...")
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Profile did not load correctly",
                    profile_url,
                )
                failed_count += 1
                continue


            # Create a backup of Profile first
            backup_text = "Backup before changing source tree delimiters to semicolon to match CSV data passed via Message call from the previous Business Connector profile."

            
            backed_up, reason = backup_and_save_profile(page, backup_text)
            
            if not backed_up:
                logger.error(
                    "Profile could not be backed up before changes. Skipping..."
                )
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    reason,
                    profile_url,
                )
                failed_count += 1
                continue

            logger.info("Profile backed up and saved successfully BEFORE changes.")

            # Re-open profile after backup save
            page.goto(profile_url)

            if not wait_for_profile_loaded(page):
                logger.error(
                    "Profile did not load correctly after the backup. Skipping..."
                )
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Profile did not load correctly after the backup",
                    profile_url,
                )
                failed_count += 1
                continue

            # Got directly to Phase 3 - Mapping
            select_profile_tab(page, "Phase 3")

            logger.info("Trying to change delimiter for all source structure nodes from ',' to ';'")
            
            if not change_node_delimiter(page):
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Could not change delimiter for all source structure nodes from ',' to ';' for the profile",
                    profile_url,
                )
                failed_count += 1
                continue

            backup_text_changes = "Source tree delimiters changed from comma to semicolon to match CSV data which is received via Message call from the previous Business Connector profile."
            
            saved, reason = backup_and_save_profile(page, backup_text_changes)

            if not saved:
                logger.error("Profile could not be saved and backed up AFTER changes.")
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    f"Changed to business connector input agent, but could not save and backup the profile for the last time {reason}",
                    profile_url,
                )
                failed_count += 1
                continue
            
            logger.info("Profile backed up and saved successfully AFTER changes.")
            
        except Exception as exc:
            logger.exception(
                f"Unexpected error while processing profile '{profile_name}'. Skipping..."
            )
            log_failed_profile(
                failed_csv_name,
                profile_name,
                f"Unexpected error: {exc!s}",
                profile_url,
            )
            failed_count += 1
            continue

    return failed_count


def run(
    playwright: Playwright,
    username: str,
    password: str,
    profiles: list[dict[str, str]],
    csv_filepath: Path,
) -> int:
    """Launch the browser, log in, process all profiles, and log out.
    Returns the number of failed/skipped profiles.
    """
    if not match_server(profiles, consts.LOBSTER_URL):
        logger.error(
            f"Hostname mismatch: One or more of the first 10 profiles from {csv_filepath.name} do not match server '{consts.LOBSTER_URL}'."
        )
        return 0
    
    logged_out = False
    failed_count = len(profiles)
    
    # Run with the chromium browser (MS Edge)
    
    browser = playwright.chromium.launch(
    channel="msedge",
    headless=False,
    args=[
        "--disable-background-networking",
        "--mute-audio",
        ],
    )
    
    # Run with the firefox browser (default)
    # browser = playwright.firefox.launch(
    #     headless=False,
    #     args=[
    #         "--disable-background-networking",
    #         "--mute-audio",
    #     ],
    # )

    context = browser.new_context(
        ignore_https_errors=True, viewport={"width": 2560, "height": 1440}
    )
    page = context.new_page()

    logged_in = False
    try:
        perform_login(page, username, password)
        logged_in = True
        failed_count = process_profiles(page, profiles, csv_filepath)
        logged_out = perform_logout(page, username)
    finally:
        try:
            if logged_in and not logged_out:
                logger.warning("Did not log out, retrying...")
                perform_logout(page, username)
        except Exception as ex:  # noqa: BLE001
            logger.error(f"Retry logout also failed: {ex!s}")
        finally:
            try:
                context.close()
            finally:
                browser.close()

    return failed_count


def get_files_in_folder(
    folder: str | Path, file_pattern: str = "*.csv"
) -> list[Path]:
    folder_path = Path(folder)
    pattern = file_pattern if file_pattern.startswith("*") else f"*{file_pattern}"
    return list(folder_path.glob(pattern))


def main() -> None:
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
