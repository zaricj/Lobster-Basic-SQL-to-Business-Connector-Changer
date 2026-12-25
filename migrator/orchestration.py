"""Batch processing and browser lifecycle."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import consts
from migrator.csv_io import log_failed_profile
from migrator.exceptions import ProfileSkipped, SqlPlaceholderSkippedError
from migrator.server import determine_sql_property_target_dir, match_server
from migrator.ui.phase1 import (
    check_input_agent,
    configure_business_connector,
    get_current_basic_sql_params,
    switch_to_business_connector,
)
from migrator.ui.phase3 import change_node_delimiter
from migrator.ui.profile import (
    backup_and_save_profile,
    select_profile_tab,
    wait_for_profile_loaded,
)
from migrator.ui.session import (
    handle_locked_entry_dialog,
    perform_login,
    perform_logout,
)

if TYPE_CHECKING:
    from playwright.sync_api import Page, Playwright

logger = logging.getLogger(__name__)


def migrate_profile(page: Page, profile_name: str, profile_url: str, target_dir: str) -> None:
    page.goto(profile_url)

    if handle_locked_entry_dialog(page):
        raise ProfileSkipped("Profile is locked by another user")
    if not wait_for_profile_loaded(page):
        raise ProfileSkipped("Profile did not load correctly")

    select_profile_tab(page, "Phase 1")
    if check_input_agent(page, profile_name):
        return  # already migrated, not a failure
    
    logger.info("Extracting current Basic SQL parameters...")

    basic_sql_params = get_current_basic_sql_params(page)
    sql_statement = basic_sql_params.get("SQLQuery", "")
    db_alias = basic_sql_params.get('DBAlias', '')
    sql_empty_value = basic_sql_params.get("SQLReplacementValue", "")

    logger.info(f"Found DB alias: {db_alias}")
    logger.info("Found SQL Statement")

    # Check if SQL is 'select count(*) from pingtable'
    if sql_statement.strip().lower() == "select count(*) from pingtable":
        raise ProfileSkipped("Profile contains 'SELECT count(*) FROM pingtable'")

    # Logs if the sql empt
    if sql_empty_value:
        logger.info(f"Found SQL empty replacement value (replaced ',' with ';'): {sql_empty_value}")

    # Check DB Alias if it contains @
    if "@" in db_alias:
        raise ProfileSkipped("Input agent DB alias contains '@'; checked before creating a backup.")

    # Check SQL Statement if it contains @
    if consts.SKIP_PROFILES_WITH_SQL_PLACEHOLDERS and "@" in sql_statement:
        raise ProfileSkipped("Input agent SQL query contains '@' placeholder; checked before creating a backup.")

    # Backup profile before any real changes
    backed_up, reason = backup_and_save_profile(page, consts.BACKUP_BEFORE_CHANGE_TEXT)

    if not backed_up:
        raise ProfileSkipped("Profile could not be backed up before changes.")

    logger.info("BACKUP BEFORE CHANGES: Profile backed up and saved successfully.")

    # Re-open profile after backup save
    page.goto(profile_url)

    if not wait_for_profile_loaded(page):
        raise ProfileSkipped("Profile did not load correctly after the initial backup and save.")
    
    # Go to phase 1
    select_profile_tab(page, "Phase 1")

    logger.info("Trying to switch input agent to business connector")
    
    if not switch_to_business_connector(page):
        raise ProfileSkipped("Could not switch input agent to business connector for profile.")

    logger.info("Trying to configure the business connector parameters")
    
    try:
        configured = configure_business_connector(page, profile_name, basic_sql_params, target_dir)
    except SqlPlaceholderSkippedError:
        raise ProfileSkipped("SQL contains '@' parameter placeholder in profile")

    if not configured:
        raise ProfileSkipped("Could not configure the business connector for the profile")

    logger.info("Trying to change delimiter for all source structure nodes from ',' to ';'")
    
    if not change_node_delimiter(page):
        raise ProfileSkipped("Could not change delimiter for all source structure nodes from ',' to ';' for the profile")

    saved, reason = backup_and_save_profile(page, consts.BACKUP_AFTER_CHANGE_TEXT)

    if not saved:
        logger.error("Profile could not be saved and backed up AFTER changes.")
        raise ProfileSkipped(f"Changed to business connector input agent, but could not save and backup the profile for the last time {reason}",)

    logger.info("BACKUP AFTER CHANGES: Profile backed up and saved successfully.")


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
    target_dir = determine_sql_property_target_dir(consts.LOBSTER_URL)

    if not target_dir:
        logger.error(
            f"Cannot resolve SQL property target directory from consts.LOBSTER_URL='{consts.LOBSTER_URL}'. Aborting batch."
        )
        raise ValueError(f"Unsupported consts.LOBSTER_URL: {consts.LOBSTER_URL}")

    logger.info(f"Starting processing of profiles - Total: {total_profiles}")

    for index, profile in enumerate(profiles, 1):
        name, url = profile["ProfileName"], profile["ProfileEditURL"]
        logger.info(f"[{index}/{total_profiles}] - Profile: {name} - URL: {url}")

        try:
            migrate_profile(page, name, url, target_dir)
            continue
        except (ProfileSkipped, SqlPlaceholderSkippedError) as exc:
            logger.warning(f"{name}: {exc}")
            reason = str(exc)
        except Exception as exc:
            logger.exception(f"Unexpected error while processing profile '{name}'")
            reason = f"Unexpected error: {exc!s}"

        log_failed_profile(failed_csv_name, name, reason, url)
        failed_count += 1
        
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
