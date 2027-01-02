"""Tests for symlinks, special files and unusual names in the scanned tree."""

import logging
import os
import signal
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.base_rules import BaseExclusionRules
from dir2text.exclusion_rules.composite_rules import CompositeExclusionRules
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules
from dir2text.exclusion_rules.size_rules import SizeExclusionRules
from dir2text.file_system_tree.file_system_tree import FileSystemTree

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX file names and file types")


def git_rules(*patterns: str) -> GitIgnoreExclusionRules:
    rules = GitIgnoreExclusionRules()
    for pattern in patterns:
        rules.add_rule(pattern)
    return rules


def files(tree: FileSystemTree) -> list[str]:
    return sorted(Path(rel).as_posix() for _, rel in tree.iterate_files())


def symlinks(tree: FileSystemTree) -> dict[str, str]:
    return {Path(rel).as_posix(): target for _, rel, target in tree.iterate_symlinks()}


def populate(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name}\n")


@posix_only
@pytest.mark.parametrize("target", ["odd", "a.txt/foo", "missing"])
@pytest.mark.parametrize("follow", [False, True])
def test_unresolvable_symlink_keeps_siblings(tmp_path: Path, target: str, follow: bool) -> None:
    """A link to itself, through a file, or to nothing is listed and hides nothing else."""
    populate(tmp_path, "a.txt", "z.txt", "zdir/q.txt")
    (tmp_path / "odd").symlink_to(target)

    tree = FileSystemTree(tmp_path, follow_symlinks=follow)

    assert files(tree) == ["a.txt", "z.txt", "zdir/q.txt"]
    assert symlinks(tree) == {"odd": target}
    assert tree.get_symlink_count() == 1
    assert f"odd → {target} [symlink]" in tree.get_tree_representation()


@posix_only
def test_follow_reports_dangling_symlink_in_contents(tmp_path: Path) -> None:
    populate(tmp_path, "a.txt", "z.txt")
    (tmp_path / "m").symlink_to("nope")

    output = "".join(StreamingDir2Text(tmp_path, follow_symlinks=True).stream_contents())

    assert '<symlink path="m" target="nope" />' in output
    assert '<file path="z.txt"' in output


@posix_only
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores permissions")
def test_symlink_into_unreadable_directory_keeps_siblings_with_rules(tmp_path: Path) -> None:
    root = tmp_path / "root"
    populate(root, "a.txt", "z.txt")
    private = tmp_path / "private"
    (private / "sub").mkdir(parents=True)
    (root / "m").symlink_to("../private/sub")
    private.chmod(0)
    try:
        tree = FileSystemTree(root, exclusion_rules=git_rules("unrelated"))
        assert files(tree) == ["a.txt", "z.txt"]
        assert symlinks(tree) == {"m": "../private/sub"}
    finally:
        private.chmod(0o700)


@posix_only
@pytest.mark.parametrize("follow", [False, True])
def test_root_given_as_symlink_is_scanned(tmp_path: Path, follow: bool) -> None:
    populate(tmp_path / "real", "f.txt", "d/g.txt")
    (tmp_path / "link").symlink_to("real")

    tree = FileSystemTree(tmp_path / "link", follow_symlinks=follow)

    assert files(tree) == ["d/g.txt", "f.txt"]
    assert symlinks(tree) == {}
    assert tree.get_directory_count() == 1


@posix_only
def test_link_to_ancestor_shows_target_unless_followed(tmp_path: Path) -> None:
    populate(tmp_path, "d/e/f.txt")
    (tmp_path / "d" / "up").symlink_to("..")

    plain = FileSystemTree(tmp_path)
    assert symlinks(plain) == {"d/up": ".."}
    assert "up → .. [symlink]" in plain.get_tree_representation()

    followed = FileSystemTree(tmp_path, follow_symlinks=True)
    assert files(followed) == ["d/e/f.txt"]
    assert symlinks(followed) == {}
    assert followed.get_symlink_count() == 0
    # The hidden loop must not leave its sibling looking like a middle child.
    assert followed.get_tree_representation().splitlines()[1:] == [
        "└── d/",
        "    └── e/",
        "        └── f.txt",
    ]


@posix_only
def test_followed_links_respect_exclusions_on_their_target(tmp_path: Path) -> None:
    root = tmp_path / "root"
    populate(root, "build/out.txt", "build/sub/deep.txt", "data/keep.txt", "data/secret.txt", "src/a.py", ".env")
    populate(tmp_path, "outside/build/o.txt")
    links = {
        "to_dir": "../build",
        "to_subdir": "../build/sub",
        "to_file": "../.env",
        "to_data": "../data",
        "to_outside": "../../outside",
    }
    for name, target in links.items():
        (root / "src" / name).symlink_to(target)

    tree = FileSystemTree(root, exclusion_rules=git_rules("/build/", "/.env", "/data/secret.txt"), follow_symlinks=True)

    assert files(tree) == ["data/keep.txt", "src/a.py", "src/to_data/keep.txt", "src/to_outside/build/o.txt"]


@posix_only
def test_unfollowed_link_to_excluded_target_is_still_listed(tmp_path: Path) -> None:
    populate(tmp_path, "build/out.txt")
    (tmp_path / "link").symlink_to("build")

    tree = FileSystemTree(tmp_path, exclusion_rules=git_rules("build/"))

    assert files(tree) == []
    assert symlinks(tree) == {"link": "build"}


@pytest.fixture
def fail_if_blocked() -> Iterator[None]:
    """Interrupt a test that waits on a named pipe, so that it fails instead of hanging."""

    def interrupt(signum: int, frame: object) -> None:
        raise TimeoutError("opened a named pipe")

    previous = signal.signal(signal.SIGALRM, interrupt)
    signal.alarm(10)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, previous)


@posix_only
@pytest.mark.usefixtures("fail_if_blocked")
@pytest.mark.parametrize("name", ["pipe", "pipe.png", "pipe.txt"])
def test_named_pipe_is_listed_but_not_opened(tmp_path: Path, name: str, caplog: pytest.LogCaptureFixture) -> None:
    populate(tmp_path, "z.txt")
    os.mkfifo(tmp_path / name)
    analyzer = StreamingDir2Text(tmp_path)

    assert f"── {name}\n" in "".join(analyzer.stream_tree())
    with caplog.at_level(logging.WARNING, logger="dir2text"):
        contents = "".join(analyzer.stream_contents())

    assert f'path="{name}"' not in contents
    assert '<file path="z.txt"' in contents
    assert caplog.messages == [f"Skipping contents of {name}: not a regular file"]


@posix_only
def test_backslash_in_name_is_not_a_separator(tmp_path: Path) -> None:
    (tmp_path / "a\\b.txt").write_text("x" * 100)
    (tmp_path / "c.txt").write_text("x" * 100)

    assert files(FileSystemTree(tmp_path, exclusion_rules=SizeExclusionRules(10, root_dir=tmp_path))) == []
    assert files(FileSystemTree(tmp_path, exclusion_rules=git_rules("a/"))) == ["a\\b.txt", "c.txt"]


@pytest.mark.skipif(sys.platform != "linux", reason="needs a file system that accepts any bytes in names")
def test_non_utf8_name_is_printable(tmp_path: Path) -> None:
    (tmp_path / os.fsdecode(b"caf\xe9.txt")).write_text("x\n")

    representation = FileSystemTree(tmp_path).get_tree_representation()

    assert "caf\N{REPLACEMENT CHARACTER}.txt" in representation
    representation.encode("utf-8")


@pytest.mark.parametrize(
    ("patterns", "expected"),
    # The expected lists are the output of `git ls-files --others --exclude-from`.
    [
        (("*", "!*/", "!*.py"), ["src/pkg/in.py", "sub/in.py", "top.py"]),
        (
            ("build", "!build/"),
            ["build/x", "logs/a.log", "src/pkg/in.py", "src/pkg/n.log", "sub/in.py", "top.py", "top.txt"],
        ),
        (("*.log", "!logs/"), ["build/x", "src/pkg/in.py", "sub/in.py", "top.py", "top.txt"]),
        (
            ("logs/*", "!logs/a.log"),
            ["build/x", "logs/a.log", "src/pkg/in.py", "src/pkg/n.log", "sub/in.py", "top.py", "top.txt"],
        ),
        (
            ("logs/", "!logs/a.log"),
            ["build/x", "src/pkg/in.py", "src/pkg/n.log", "sub/in.py", "top.py", "top.txt"],
        ),
        # Re-including a directory does not re-include an excluded directory inside it.
        (("pkg/", "!src"), ["build/x", "logs/a.log", "sub/in.py", "top.py", "top.txt"]),
        (("/*", "!/src/", "src/*", "!src/pkg/"), ["src/pkg/in.py", "src/pkg/n.log"]),
    ],
)
def test_patterns_exclude_what_git_ignores(tmp_path: Path, patterns: tuple[str, ...], expected: list[str]) -> None:
    populate(tmp_path, "top.py", "top.txt", "sub/in.py", "build/x", "logs/a.log", "src/pkg/in.py", "src/pkg/n.log")
    rules = git_rules(*patterns)
    composite = CompositeExclusionRules([rules, SizeExclusionRules("1MB", root_dir=tmp_path)])

    assert files(FileSystemTree(tmp_path, exclusion_rules=rules)) == expected
    assert files(FileSystemTree(tmp_path, exclusion_rules=composite)) == expected


@pytest.mark.parametrize(
    ("patterns", "expected"),
    # As above, from `git ls-files`.
    [
        (("*", "!/docs", "!**/docs/**"), ["docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
        (("/docs/*", "!**/docs/**"), ["build/o", "docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
        (("*", "!***"), ["build/o", "docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
        (("***",), []),
        (("*", "!/docs", "!docs/***"), ["docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
        (("docs/***",), ["build/o"]),
        (("***/o",), ["docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
        (("build", "!/"), ["docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
        (("/",), ["build/o", "docs/api/x.md", "docs/docs/guide.md", "docs/index.md"]),
    ],
)
def test_unusual_patterns_exclude_what_git_ignores(
    tmp_path: Path, patterns: tuple[str, ...], expected: list[str]
) -> None:
    populate(tmp_path, "docs/index.md", "docs/api/x.md", "docs/docs/guide.md", "build/o")

    tree = FileSystemTree(tmp_path, exclusion_rules=git_rules(*patterns))

    assert files(tree) == expected
    if not expected:
        assert tree.get_directory_count() == 0


def test_subclass_of_composite_rules_keeps_its_own_exclude(tmp_path: Path) -> None:
    class Custom(CompositeExclusionRules):
        def exclude(self, path: str) -> bool:
            return path.endswith(".py") or super().exclude(path)

    populate(tmp_path, "a.py", "b.log", "c.txt")

    assert files(FileSystemTree(tmp_path, exclusion_rules=Custom([git_rules("*.log")]))) == ["c.txt"]


def test_subclass_of_git_rules_keeps_its_own_exclude(tmp_path: Path) -> None:
    class Custom(GitIgnoreExclusionRules):
        def exclude(self, path: str) -> bool:
            return path == "skip" or super().exclude(path)

    populate(tmp_path, "skip/a.txt", "keep/b.txt", "keep/c.log")
    rules = Custom()
    rules.add_rule("*.log")

    assert files(FileSystemTree(tmp_path, exclusion_rules=rules)) == ["keep/b.txt"]


def test_custom_rule_matching_a_bare_directory_name_still_applies(tmp_path: Path) -> None:
    class BareName(BaseExclusionRules):
        def exclude(self, path: str) -> bool:
            return path == "skip"

        def has_rules(self) -> bool:
            return True

    populate(tmp_path, "skip/a.txt", "keep/b.txt")

    assert files(FileSystemTree(tmp_path, exclusion_rules=BareName())) == ["keep/b.txt"]
    composite = CompositeExclusionRules([git_rules("*.log"), BareName()])
    assert files(FileSystemTree(tmp_path, exclusion_rules=composite)) == ["keep/b.txt"]
