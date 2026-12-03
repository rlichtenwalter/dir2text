"""Library behavior for unreadable files and directories and non-UTF-8 text.

The permission action applies to each file before its start tag is written, so
a file that cannot be read is either skipped (IGNORE), reported and skipped
(WARN), or raised as ``PermissionError`` (RAISE), and never leaves a partial
element behind.
"""

import logging
import os
import platform
from collections.abc import Generator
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
    outputs = {rel: "".join(chunks) for _abs, rel, chunks in printer.yield_file_contents()}
    # An unreadable file still yields its tuple, with an iterator that produces nothing.
    return {rel: out for rel, out in outputs.items() if out}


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
    assert seen == ["a.txt", "b.txt"]  # b.txt's iterator raises before producing anything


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


@pytest.mark.parametrize("action", [PermissionAction.IGNORE, PermissionAction.WARN])
def test_unreadable_file_leaves_no_trace_in_streamed_contents(unreadable_file_dir, tmp_path_factory, action):
    """The streamed contents equal those of a tree without the unreadable file: no element, no separator."""
    skipped = "".join(StreamingDir2Text(unreadable_file_dir, permission_action=action).stream_contents())
    other = tmp_path_factory.mktemp("without_b")
    (other / "a.txt").write_text("alpha\n")
    (other / "c.txt").write_text("charlie\n")
    expected = "".join(StreamingDir2Text(other).stream_contents())
    assert skipped == expected
    assert "b.txt" not in skipped


@pytest.mark.parametrize("action", [PermissionAction.IGNORE, PermissionAction.WARN])
def test_unreadable_file_iterator_yields_nothing(unreadable_file_dir, action):
    """An unreadable file still gets a tuple, whose iterator yields nothing."""
    printer = FileContentPrinter(FileSystemTree(unreadable_file_dir, permission_action=action))
    items = {rel: list(chunks) for _abs, rel, chunks in printer.yield_file_contents()}
    assert sorted(items) == ["a.txt", "b.txt", "c.txt"]
    assert items["b.txt"] == []


def test_unreadable_binary_file_is_skipped_when_encoding(tmp_path):
    """An unreadable binary file under ENCODE follows the permission action too."""
    from dir2text.file_system_tree.binary_action import BinaryAction

    (tmp_path / "a.txt").write_text("alpha\n")
    binary = tmp_path / "img.png"
    binary.write_bytes(b"\x89PNG\r\n")
    binary.chmod(0)
    try:
        ignored = FileContentPrinter(FileSystemTree(tmp_path), binary_action=BinaryAction.ENCODE)
        assert {rel: "".join(c) for _a, rel, c in ignored.yield_file_contents()}["img.png"] == ""
        raising = FileContentPrinter(
            FileSystemTree(tmp_path, permission_action=PermissionAction.RAISE), binary_action=BinaryAction.ENCODE
        )
        with pytest.raises(PermissionError, match=r"img\.png"):
            for _a, _rel, chunks in raising.yield_file_contents():
                "".join(chunks)
    finally:
        binary.chmod(0o644)


def test_file_handle_is_closed_when_consumer_closes_generator(tmp_path):
    """Closing a content iterator early closes the file opened before its start tag."""
    (tmp_path / "a.txt").write_text("alpha\n" * 10)
    printer = FileContentPrinter(FileSystemTree(tmp_path))
    ((_abs, _rel, chunks),) = list(printer.yield_file_contents())
    assert isinstance(chunks, Generator)
    next(chunks)  # the start tag: the file is open now
    open_fds = len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else None
    chunks.close()
    if open_fds is not None:
        assert len(os.listdir("/proc/self/fd")) == open_fds - 1
