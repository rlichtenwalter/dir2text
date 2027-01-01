"""Tests for how the run's own output file is kept out of the scan."""

import argparse
import os
import platform
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from dir2text.cli.main import _build_exclusion_rules, _fd_path, _OutputFileExclusionRules, main
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

posix_only = pytest.mark.skipif(platform.system() == "Windows", reason="needs POSIX links and /proc")
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs /proc/self/fd")


def run_main(argv: list[str]) -> int:
    """Run the CLI in-process and return its exit status."""
    with patch("sys.argv", ["dir2text", *argv]):
        try:
            main()
        except SystemExit as exc:
            return int(exc.code or 0)
    return 0


def build_rules(directory: Path, output: Path | None, follow_symlinks: bool = False):
    """Call _build_exclusion_rules the way main() does for an -o run (or stdout when output is None)."""
    args = argparse.Namespace(directory=directory, output=output, follow_symlinks=follow_symlinks, max_file_size=None)
    return _build_exclusion_rules(GitIgnoreExclusionRules(), args)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    (proj / "sub").mkdir(parents=True)
    (proj / "a.txt").write_text("alpha\n")
    (proj / "sub" / "b.txt").write_text("beta\n")
    return proj


def test_output_outside_root_installs_no_rule(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Where paths are case-sensitive, an output file elsewhere cannot appear in the scan, so no rule is built."""
    monkeypatch.setattr(sys, "platform", "linux")
    output = tmp_path / "out.xml"
    assert build_rules(project, output) is None
    output.write_text("existing\n")
    assert build_rules(project, output) is None


@pytest.mark.parametrize("platform_name", ["darwin", "win32", "cygwin"])
def test_output_outside_root_keeps_rule_on_case_insensitive_platforms(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform_name: str
):
    """One file can have several spellings there, so the rule stays but excludes nothing in the scan."""
    output = tmp_path / "out.xml"
    output.write_text("existing\n")
    monkeypatch.setattr(sys, "platform", platform_name)
    rule = build_rules(project, output)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert not rule.exclude("a.txt")
    assert not rule.exclude("sub/b.txt")


def test_output_outside_root_does_not_change_the_scan(project: Path, tmp_path: Path):
    """Whether or not a rule is installed, every file in the scan is still printed."""
    output = tmp_path / "out.xml"
    assert run_main([str(project), "-o", str(output)]) == 0
    assert "a.txt" in output.read_text()


@posix_only
def test_output_outside_root_with_hard_link_keeps_rule(project: Path, tmp_path: Path):
    """A second link could lie inside the scan, so the inode rule stays."""
    output = tmp_path / "out.xml"
    output.write_text("existing\n")
    os.link(output, project / "alias.xml")
    rule = build_rules(project, output)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("alias.xml")
    assert not rule.exclude("a.txt")


@posix_only
def test_output_outside_root_with_followed_symlinks_keeps_rule(project: Path, tmp_path: Path):
    """With symlinks followed, a link inside the scan may lead to the output, so the rule stays."""
    output = tmp_path / "out.xml"
    output.write_text("existing\n")
    (project / "link.xml").symlink_to(output)
    rule = build_rules(project, output, follow_symlinks=True)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("link.xml")
    assert not rule.exclude("a.txt")


def test_output_inside_root_matches_by_path(project: Path):
    """An existing single-link output inside the root is matched by its relative path."""
    output = project / "sub" / "out.xml"
    output.write_text("previous\n")
    rule = build_rules(project, output)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("sub/out.xml")
    assert not rule.exclude("out.xml")
    assert not rule.exclude("sub/b.txt")
    assert not rule.exclude("sub/")


def test_not_yet_existing_output_inside_root(project: Path):
    """A -o target that does not exist yet is matched by path and excluded on the first run."""
    output = project / "new.xml"
    rule = build_rules(project, output)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("new.xml")
    assert not rule.exclude("a.txt")
    assert run_main([str(project), "-o", str(output)]) == 0
    assert "new.xml" not in output.read_text()
    assert "a.txt" in output.read_text()


def test_relative_directory_and_output(project: Path, monkeypatch: pytest.MonkeyPatch):
    """Relative spellings of the root and the output resolve to the same file."""
    monkeypatch.chdir(project.parent)
    rule = build_rules(Path("proj"), Path("proj/./sub/../out.xml"))
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("out.xml")


@posix_only
def test_output_inside_root_via_hard_link(project: Path):
    """With several hard links the inode is matched, so every name is excluded."""
    output = project / "out.xml"
    output.write_text("previous\n")
    os.link(output, project / "sub" / "alias.xml")
    rule = build_rules(project, output)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("out.xml")
    assert rule.exclude("sub/alias.xml")
    assert not rule.exclude("a.txt")
    assert run_main([str(project), "--no-contents", "-o", str(output)]) == 0
    assert "alias.xml" not in output.read_text()


@posix_only
def test_output_inside_root_via_followed_symlink(project: Path, tmp_path: Path):
    """With symlinks followed, a link to the output is excluded under its own name."""
    output = tmp_path / "out.xml"
    output.write_text("previous\n")
    (project / "link.xml").symlink_to(output)
    assert run_main([str(project), "--follow-symlinks", "--no-contents", "-o", str(output)]) == 0
    assert "link.xml" not in output.read_text()
    assert "a.txt" in output.read_text()


@posix_only
def test_output_symlink_into_root_is_excluded(project: Path, tmp_path: Path):
    """An -o path that is a symlink to a file inside the root writes there, and that file is excluded."""
    target = project / "real.xml"
    target.write_text("previous\n")
    link = tmp_path / "link.xml"
    link.symlink_to(target)
    rule = build_rules(project, link)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("real.xml")


@linux_only
def test_stdout_redirect_inside_root_matches_by_path(project: Path):
    """Stdout redirected to a file inside the root yields a path-matching rule."""
    output = project / "sub" / "out.xml"
    with output.open("w") as redirected, patch("sys.stdout", redirected):
        rule = build_rules(project, None)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("sub/out.xml")
    assert not rule.exclude("a.txt")


@linux_only
def test_stdout_redirect_outside_root_installs_no_rule(project: Path, tmp_path: Path):
    """Stdout redirected to a file outside the root needs no rule."""
    with (tmp_path / "out.xml").open("w") as redirected, patch("sys.stdout", redirected):
        assert build_rules(project, None) is None


@linux_only
def test_stdout_redirect_with_hard_link_keeps_inode_rule(project: Path, tmp_path: Path):
    """A redirected file with a second link inside the root is matched by inode."""
    output = tmp_path / "out.xml"
    with output.open("w") as redirected, patch("sys.stdout", redirected):
        os.link(output, project / "alias.xml")
        rule = build_rules(project, None)
    assert isinstance(rule, _OutputFileExclusionRules)
    assert rule.exclude("alias.xml")


@linux_only
def test_stdout_redirect_deleted_file_keeps_rule(project: Path, tmp_path: Path):
    """If the redirected file's path cannot be had (deleted), the conservative rule is kept."""
    output = tmp_path / "gone.xml"
    with output.open("w") as redirected, patch("sys.stdout", redirected):
        output.unlink()
        assert _fd_path(redirected.fileno()) is None
        assert isinstance(build_rules(project, None), _OutputFileExclusionRules)
