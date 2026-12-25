"""Generic profile page actions."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from playwright.sync_api import TimeoutError as PWTimeoutError

import consts

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)


def select_profile_tab(page: Page, tab_name: str = "Phase 1") -> None:
    """Click a Vaadin profile tab by name and wait for it to become selected."""
    tab = page.get_by_role("tab", name=tab_name)
    tab.wait_for(state="visible", timeout=consts.STD_HALF_TIMEOUT_MS)
    tab.click()

    page.locator("vaadin-tab[selected]").filter(has_text=tab_name).wait_for(
        state="visible", timeout=consts.TAB_SELECTED_TIMEOUT_MS
    )


def wait_for_profile_loaded(page: Page, timeout_ms: int = consts.STD_HALF_TIMEOUT_MS) -> bool:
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
        changes_textbox.wait_for(state="hidden", timeout=consts.STD_HALF_TIMEOUT_MS)
        return True, ""
    except PWTimeoutError:
        try:
            current_tab = page.get_by_role("tab", selected=True).first.inner_text(
                timeout=consts.STD_HALF_TIMEOUT_MS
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
