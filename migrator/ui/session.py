"""Login, logout and popups."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from playwright.sync_api import TimeoutError as PWTimeoutError

import consts

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)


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
