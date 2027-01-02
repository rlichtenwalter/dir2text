"""Command-line interface for dir2text.

This module provides the command-line interface for dir2text, allowing users to generate
tree representations and file contents from directories. It handles command-line argument
parsing, output formatting, and signal management for graceful interruption handling.

Key Features:
    - Directory tree visualization
    - File content output in XML or JSON format
    - Token counting with model selection
    - Signal handling (SIGPIPE on Unix systems, SIGINT)
    - Exclusion rule support (e.g., .gitignore patterns)
    - Output redirection and file writing
    - Various output format options and combinations
    - Permission error handling
    - Version information display

Signal Handling Notes:
    The module implements careful signal handling to ensure proper cleanup on interruption:
    - SIGPIPE: Handled when output pipe is closed (e.g., when piping to `head`) on Unix-like systems
    - SIGINT: Handled for clean exit on Ctrl+C
    Both cases ensure proper cleanup and appropriate exit codes.

Exit Codes:
    0: Successful completion
    1: Runtime error during execution
    2: Command-line syntax error
    126: Permission denied
    130: Interrupted by SIGINT (Ctrl+C)
    141: Broken pipe (SIGPIPE) on Unix-like systems

Example:
    # Basic usage to process a directory
    $ dir2text /path/to/dir

    # With exclusions and permissive error handling
    $ dir2text /path/to/dir -e .gitignore -P warn

    # Display version information
    $ dir2text --version
"""

import argparse
import importlib.util
import logging
import os
import stat
import sys
from collections.abc import Mapping
from pathlib import Path

from dir2text.cli.argparser import create_parser, validate_args
from dir2text.cli.safe_writer import SafeWriter
from dir2text.cli.signal_handler import setup_signal_handling, signal_handler
from dir2text.dir2text import StreamingDir2Text
from dir2text.exceptions import BinaryFileError, TokenizerNotAvailableError
from dir2text.exclusion_rules.base_rules import BaseExclusionRules
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules
from dir2text.file_system_tree.binary_action import BinaryAction
from dir2text.file_system_tree.permission_action import PermissionAction


def format_counts(counts: Mapping[str, int | None]) -> str:
    """Format the counts into a human-readable string.

    Args:
        counts: Mapping containing various count metrics.

    Returns:
        A formatted string showing all counts with appropriate labels.
    """
    result = [
        f"Directories: {counts['directories']}",
        f"Files: {counts['files']}",
        f"Symlinks: {counts['symlinks']}",
        f"Lines: {counts['lines']}",
        f"Characters: {counts['characters']}",
    ]

    if counts["tokens"] is not None:
        result.insert(4, f"Tokens: {counts['tokens']}")

    return "\n".join(result)


def check_tiktoken_available() -> bool:
    """Check if the tiktoken library is available.

    Returns:
        True if tiktoken is installed, False otherwise.
    """
    return importlib.util.find_spec("tiktoken") is not None


class _OutputFileExclusionRules(BaseExclusionRules):
    """Exclude the run's own output file when it lies inside the scanned directory.

    Without this, a second run with ``-o`` pointing inside the scanned directory
    would find the output file, truncate it, and then read it back while writing
    to it, growing it without bound. The same holds for stdout redirected into the
    scanned directory (``dir2text proj > proj/out.xml``).

    The file is matched by device and inode when it already exists, which also
    catches it under another name (a hard link, or a followed symlink), and by its
    resolved path otherwise. When the file has a single hard link and symlinks are
    not followed, it can only appear under its own path, so the match is a string
    comparison with no system call per entry.
    """

    def __init__(
        self,
        root_dir: Path,
        follow_symlinks: bool,
        *,
        output_file: Path | None = None,
        output_id: tuple[int, int] | None = None,
        output_path: str | None = None,
        output_nlink: int | None = None,
    ) -> None:
        """Exclude ``output_file`` (an ``-o`` path) or the file with ``output_id`` (device, inode).

        ``output_path`` and ``output_nlink`` describe an already open output (stdout) whose
        resolved path and hard link count are known.
        """
        self._root_dir = os.fspath(root_dir)
        self._follow_symlinks = follow_symlinks
        self._output_path = os.path.realpath(output_file) if output_file is not None else output_path
        self._output_id = output_id
        self._output_nlink = output_nlink
        if output_id is None and output_file is not None:
            try:
                stat_result = os.stat(output_file)
                self._output_id = (stat_result.st_dev, stat_result.st_ino)
                self._output_nlink = stat_result.st_nlink
            except OSError:
                self._output_id = None
                self._output_nlink = 1  # not created yet: it will be created with one link
        self._relative_path: str | None = None
        self._outside_root = False
        output = self._output_path
        if output is not None and self._path_is_exact():
            root_prefix = os.path.realpath(self._root_dir).rstrip(os.sep) + os.sep
            if output.startswith(root_prefix):
                self._relative_path = output[len(root_prefix) :].replace(os.sep, "/")
            else:
                self._outside_root = True

    def _path_is_exact(self) -> bool:
        """Return True if the output can appear in the scan only under its resolved path."""
        return (
            self._output_nlink == 1
            and not self._follow_symlinks
            # Case-insensitive filesystems can name one file by several spellings.
            and sys.platform not in ("darwin", "win32", "cygwin")
        )

    def can_appear_in_scan(self) -> bool:
        """Return False if the output file provably cannot be found in the scan."""
        return not self._outside_root

    def exclude(self, path: str) -> bool:
        """Return True if ``path``, relative to the scanned directory, is the output file."""
        if self._relative_path is not None:
            if os.sep != "/":
                path = path.replace(os.sep, "/")
            return path.rstrip("/") == self._relative_path
        candidate = os.path.join(self._root_dir, path.rstrip("/"))
        if self._output_id is None:
            return self._output_path is not None and os.path.realpath(candidate) == self._output_path
        try:
            stat_result = os.stat(candidate, follow_symlinks=self._follow_symlinks)
        except OSError:
            return False
        return (stat_result.st_dev, stat_result.st_ino) == self._output_id

    def has_rules(self) -> bool:
        """Return True: this rule always excludes the one output file."""
        return True


def _regular_file_id(fd: int) -> tuple[int, int] | None:
    """Return (device, inode) of ``fd`` if it is a regular file, else None (pipe, tty, error)."""
    try:
        stat_result = os.fstat(fd)
    except OSError:
        return None
    if not stat.S_ISREG(stat_result.st_mode):
        return None
    return (stat_result.st_dev, stat_result.st_ino)


def _fd_path(fd: int) -> str | None:
    """Return the resolved path of the open file ``fd`` on Linux, or None if it cannot be had."""
    try:
        target = os.readlink(f"/proc/self/fd/{fd}")
    except OSError:
        return None
    if not os.path.isabs(target) or target.endswith(" (deleted)"):
        return None
    return os.path.realpath(target)


def _build_exclusion_rules(git_rules: GitIgnoreExclusionRules, args: argparse.Namespace) -> BaseExclusionRules | None:
    """Build composite exclusion rules based on CLI arguments.

    This function intelligently combines different types of exclusion rules
    based on what was specified on the command line. It optimizes for performance
    by avoiding unnecessary composition when only one rule type is needed.

    Args:
        git_rules: Git-based exclusion rules (may be empty if no -e/-i flags).
        args: Parsed command-line arguments.

    Returns:
        Appropriate exclusion rules object, or None if no exclusions specified.
    """
    rules_list: list[BaseExclusionRules] = []

    # Check if git rules have any patterns
    git_has_patterns = bool(getattr(git_rules.spec, "patterns", []))
    if git_has_patterns:
        rules_list.append(git_rules)

    # Add size rules if --max-file-size specified
    if hasattr(args, "max_file_size") and args.max_file_size:
        try:
            from dir2text.exclusion_rules.size_rules import SizeExclusionRules

            rules_list.append(SizeExclusionRules(args.max_file_size, root_dir=args.directory))
        except (ValueError, ImportError) as e:
            # Convert to a more user-friendly error
            if "Invalid size format" in str(e):
                print(
                    f"Error: Invalid size format '{args.max_file_size}'. "
                    f"Use formats like '1GB', '500MB', '2.5K', or raw bytes.",
                    file=sys.stderr,
                )
                sys.exit(2)
            elif "humanfriendly" in str(e):
                print(
                    "Error: humanfriendly library is required for size parsing but not available. "
                    "This shouldn't happen as it's a required dependency.",
                    file=sys.stderr,
                )
                sys.exit(1)
            else:
                raise

    # Never read back the output file being written: the -o file, or a regular
    # file that stdout is redirected to.
    root_dir = Path(args.directory)
    follow_symlinks = bool(getattr(args, "follow_symlinks", False))
    output_rule: _OutputFileExclusionRules | None = None
    if getattr(args, "output", None):
        output_rule = _OutputFileExclusionRules(root_dir, follow_symlinks, output_file=Path(args.output))
    else:
        stdout_fd = sys.stdout.fileno()
        stdout_id = _regular_file_id(stdout_fd)
        if stdout_id is not None:
            output_rule = _OutputFileExclusionRules(
                root_dir,
                follow_symlinks,
                output_id=stdout_id,
                output_path=_fd_path(stdout_fd),
                output_nlink=os.fstat(stdout_fd).st_nlink,
            )
    if output_rule is not None and output_rule.can_appear_in_scan():
        rules_list.append(output_rule)

    # Return appropriate rules object based on what we found
    if len(rules_list) == 0:
        return None  # No exclusions
    elif len(rules_list) == 1:
        return rules_list[0]  # Single rule type - no composition overhead
    else:
        # Multiple rule types - use composite
        from dir2text.exclusion_rules.composite_rules import CompositeExclusionRules

        return CompositeExclusionRules(rules_list)


_WARNING_HANDLER_NAME = "dir2text-cli-warnings"


def _enable_warnings_on_stderr() -> None:
    """Print warnings from the dir2text logger to stderr as ``Warning: <message>``."""
    library_logger = logging.getLogger("dir2text")
    # Replace a handler left by an earlier in-process call rather than stacking another.
    for old in [h for h in library_logger.handlers if h.name == _WARNING_HANDLER_NAME]:
        library_logger.removeHandler(old)
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_WARNING_HANDLER_NAME)
    handler.setFormatter(logging.Formatter("Warning: %(message)s"))
    library_logger.addHandler(handler)
    library_logger.setLevel(logging.WARNING)
    library_logger.propagate = False


def main() -> None:
    """Main entry point for the dir2text command-line interface.

    This function handles command-line argument parsing and orchestrates the
    directory analysis process. It manages output generation and error handling.

    Exit codes:
        0: Successful completion
        1: Runtime error during execution
        2: Command-line syntax error
        126: Permission denied
        130: Interrupted by SIGINT (Ctrl+C)
        141: Broken pipe (SIGPIPE) on Unix-like systems
    """
    setup_signal_handling()

    try:
        # Create the git exclusion rules object that will be populated during parsing
        git_rules = GitIgnoreExclusionRules()

        # Create parser with the git exclusion rules object
        parser = create_parser(git_rules)
        try:
            args = parser.parse_args()
        except SystemExit:
            # argparse calls sys.exit(2) for argument errors
            # or sys.exit(0) for --version
            raise

        # Perform additional validation beyond what argparse supports directly
        validate_args(args)

        # Build appropriate exclusion rules based on CLI arguments
        exclusion_rules = _build_exclusion_rules(git_rules, args)

        # Check if tokenizer is requested but tiktoken is not available
        if args.tokenizer and not check_tiktoken_available():
            raise TokenizerNotAvailableError(
                "Token counting was requested with -t/--tokenizer, but the required tiktoken library is not installed."
            )

        # Map CLI permission actions to internal enum
        perm_action = {
            "ignore": PermissionAction.IGNORE,
            "warn": PermissionAction.WARN,
            "fail": PermissionAction.RAISE,
        }[args.permission_action]

        # The library reports skipped items on the dir2text logger (denied ones only under
        # PermissionAction.WARN); show them on stderr in the CLI's own "Warning: ..." style.
        _enable_warnings_on_stderr()

        # Map CLI binary actions to internal enum
        bin_action = {
            "ignore": BinaryAction.IGNORE,
            "warn": BinaryAction.RAISE,
            "fail": BinaryAction.RAISE,
            "encode": BinaryAction.ENCODE,
        }[args.binary_action]

        try:
            # Initialize StreamingDir2Text with appropriate configuration
            analyzer = StreamingDir2Text(
                directory=args.directory,
                exclusion_rules=exclusion_rules,
                output_format=args.format,
                tokenizer_model=args.tokenizer,
                permission_action=perm_action,
                binary_action=bin_action,
                follow_symlinks=args.follow_symlinks,
            )

            # Set up output
            output_file = args.output if args.output else sys.stdout.fileno()

            # Use SafeWriter as a context manager
            with SafeWriter(output_file) as safe_writer:
                try:
                    # Process tree if enabled
                    if not args.no_tree:
                        for line in analyzer.stream_tree():
                            safe_writer.write(line)

                    # Process contents if enabled
                    if not args.no_contents:
                        # For "warn" mode, use a callback so streaming continues past binary files.
                        # For "fail" mode, let BinaryFileError propagate to terminate processing.
                        def _warn_binary(e: BinaryFileError) -> None:
                            print(f"Warning: {e!s}", file=sys.stderr)

                        on_binary = _warn_binary if args.binary_action == "warn" else None
                        for chunk in analyzer.stream_contents(on_binary_file=on_binary):
                            safe_writer.write(chunk)

                    # Handle summary reporting based on the --summary argument
                    if args.summary:
                        counts = {
                            "directories": analyzer.directory_count,
                            "files": analyzer.file_count,
                            "symlinks": analyzer.symlink_count,
                            "lines": analyzer.line_count,
                            "tokens": analyzer.token_count,
                            "characters": analyzer.character_count,
                        }
                        count_output_str = format_counts(counts)

                        # Determine where to print the summary
                        if args.summary == "stdout" and args.output:
                            # The output goes to a file, so stdout holds only the summary
                            with SafeWriter(sys.stdout.fileno()) as stdout_writer:
                                stdout_writer.write(count_output_str + "\n")
                        elif args.summary in ("stdout", "file"):
                            # Append to the output
                            safe_writer.write("\n" + count_output_str + "\n")
                        elif args.summary == "stderr":
                            # Print to stderr
                            print(count_output_str, file=sys.stderr)

                    # Check if nothing was actually output
                    if args.no_tree and args.no_contents and not args.summary:
                        print(
                            "Warning: Both tree and contents printing were disabled. No output generated.",
                            end="",
                            file=sys.stderr,
                        )

                except BrokenPipeError:
                    pass  # SafeWriter will automatically close in the context manager

        except PermissionError as e:
            # Only "fail" (PermissionAction.RAISE) raises; "ignore" and "warn" skip.
            print(f"Error: {e!s}", file=sys.stderr)
            sys.exit(126)

        except BinaryFileError as e:
            # Only reachable for "fail" mode. "warn" is handled via the on_binary_file
            # callback inside stream_contents(). "ignore" and "encode" do not raise.
            if args.binary_action == "fail":
                print(f"Error: {e!s}", file=sys.stderr)
                sys.exit(1)

    except TokenizerNotAvailableError as e:
        print(f"Error: {e!s}", file=sys.stderr)
        print("To enable token counting, install dir2text with the 'token_counting' extra:", file=sys.stderr)
        print('    pip install "dir2text[token_counting]"', file=sys.stderr)
        print("    # or with uv:", file=sys.stderr)
        print('    uv pip install "dir2text[token_counting]"', file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e!s}", file=sys.stderr)
        sys.exit(1)

    # Handle exit codes based on received signals
    if signal_handler.sigpipe_received.is_set():
        sys.exit(141)
    elif signal_handler.sigint_received.is_set():
        sys.exit(130)


if __name__ == "__main__":
    main()
