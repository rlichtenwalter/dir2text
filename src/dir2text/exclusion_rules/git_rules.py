"""Implementation of exclusion rules using .gitignore pattern syntax."""

import re
from collections.abc import Sequence
from os import PathLike
from pathlib import Path

from pathspec import PathSpec
from pathspec.patterns.gitignore.spec import GitIgnoreSpecPattern

from dir2text.types import PathType

from .base_rules import BaseExclusionRules

# Named group that pathspec puts in its .gitignore expressions; see exclude_entry().
_DIRECTORY_MARK = "ps_d"


def _collapse_stars(rule: str) -> str:
    """Write a path segment of three or more stars as "**", which Git treats the same way.

    Args:
        rule: A line of a .gitignore file. pathspec would match only one level with "src/***".
    """
    return re.sub(r"(^!?|/)\*{3,}(?=/|\s*$)", r"\1**", rule) if "/" in rule else rule


def _matches_itself(regex: re.Pattern[str], entry: str) -> bool:
    """Return True if a pattern matches an entry, not merely a directory above it.

    Args:
        regex: Expression that pathspec compiled from a .gitignore pattern.
        entry: Path to check, with a trailing slash for a directory.
    """
    if regex.search(entry) is None:
        return False
    marked = _DIRECTORY_MARK in regex.groupindex
    # The mark is the slash after the directory that the pattern matched.
    if marked and any(match.end(_DIRECTORY_MARK) == len(entry) for match in regex.finditer(entry)):
        return True
    # Without the trailing slash, "src/**" matches what is in "src" and not "src" itself.
    name = entry.rstrip("/")
    return any(not marked or match.end(_DIRECTORY_MARK) == -1 for match in regex.finditer(name))


class GitIgnoreExclusionRules(BaseExclusionRules):
    """Implementation of exclusion rules using .gitignore pattern syntax.

    This class implements the BaseExclusionRules interface using standard .gitignore pattern
    matching rules, using the pathspec library. The directory tree calls exclude_entry(),
    which matches as Git does. exclude() checks a single path against the patterns.

    The rules support all standard .gitignore syntax including:
    - Basic globs (*, ?, [abc], [0-9], etc.)
    - Directory-specific patterns (ending in /)
    - Negation patterns (starting with !)
    - Double-asterisk matching (**)
    - Comment lines (starting with #)

    Multiple rule files can be provided during initialization or added incrementally
    with load_rules(). Rules from all files are combined, with later rules potentially
    overriding earlier ones (particularly for negation patterns with !).

    Individual rules can also be added directly using add_rule(), which accepts the same
    pattern syntax as .gitignore files.

    Attributes:
        spec (PathSpec): Compiled pattern matcher from the pathspec library.

    Example:
        >>> import tempfile
        >>> import os
        >>> # Create a temporary gitignore file
        >>> with tempfile.NamedTemporaryFile(mode="w", delete=False) as f:
        ...     _ = f.write("node_modules/\\n")
        >>> # Create rules with our temporary gitignore
        >>> rules = GitIgnoreExclusionRules(f.name)
        >>> rules.exclude("node_modules/package.json")
        True
        >>> # Add individual rules directly
        >>> rules.add_rule("*.log")
        >>> rules.exclude("app.log")
        True
        >>> # Clean up the temporary file
        >>> os.unlink(f.name)

    Note:
        The paths provided to exclude() should use forward slashes (/) as path separators,
        even on Windows systems, to match Git's behavior.
    """

    def __init__(self, rules_files: PathType | Sequence[PathType] | None = None):
        """Initialize GitIgnoreExclusionRules with patterns from specified files.

        Args:
            rules_files: Path(s) to the file(s) containing .gitignore patterns.
                     Can be a single path-like object or a sequence of path-like objects.

        Raises:
            FileNotFoundError: If any rules file does not exist.

        Example:
            >>> import tempfile
            >>> import os
            >>> # Create temporary gitignore files
            >>> with tempfile.NamedTemporaryFile(mode="w", delete=False) as f1:
            ...     _ = f1.write("*.pyc\\n")
            >>> with tempfile.NamedTemporaryFile(mode="w", delete=False) as f2:
            ...     _ = f2.write("*.log\\n")
            >>> # Initialize with both files
            >>> rules = GitIgnoreExclusionRules([f1.name, f2.name])
            >>> rules.exclude("test.pyc")
            True
            >>> rules.exclude("test.log")
            True
            >>> # Clean up
            >>> os.unlink(f1.name)
            >>> os.unlink(f2.name)
        """
        # Initialize with empty spec
        self.spec: PathSpec[GitIgnoreSpecPattern] = PathSpec.from_lines(GitIgnoreSpecPattern, [])

        # Load rules if provided
        if rules_files is not None:
            self.load_rules(rules_files)

    def has_rules(self) -> bool:
        """Check if any exclusion patterns are configured.

        Returns:
            True if at least one pattern has been loaded or added, False otherwise.
        """
        return len(self.spec.patterns) > 0

    def exclude(self, path: str) -> bool:
        """Check if a path should be excluded based on the loaded .gitignore patterns.

        The last matching pattern decides. A path in a directory that matches a pattern
        such as "build/" matches too.

        Args:
            path: The path to check. Can be any path-like object.

        Returns:
            bool: True if the last pattern that matches is not a negation, False otherwise.

        Example:
            >>> import tempfile
            >>> import os
            >>> # Create a temporary gitignore file
            >>> with tempfile.NamedTemporaryFile(mode="w", delete=False) as f:
            ...     _ = f.write("*.pyc\\n!important.pyc\\n")
            >>> rules = GitIgnoreExclusionRules(f.name)
            >>> rules.exclude("test.pyc")
            True
            >>> rules.exclude("important.pyc")
            False
            >>> os.unlink(f.name)
        """
        return self.spec.match_file(path)

    def exclude_entry(self, path: str, is_dir: bool) -> bool:
        """Check if an entry of a directory tree should be excluded, as Git would.

        Unlike exclude(), this assumes that the directories above the entry are not excluded.
        A directory is matched only with a trailing slash, so that a pattern such as
        "!build/" can re-include it, and re-including a directory does not re-include anything
        in it that another pattern excludes.

        Args:
            path: The path to check, without a trailing slash.
            is_dir: Whether the entry is a directory.

        Returns:
            True if the entry should be excluded, False otherwise.

        Example:
            >>> rules = GitIgnoreExclusionRules()
            >>> for pattern in ("*", "!*/", "!*.py"):
            ...     rules.add_rule(pattern)
            >>> rules.exclude_entry("src", is_dir=True)
            False
            >>> rules.exclude_entry("src/main.py", is_dir=False)
            False
            >>> rules.exclude_entry("src/notes.txt", is_dir=False)
            True
        """
        if type(self).exclude is not GitIgnoreExclusionRules.exclude:
            # A subclass that changes exclude() expects the tree to use it.
            return super().exclude_entry(path, is_dir)
        entry = path + "/" if is_dir else path
        for pattern in reversed(self.spec.patterns):
            # Git ignores a lone slash, but pathspec treats it like "*/".
            if str(getattr(pattern, "pattern", "")).rstrip() in ("/", "!/"):
                continue
            # Comments and blank lines have no expression.
            regex: re.Pattern[str] | None = getattr(pattern, "regex", None)  # untyped in pathspec
            if pattern.include is not None and regex is not None and _matches_itself(regex, entry):
                return pattern.include
        return False

    def load_rules(self, rules_files: PathType | Sequence[PathType]) -> None:
        """Load and combine .gitignore patterns from one or more files.

        This method reads patterns from the specified file(s) and adds them to the
        existing PathSpec matcher. Patterns are processed in the order they are added,
        with later patterns potentially overriding earlier ones (especially in the
        case of negation with !).

        Args:
            rules_files: Path(s) to file(s) containing .gitignore patterns.
                       Can be any path-like object or sequence of path-like objects.

        Raises:
            FileNotFoundError: If any rules file does not exist.

        Example:
            >>> import tempfile
            >>> import os
            >>> # Create temporary gitignore files
            >>> with tempfile.NamedTemporaryFile(mode="w", delete=False) as f1:
            ...     _ = f1.write("*.txt\\n")
            >>> with tempfile.NamedTemporaryFile(mode="w", delete=False) as f2:
            ...     _ = f2.write("!important.txt\\n")
            >>> # Load first rules file
            >>> rules = GitIgnoreExclusionRules(f1.name)
            >>> rules.exclude("test.txt")
            True
            >>> # Add second rules file
            >>> rules.load_rules(f2.name)
            >>> rules.exclude("important.txt")
            False
            >>> # Clean up
            >>> os.unlink(f1.name)
            >>> os.unlink(f2.name)
        """
        # Convert to list if it's a single path
        if isinstance(rules_files, (str, PathLike)):
            rules_files = [rules_files]

        # Process each rules file
        for rules_file in rules_files:
            path = Path(rules_file)
            if not path.exists():
                raise FileNotFoundError(f"Rules file not found: {path}")

            with open(path) as f:
                gitignore_content = f.read().splitlines()

            # Append these patterns to the existing spec. `+=` rebuilds the
            # spec's matching backend; mutating `spec.patterns` in place would
            # leave the compiled backend stale (pathspec >= 1.0).
            self.spec += PathSpec.from_lines(GitIgnoreSpecPattern, map(_collapse_stars, gitignore_content))

    def add_rule(self, rule: str) -> None:
        """Add a single .gitignore pattern directly.

        This method adds an individual .gitignore pattern to the existing rules.
        The pattern follows the same syntax as a line in a .gitignore file.
        Patterns are processed in the order they are added, with later patterns
        potentially overriding earlier ones.

        Args:
            rule: A single .gitignore pattern to add (e.g., "*.pyc", "node_modules/",
                 "!important.txt").

        Example:
            >>> rules = GitIgnoreExclusionRules()
            >>> rules.add_rule("*.pyc")
            >>> rules.exclude("test.pyc")
            True
            >>> rules.exclude("test.py")
            False
            >>> # Negation works too
            >>> rules.add_rule("!important.pyc")
            >>> rules.exclude("important.pyc")
            False
            >>> # Directory patterns
            >>> rules.add_rule("build/")
            >>> rules.exclude("build/output.txt")
            True
        """
        # Append the pattern; `+=` rebuilds the spec's matching backend.
        self.spec += PathSpec([GitIgnoreSpecPattern(_collapse_stars(rule))])
