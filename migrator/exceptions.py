"""Custom exceptions."""


class SqlPlaceholderSkippedError(Exception):
    """Raised when a SQL statement contains '@' placeholders and skipping is enabled."""

class ProfileSkipped(Exception):
    """Profile can't or shouldn't be migrated; the message is the reason."""
