"""Phase 1: input agent."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from playwright.sync_api import TimeoutError as PWTimeoutError
from playwright.sync_api import expect

import consts
from migrator.exceptions import SqlPlaceholderSkippedError
from migrator.sql_properties import (
    format_business_connector_sql_properties_file,
    to_lobster_config_path,
    write_business_connector_properties_file,
)

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)


def check_input_agent(
    page: Page,
    profile_name: str,
    timeout: int = consts.POPUP_TIMEOUT_MS,
) -> bool:
    """Check whether the profile already uses Business Connector as the input agent.

    If already configured with Business Connector, logs the DB alias and config file
    and returns True. Returns False if another input agent (e.g., Basic SQL) is used.
    """
    try:
        input_agent_bc = page.get_by_role(
            "tab", name="Settings for Cron: Business Connector"
        )
        input_agent_bc.wait_for(state="visible", timeout=timeout)

        db_alias_value = page.get_by_role("combobox", name="Alias").input_value()
        config_file_value = page.get_by_role(
            "textbox", name="Config file:"
        ).input_value()

        logger.info(
            f"Profile '{profile_name}' already uses Business Connector input agent "
            f"(Alias: '{db_alias_value}', Config file: '{config_file_value}'). Skipping migration."
        )
        return True
    except PWTimeoutError:
        return False


def get_full_ace_sql(page: Page, editor_selector: str = "#editor") -> str:
    """Read the full SQL text straight from the Ace editor instance."""
    editor = page.locator(editor_selector)
    if editor.count() == 0:
        return ""

    text = editor.evaluate(
        """(el) => {
            if (el.env && el.env.editor) return el.env.editor.getValue();
            if (window.ace) return window.ace.edit(el).getValue();
            return null;
        }"""
    )
    if text is None:
        raise RuntimeError(
            f"Could not access the Ace editor instance via '{editor_selector}'"
        )
    return text.replace("\r\n", "\n").replace("\r", "\n")


def get_basic_sql_replacement_value(
    page: Page,
    timeout_ms: int,
) -> str:
    """Return the replacement value for empty SQL result sets, or '' if unused."""
    replacement_value_textbox = page.get_by_role("textbox", name="Replacement values:")
    if replacement_value_textbox.count() == 0:
        return ""
    try:
        replacement_value_textbox.wait_for(state="visible", timeout=timeout_ms)
        return replacement_value_textbox.input_value().strip().replace(",", ";")
    except PWTimeoutError:
        return ""


def get_current_basic_sql_params(page: Page) -> dict[str, str]:
    """Locate the DB alias and full SQL statement of the basic SQL input agent."""
    db_alias = page.get_by_role("textbox", name="DB alias:").input_value()
    sql_statement = get_full_ace_sql(page, "#editor")
    # Check if profile uses empty result set for sql query
    sql_empty_value = get_basic_sql_replacement_value(page, 3000)

    return {
        "DBAlias": db_alias,
        "SQLQuery": sql_statement,
        "SQLReplacementValue": sql_empty_value
    }


def switch_to_business_connector(page: Page) -> bool:
    """Switch the Phase 1 input agent from Basic SQL to Business Connector."""
    try:
        button_change_input_agent = page.get_by_role("button", name="Change input agent")
        button_change_input_agent.click(timeout=consts.POPUP_TIMEOUT_MS)
        selector_business_connector = page.get_by_text("Business Connector", exact=True)
        selector_business_connector.click(timeout=consts.POPUP_TIMEOUT_MS)
        page.get_by_role("button", name="Apply").click(timeout=consts.POPUP_TIMEOUT_MS)
        return True
    except Exception:
        logger.exception(
            "An exception occurred while trying to switch input agent to business connector"
        )
        return False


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
        sql_empty_value = basic_sql_params.get("SQLReplacementValue", "")

        # Validate/format before mutating UI or writing .properties files
        new_config_name = f"G{profile_name[1:]}.properties"
        formatted_config = format_business_connector_sql_properties_file(
            profile_name,
            db_alias,
            [sql_statement],
            sql_empty_value,
            skip_on_at_placeholder=skip_on_at_placeholder,
        )

        db_alias_combobox = page.get_by_role("combobox", name="Alias")
        db_alias_combobox.fill(db_alias, timeout=consts.POPUP_TIMEOUT_MS)
        page.get_by_role("option", name=db_alias, exact=True).click()
        expect(db_alias_combobox).to_have_value(db_alias,timeout=consts.POPUP_TIMEOUT_MS)

        logger.info(f"Set DB alias to '{db_alias_combobox.input_value()}'")

        config_file_input = page.get_by_role("textbox", name="Config file:")
        # logger.info(f"Resolved target dir for the .properties files to {target_dir}")

        saved_config_path = write_business_connector_properties_file(
            new_config_name, formatted_config, target_dir
        )

        lobster_config_path = to_lobster_config_path(saved_config_path)
        config_file_input.fill(lobster_config_path)
        logger.info(f"Updated Config file input to: {lobster_config_path}")

        # page.get_by_role("button", name="Save", exact=True).click() # Disabled intermediate saving of profiles without backup
        # logger.info("Profile saved normally without backup!")
        return True
    except SqlPlaceholderSkippedError:
        raise
    except Exception:
        logger.exception(
            "An exception occurred while trying to configure the business connector"
        )
        return False
