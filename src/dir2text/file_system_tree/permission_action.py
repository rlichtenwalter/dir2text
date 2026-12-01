"""Permission action enum for handling permission errors during directory traversal."""

from enum import StrEnum


class PermissionAction(StrEnum):
    """Action to take when a file or directory cannot be read for lack of permission.

    The action applies both to directories that cannot be listed during traversal and
    to files that cannot be opened when their contents are streamed. A file is checked
    before any of its output is produced, so no action leaves a partial element behind.

    Values:
        IGNORE: Skip inaccessible items silently (default behavior)
        WARN: Skip inaccessible items and log a warning on the ``dir2text`` logger
        RAISE: Raise a PermissionError immediately when access is denied
    """

    IGNORE = "ignore"
    WARN = "warn"
    RAISE = "raise"
