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
# Helpers
# --------------------------------------------------------------------------------


def match_server(csv_filename: Path, server_url: str) -> bool:
    """Safeguard before runtime. Checks if the csv name is named like the server url"""
    raw = server_url.strip().lower()
    if not raw:
        return False

    parsed = urlparse(raw if "://" in raw else f"//{raw}")
    host = (parsed.hostname or raw).strip()
    
    return host == csv_filename.stem.lower()


def determine_sql_property_target_dir(server_url: str) -> str:
    raw = server_url.strip().lower()
    if not raw:
        return ""

    parsed = urlparse(raw if "://" in raw else f"//{raw}")
    host = (parsed.hostname or raw).strip()

    match host:
        case "nesisnct01":
            return r"\\cifs-is\lobster_data$\TEST\conf\SQL"
        case "nesis002":
            return r"\\nesis002\d$\hub\conf\SQL" # \\cifs-is\lobster_data$\PROD\conf\SQL for HA
        case "nesisd02":
            return r"\\nesisd02\d$\Lobster_data\conf\SQL"
        case _:
            return ""


def format_business_connector_sql_properties_file(
    profile_name: str,
    db_alias: str,
    statements: list[str],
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

    return line_ending.join(lines)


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


def get_full_ace_sql(page: Page, editor_selector: str = "#editor") -> str:
    """Scroll through a virtualized Ace editor and reconstruct the full SQL text."""
    editor = page.locator(editor_selector)
    if editor.count() == 0:
        return ""

    v_scrollbar = editor.locator(".ace_scrollbar-v").first

    # Scroll vertical scrollbar back to top
    v_scrollbar.evaluate(
        "el => { el.scrollTop = 0; el.dispatchEvent(new Event('scroll')); }"
    )
    page.wait_for_timeout(100)

    lines_by_num: dict[int, str] = {}

    def capture_viewport() -> int:
        pairs = editor.evaluate(
            r"""(el) => {
            const gutterCells = Array.from(el.querySelectorAll('.ace_gutter-layer .ace_gutter-cell'));
            const lineEls = Array.from(el.querySelectorAll('.ace_text-layer .ace_line'));

            const lineNumByTop = new Map();
            for (const g of gutterCells) {
                const match = (g.textContent || '').trim().match(/^\d+/);
                if (match) {
                    lineNumByTop.set(g.style.top, parseInt(match[0], 10));
                }
            }

            return lineEls.map((lineEl, idx) => {
                const lineNum = lineNumByTop.get(lineEl.style.top) ?? (idx + 1);
                const text = (lineEl.textContent || '').replace(/\u00a0/g, ' ');
                return [lineNum, text];
            });
        }"""
        )

        before_count = len(lines_by_num)
        for line_num, text in pairs:
            lines_by_num.setdefault(line_num, text)
        return len(lines_by_num) - before_count

    box = editor.bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    stagnant_steps = 0
    while stagnant_steps < 3:
        new_lines = capture_viewport()

        scrolled = v_scrollbar.evaluate(
            """(el) => {
            const maxScroll = el.scrollHeight - el.clientHeight;
            if (maxScroll <= 0 || el.scrollTop >= maxScroll) {
                return false;
            }
            const step = Math.max(Math.floor(el.clientHeight * 0.75), 120);
            el.scrollTop = Math.min(el.scrollTop + step, maxScroll);
            el.dispatchEvent(new Event('scroll'));
            return true;
        }"""
        )

        if not scrolled:
            page.mouse.wheel(0, 400)

        page.wait_for_timeout(120)
        added_after_scroll = capture_viewport()

        if added_after_scroll == 0 and (not scrolled or new_lines == 0):
            stagnant_steps += 1
        elif added_after_scroll == 0:
            stagnant_steps += 1
        else:
            stagnant_steps = 0

    return "\n".join(lines_by_num[n] for n in sorted(lines_by_num))


def to_lobster_config_path(
    saved_config_path: Path,
    relative_base_dir: str = consts.LOBSTER_SQL_REL_DIR,
) -> str:
    """Convert a saved config path into Lobster's ./conf/SQL/<filename> path."""
    clean_base = relative_base_dir.rstrip("/")
    return f"{clean_base}/{saved_config_path.name}"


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
        logger.info("Node delimiter has been successfully changed to ';'")
        return True
    except Exception:
        logger.exception(
            "An exception occurred while trying to change source tree node delimiters"
        )
        return False


# --------------------------------------------------------------------------------
# Phase 1 Interactions
# --------------------------------------------------------------------------------


def get_current_basic_sql_params(page: Page) -> dict[str, str]:
    """Locate the DB alias and full SQL statement of the basic SQL input agent."""
    db_alias = page.get_by_role("textbox", name="DB alias:").input_value()
    sql_statement = get_full_ace_sql(page, "#editor")

    return {
        "DBAlias": db_alias,
        "SQLQuery": sql_statement,
    }


def switch_to_business_connector(page: Page) -> bool:
    """Switch the Phase 1 input agent from Basic SQL to Business Connector."""
    try:
        button_change_input_agent = page.get_by_role("button", name="Change input agent")
        button_change_input_agent.click(timeout=consts.POPUP_TIMEOUT_MS)
        selector_business_connector = page.get_by_text("Business Connector")
        selector_business_connector.click(timeout=consts.POPUP_TIMEOUT_MS)
        page.get_by_role("button", name="Apply").click(timeout=consts.POPUP_TIMEOUT_MS)
        return True
    except Exception:
        logger.exception(
            "An exception occurred while trying to switch input agent to business connector"
        )
        return False


def write_business_connector_properties_file(
    properties_filename: str,
    properties_content: str,
    target_dir: str | Path,
    encoding: str = "utf-8",
) -> Path:
    """Write formatted Business Connector config content to a .properties file."""
    if not properties_filename or not properties_filename.strip():
        raise ValueError("properties_filename cannot be empty")

    clean_name = Path(properties_filename.strip()).name
    if not clean_name.endswith(".properties"):
        clean_name = f"{clean_name}.properties"

    output_dir = Path(target_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / clean_name
    with open(output_path, "w", encoding=encoding, newline="") as f:
        f.write(properties_content)

    logger.info(f"Wrote Business Connector config to {output_path}")
    return output_path


def configure_business_connector(
    page: Page,
    profile_name: str,
    basic_sql_params: dict[str, str],
    target_dir: str,
    skip_on_at_placeholder: bool = consts.SKIP_PROFILES_WITH_SQL_PLACEHOLDERS,
) -> bool:
    """Configure Business Connector fields in the UI and write its .properties file."""
    try:
        db_alias = basic_sql_params.get("DBAlias", "")
        sql_statement = basic_sql_params.get("SQLQuery", "")

        # Validate/format before mutating UI or writing .properties files
        new_config_name = f"G{profile_name[1:]}.properties"
        formatted_config = format_business_connector_sql_properties_file(
            profile_name,
            db_alias,
            [sql_statement],
            skip_on_at_placeholder=skip_on_at_placeholder,
        )

        db_alias_combobox = page.get_by_role("combobox", name="Alias")
        db_alias_combobox.fill(db_alias, timeout=consts.POPUP_TIMEOUT_MS)
        page.get_by_role("option", name=db_alias, exact=True).click()
        expect(db_alias_combobox).to_have_value(db_alias,timeout=consts.POPUP_TIMEOUT_MS)

        logger.info(f"Set DB alias to '{db_alias_combobox.input_value()}'")

        config_file_input = page.get_by_role("textbox", name="Config file:")
        config_file_value = config_file_input.input_value()
        
        logger.info(f"Current config file is: {config_file_value}")
        logger.info(f"Resolved target dir for the .properties files to {target_dir}")

        saved_config_path = write_business_connector_properties_file(
            new_config_name, formatted_config, target_dir
        )

        lobster_config_path = to_lobster_config_path(saved_config_path)
        config_file_input.fill(lobster_config_path)
        logger.info(f"Updated Config file input to: {lobster_config_path}")

        page.get_by_role("button", name="Save", exact=True).click()
        logger.info("Profile saved normally without backup!")
        return True
    except SqlPlaceholderSkippedError:
        raise
    except Exception:
        logger.exception(
            "An exception occurred while trying to configure the business connector"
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
    target_dir = determine_sql_property_target_dir(consts.LOBSTER_URL)
    
    if not target_dir:
        logger.error(
            f"Cannot resolve SQL property target directory from consts.LOBSTER_URL='{consts.LOBSTER_URL}'. Aborting batch."
        )
        raise ValueError(f"Unsupported consts.LOBSTER_URL: {consts.LOBSTER_URL}")
    
    logger.info(f"Starting processing of profiles - Total profiles: {total_profiles}")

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

            select_profile_tab(page, "Phase 1")

            logger.debug("Extracting current Basic SQL parameters...")
            basic_sql_params = get_current_basic_sql_params(page)
            sql_statement = basic_sql_params.get("SQLQuery", "")
            db_alias = basic_sql_params.get('DBAlias', '')
            
            logger.info(f"Found DB alias: {db_alias}")
            # Check DB Alias if it contains @
            if "@" in db_alias:
                skip_msg = (
                        f"DB alias contains '@'; skipping profile '{profile_name}'"
                        "before creating a backup."
                    )
                logger.warning(skip_msg)
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Skipped: DB alias contains '@' parameter placeholder",
                    profile_url,
                )
                failed_count += 1
                continue
            # Check SQL Statement if it contains @
            if consts.SKIP_PROFILES_WITH_SQL_PLACEHOLDERS and "@" in sql_statement:
                skip_msg = (
                    f"SQL statement contains '@' placeholder; skipping profile '{profile_name}' "
                    "before creating a backup."
                )
                logger.warning(skip_msg)
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Skipped: SQL contains '@' parameter placeholder",
                    profile_url,
                )
                failed_count += 1
                continue

            backup_text = (
                "Backup before automatic adjustment of the input agent in Phase 1. "
                "Changing input agent from 'Basic SQL' to 'Business Connector'."
            )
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

            select_profile_tab(page, "Phase 1")

            logger.info("Trying to switch input agent to business connector")
            if not switch_to_business_connector(page):
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Could not switch input agent to business connector",
                    profile_url,
                )
                failed_count += 1
                continue

            logger.info("Trying to configure the business connector parameters")
            try:
                configured = configure_business_connector(page, profile_name, basic_sql_params, target_dir, True )
            except SqlPlaceholderSkippedError as skip_exc:
                logger.warning(f"{skip_exc} Skipping profile...")
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Skipped: SQL contains '@' parameter placeholder",
                    profile_url,
                )
                failed_count += 1
                continue

            if not configured:
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Could not configure the business connector for the profile",
                    profile_url,
                )
                failed_count += 1
                continue

            logger.info(
                "Trying to change delimiter for all source structure nodes from ',' to ';'"
            )
            if not change_node_delimiter(page):
                log_failed_profile(
                    failed_csv_name,
                    profile_name,
                    "Could not change delimiter for all source structure nodes from ',' to ';' for the profile",
                    profile_url,
                )
                failed_count += 1
                continue

            backup_text_changes = (
                "Profile's input agent 'Basic SQL' has been successfully changed to "
                "use the 'Business Connector' input agent"
            )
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
    playwright: "Playwright",
    username: str,
    password: str,
    profiles: list[dict[str, str]],
    csv_filepath: Path,
) -> int:
    """Launch the browser, log in, process all profiles, and log out.
    Returns the number of failed/skipped profiles.
    """
    if not match_server(csv_filepath, consts.LOBSTER_URL):
        logger.error(
            f"CSV filename '{csv_filepath.stem}' does not match server URL '{consts.LOBSTER_URL}'. Please adjust the csv filename or server url"
        )
        return 0
    
    logged_out = False
    failed_count = len(profiles)
    browser = playwright.firefox.launch(
        headless=False,
        args=[
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-background-networking",
            "--mute-audio",
        ],
    )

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
        except Exception as ex:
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
