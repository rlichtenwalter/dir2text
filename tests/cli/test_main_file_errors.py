"""CLI behavior for files the run cannot or must not read.

These run ``main()`` in-process against small real directories: an output file
inside the scanned directory, an unreadable file or directory under each
permission action, and a text file that is not valid UTF-8.
"""

import os
import platform
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from dir2text.cli.main import main

needs_posix_permissions = pytest.mark.skipif(
    platform.system() == "Windows" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permission bits enforced (not Windows, not root)",
)


def run_main(argv: list[str]) -> int:
    """Run the CLI in-process and return its exit status."""
    with patch("sys.argv", ["dir2text", *argv]):
        try:
            main()
        except SystemExit as exc:
            return int(exc.code or 0)
    return 0


def assert_file_elements_balanced(output: str) -> None:
    """Every <file ...> start tag in the XML output has its </file> end tag."""
    assert len(re.findall(r"<file ", output)) == output.count("</file>"), output


@pytest.fixture
def project_with_unreadable_file(tmp_path: Path):
    """Three text files, the middle one unreadable (mode 000)."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("alpha\n")
    (project / "b.txt").write_text("bravo\n")
    (project / "c.txt").write_text("charlie\n")
    (project / "b.txt").chmod(0)
    yield project
    (project / "b.txt").chmod(0o644)


@pytest.fixture
def project_with_locked_directory(tmp_path: Path):
    """A readable directory beside one that cannot be listed (mode 000)."""
    project = tmp_path / "proj"
    (project / "locked").mkdir(parents=True)
    (project / "locked" / "hidden.txt").write_text("hidden\n")
    (project / "z").mkdir()
    (project / "z" / "seen.txt").write_text("seen\n")
    (project / "locked").chmod(0)
    yield project
    (project / "locked").chmod(0o755)


def test_output_file_inside_scanned_directory_is_excluded(tmp_path: Path):
    """A rerun with ``-o`` inside the scanned directory leaves its own output file out.

    ``--no-contents`` keeps this safe should the exclusion regress: the tree only
    lists the file, so a regression fails the assertion instead of reading the
    output back while writing it. The end-to-end run with contents is in
    tests/integration/test_cli.py.
    """
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("alpha\n")
    output = project / "out.xml"

    for _ in range(2):  # the second run is the one that finds out.xml on disk
        assert run_main([str(project), "--no-contents", "-o", str(output)]) == 0

    content = output.read_text()
    assert "a.txt" in content
    assert "out.xml" not in content


def test_output_file_excluded_under_another_name(tmp_path: Path):
    """The output file is matched by inode, so a hard link to it is excluded too."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("alpha\n")
    output = project / "out.xml"
    output.write_text("previous run\n")
    os.link(output, project / "alias.xml")

    assert run_main([str(project), "--no-contents", "-o", str(output)]) == 0

    content = output.read_text()
    assert "a.txt" in content
    assert "alias.xml" not in content


@needs_posix_permissions
def test_unreadable_file_is_skipped_with_default_permission_action(project_with_unreadable_file, tmp_path):
    """With the default ``-P ignore`` an unreadable file is skipped and the run succeeds."""
    output = tmp_path / "out.xml"
    status = run_main([str(project_with_unreadable_file), "-o", str(output)])

    content = output.read_text()
    assert status == 0
    assert "alpha" in content
    assert "charlie" in content
    assert '<file path="b.txt"' not in content
    assert_file_elements_balanced(content)


@needs_posix_permissions
def test_unreadable_file_warns_and_continues(project_with_unreadable_file, tmp_path, capfd):
    """``-P warn`` reports an unreadable file on stderr and processes the rest."""
    output = tmp_path / "out.xml"
    status = run_main([str(project_with_unreadable_file), "-P", "warn", "-o", str(output)])

    content = output.read_text()
    stderr = capfd.readouterr().err
    assert status == 0
    assert "Warning:" in stderr
    assert "b.txt" in stderr
    assert "alpha" in content
    assert "charlie" in content
    assert '<file path="b.txt"' not in content
    assert_file_elements_balanced(content)


@needs_posix_permissions
def test_unreadable_file_fails_cleanly(project_with_unreadable_file, tmp_path, capfd):
    """``-P fail`` stops with status 126 before writing any part of the unreadable file."""
    output = tmp_path / "out.xml"
    status = run_main([str(project_with_unreadable_file), "-P", "fail", "-o", str(output)])

    content = output.read_text()
    assert status == 126
    assert "b.txt" in capfd.readouterr().err
    assert '<file path="b.txt"' not in content
    assert_file_elements_balanced(content)


@needs_posix_permissions
def test_locked_directory_warns_and_continues(project_with_locked_directory, tmp_path, capfd):
    """``-P warn`` reports an unlistable directory on stderr and still produces output."""
    output = tmp_path / "out.xml"
    status = run_main([str(project_with_locked_directory), "-P", "warn", "-o", str(output)])

    content = output.read_text()
    stderr = capfd.readouterr().err
    assert status == 0
    assert "Warning:" in stderr
    assert "locked" in stderr
    assert "seen" in content
    assert_file_elements_balanced(content)


def test_non_utf8_text_file_is_output_well_formed(tmp_path: Path):
    """A text file that is not valid UTF-8 is output with replacement characters."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_bytes(b"caf\xe9 au lait\n")
    (project / "b.txt").write_text("ok\n")
    output = tmp_path / "out.xml"

    status = run_main([str(project), "-o", str(output)])

    content = output.read_text(encoding="utf-8")
    assert status == 0
    assert "caf� au lait" in content
    assert "ok" in content
    assert_file_elements_balanced(content)


def test_stdout_redirected_into_scanned_directory_is_excluded(tmp_path: Path):
    """``dir2text proj > proj/out.xml`` leaves its own output file out.

    ``--no-contents`` keeps this safe should the exclusion regress (see above);
    the end-to-end run with contents is in tests/integration/test_cli.py.
    """
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("alpha\n")
    output = project / "out.xml"

    # The CLI writes to sys.stdout's file descriptor, as a shell redirection sets it up.
    with output.open("w") as redirected, patch("sys.stdout", redirected):
        status = run_main([str(project), "--no-contents"])

    content = output.read_text()
    assert status == 0
    assert "a.txt" in content
    assert "out.xml" not in content


@pytest.mark.parametrize(
    "data",
    [
        "café\n".encode("utf-16"),  # with BOM
        "café\n".encode("utf-16-le"),  # without BOM
        b"bell\x07 and form feed\x0c\n",
    ],
    ids=["utf16-bom", "utf16-no-bom", "control-chars"],
)
def test_xml_output_is_well_formed(tmp_path: Path, data: bytes):
    """XML output parses whatever bytes a text-classed file holds."""
    import xml.etree.ElementTree as ET

    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_bytes(data)
    output = tmp_path / "out.xml"

    status = run_main([str(project), "--no-tree", "-o", str(output)])

    content = output.read_text(encoding="utf-8")
    assert status == 0
    root = ET.fromstring(f"<root>{content}</root>")  # noqa: S314 - our own output, see above
    assert [element.get("path") for element in root] == ["a.txt"]
