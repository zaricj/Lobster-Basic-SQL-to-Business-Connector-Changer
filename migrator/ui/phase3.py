"""Phase 3: source structure node delimiters."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from playwright.sync_api import expect

import consts
from migrator.ui.profile import select_profile_tab

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)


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
        page.wait_for_timeout(1000) # Wait for one second
        logger.info("Node delimiter has been successfully changed to ';'")
        return True
    except Exception:
        logger.exception(
            "An exception occurred while trying to change source tree node delimiters"
        )
        return False
