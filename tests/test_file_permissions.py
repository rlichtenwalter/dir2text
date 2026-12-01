"""Library behavior for unreadable files and directories and non-UTF-8 text.

The permission action applies to each file before its start tag is written, so
a file that cannot be read is either skipped (IGNORE), reported and skipped
(WARN), or raised as ``PermissionError`` (RAISE), and never leaves a partial
element behind.
"""

import logging
import os
import platform
from pathlib import Path

import pytest

from dir2text.dir2text import StreamingDir2Text
from dir2text.file_content_printer import FileContentPrinter
from dir2text.file_system_tree.file_system_tree import FileSystemTree
from dir2text.file_system_tree.permission_action import PermissionAction

pytestmark = pytest.mark.skipif(
    platform.system() == "Windows" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permission bits enforced (not Windows, not root)",
)


@pytest.fixture
def unreadable_file_dir(tmp_path: Path):
    """Two readable text files around an unreadable one."""
    (tmp_path / "a.txt").write_text("alpha\n")
    (tmp_path / "b.txt").write_text("bravo\n")
    (tmp_path / "c.txt").write_text("charlie\n")
    (tmp_path / "b.txt").chmod(0)
    yield tmp_path
    (tmp_path / "b.txt").chmod(0o644)


@pytest.fixture
def locked_dir(tmp_path: Path):
    """A directory that cannot be listed beside a readable file."""
    (tmp_path / "locked").mkdir()
    (tmp_path / "locked" / "hidden.txt").write_text("hidden\n")
    (tmp_path / "seen.txt").write_text("seen\n")
    (tmp_path / "locked").chmod(0)
    yield tmp_path
    (tmp_path / "locked").chmod(0o755)


def collect(printer: FileContentPrinter) -> dict[str, str]:
    """Return each yielded file's relative path mapped to its formatted output."""
    return {rel: "".join(chunks) for _abs, rel, chunks in printer.yield_file_contents()}


def test_permission_action_warn_value():
    """WARN is a permission action alongside IGNORE and RAISE."""
    assert PermissionAction("warn") is PermissionAction.WARN


@pytest.mark.parametrize("action", [PermissionAction.IGNORE, PermissionAction.WARN])
def test_unreadable_file_is_skipped(unreadable_file_dir, action):
    """IGNORE and WARN skip an unreadable file entirely, start tag included."""
    printer = FileContentPrinter(FileSystemTree(unreadable_file_dir, permission_action=action))
    outputs = collect(printer)
    assert sorted(outputs) == ["a.txt", "c.txt"]
    assert "alpha" in outputs["a.txt"]


def test_unreadable_file_warn_logs(unreadable_file_dir, caplog):
    """WARN reports the skipped file through the dir2text logger."""
    printer = FileContentPrinter(FileSystemTree(unreadable_file_dir, permission_action=PermissionAction.WARN))
    with caplog.at_level(logging.WARNING, logger="dir2text"):
        collect(printer)
    assert any("b.txt" in record.getMessage() for record in caplog.records)


def test_unreadable_file_raise_happens_before_start_tag(unreadable_file_dir):
    """RAISE surfaces a PermissionError before any output for the unreadable file."""
    printer = FileContentPrinter(FileSystemTree(unreadable_file_dir, permission_action=PermissionAction.RAISE))
    seen: list[str] = []
    with pytest.raises(PermissionError, match=r"b\.txt"):
        for _abs, rel, chunks in printer.yield_file_contents():
            seen.append(rel)
            "".join(chunks)
    assert seen == ["a.txt"]


def test_locked_directory_warn_logs_and_keeps_node(locked_dir, caplog):
    """WARN reports an unlistable directory and keeps traversing."""
    tree = FileSystemTree(locked_dir, permission_action=PermissionAction.WARN)
    with caplog.at_level(logging.WARNING, logger="dir2text"):
        files = [rel for _abs, rel in tree.iterate_files()]
    assert files == ["seen.txt"]
    assert "locked/" in tree.get_tree_representation()
    assert any("locked" in record.getMessage() for record in caplog.records)


def test_streaming_dir2text_accepts_warn_string(locked_dir):
    """The documented ``permission_action="warn"`` is accepted by the library."""
    analyzer = StreamingDir2Text(locked_dir, permission_action="warn")
    assert "seen" in "".join(analyzer.stream_contents())
