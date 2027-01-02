"""File system tree representation with configurable exclusion rules.

This module provides the main FileSystemTree class for building and manipulating
tree representations of directory structures, with support for excluding files
and directories based on specified rules.
"""

import contextlib
import logging
import os
import re
import stat
from collections.abc import Iterator
from pathlib import Path

from dir2text.exclusion_rules.base_rules import BaseExclusionRules
from dir2text.file_system_tree.file_identifier import FileIdentifier
from dir2text.file_system_tree.file_system_node import FileSystemNode
from dir2text.file_system_tree.permission_action import PermissionAction
from dir2text.types import PathType

logger = logging.getLogger(__name__)

# Stands in for the target of a followed link that leads back to a directory above it.
_LOOP_MARKER = "[loop detected]"

# How Python represents bytes in a file name that are not valid UTF-8.
_SURROGATES = re.compile("[\ud800-\udfff]")


class FileSystemTree:
    """A tree representation of a directory structure with support for exclusion rules.

    This class builds and maintains a tree representation of a directory structure,
    optionally filtering files and directories based on provided exclusion rules.
    It supports lazy tree building, directory/file counting, and both streaming and
    complete tree representations.

    The tree is built lazily on first access and can be refreshed to reflect filesystem
    changes. Both full tree access and iterative file listing are supported.

    Symbolic Link Behavior:
        By default, symbolic links are detected and represented as symlink nodes in the tree.
        When the follow_symlinks option is True, the contents of the symlink targets are
        included in the tree, and symlink loop detection prevents infinite recursion.

    Permission Handling:
        Permission errors during traversal can be handled in three ways:
        - IGNORE (default): Silently skip inaccessible files/directories
        - WARN: Skip inaccessible files/directories and log a warning
        - RAISE: Immediately raise PermissionError when access is denied

    Attributes:
        root_path (PathType): The absolute path to the root directory.
        exclusion_rules (Optional[BaseExclusionRules]): Rules for excluding files/directories.
        permission_action (PermissionAction): How to handle permission errors.
        follow_symlinks (bool): Whether to follow symbolic links during traversal.

    Example:
        >>> # Create a tree for the current directory without exclusions
        >>> tree = FileSystemTree(".")  # doctest: +SKIP
        >>> # Print the complete tree
        >>> print(tree.get_tree_representation())  # doctest: +SKIP
        .
        ├── file1.txt
        └── subdir/
            └── file2.txt
    """

    def __init__(
        self,
        root_path: PathType,
        exclusion_rules: BaseExclusionRules | None = None,
        permission_action: PermissionAction = PermissionAction.IGNORE,
        follow_symlinks: bool = False,
    ) -> None:
        """Initialize a FileSystemTree.

        Args:
            root_path: Path to the root directory to represent. Can be any path-like object.
            exclusion_rules: Rules for excluding files and directories. Defaults to None.
            permission_action: How to handle permission errors during traversal.
                Defaults to IGNORE.
            follow_symlinks: Whether to follow symbolic links during traversal.
                Defaults to False.

        Example:
            >>> tree = FileSystemTree(".")  # doctest: +SKIP
            >>> # Access causes lazy tree building
            >>> tree.get_file_count()  # doctest: +SKIP
            42
        """
        self.root_path = Path(root_path)
        self.exclusion_rules = exclusion_rules
        self.permission_action = permission_action
        self.follow_symlinks = follow_symlinks
        self._tree: FileSystemNode | None = None
        self._file_count: int = 0
        self._directory_count: int = 0
        self._symlink_count: int = 0

    def get_tree(self) -> FileSystemNode | None:
        """Get the root node of the filesystem tree.

        Builds the tree if it hasn't been built yet. The tree is built lazily on first
        access to avoid unnecessary filesystem operations.

        Returns:
            The root node of the tree, or None if the tree couldn't be built.

        Raises:
            FileNotFoundError: If the root path doesn't exist.
            NotADirectoryError: If the root path isn't a directory.
            PermissionError: If permission is denied and permission_action is RAISE.

        Example:
            >>> tree = FileSystemTree(".")  # doctest: +SKIP
            >>> root = tree.get_tree()  # doctest: +SKIP
            >>> root.name  # doctest: +SKIP
            '.'
        """
        if self._tree is None:
            self._build_tree()
        return self._tree

    def _build_tree(self) -> None:
        """Build the filesystem tree from the root path.

        Creates a tree representation of the filesystem starting at root_path,
        respecting any configured exclusion rules. Also counts the total number
        of files and directories.

        Raises:
            FileNotFoundError: If the root path doesn't exist.
            NotADirectoryError: If the root path isn't a directory.
            PermissionError: If permission is denied and permission_action is RAISE.
        """
        if not self.root_path.exists():
            raise FileNotFoundError(f"Root path does not exist: {self.root_path}")
        if not self.root_path.is_dir():
            raise NotADirectoryError(f"Root path is not a directory: {self.root_path}")

        # Set to track visited inodes during traversal to prevent symlink loops
        visited_inodes: set[FileIdentifier] = set()

        # Build the tree structure
        self._tree = self._create_node(self.root_path, "", visited_inodes)

        # Set the root node name to the resolved directory name
        if self._tree:
            self._tree.name = self.root_path.resolve().name
            # Establish a canonical child order so iterate_files, iterate_symlinks,
            # and get_tree_representation all walk the tree in the same order.
            self._sort_children_canonical(self._tree)

        self._count_files_and_directories()

    def _sort_children_canonical(self, node: FileSystemNode) -> None:
        """Sort a node's children in canonical order, recursively.

        Canonical order: directories first, then files/symlinks, both alphabetized
        case-insensitively by name. This matches the key used by the tree renderer
        in `stream_tree_representation`, so every consumer of the tree sees the same
        ordering.
        """
        node.children = tuple(sorted(node.children, key=lambda n: (not n.is_dir, n.name.lower())))
        for child in node.children:
            self._sort_children_canonical(child)

    def _is_excluded(self, relative_path: str, is_dir: bool, is_symlink: bool) -> bool:
        """Check a path against the exclusion rules.

        Args:
            relative_path: Path relative to the root directory, without a trailing slash.
            is_dir: Whether the tree treats the entry as a directory.
            is_symlink: Whether the entry is a symbolic link.

        Returns:
            True if the entry should be left out of the tree.
        """
        rules = self.exclusion_rules
        if rules is None or not relative_path:
            return False
        # A directory-only pattern such as "build/" also excludes a symlink named "build".
        return rules.exclude_entry(relative_path, is_dir) or (
            is_symlink and not is_dir and rules.exclude_entry(relative_path, True)
        )

    def _is_target_excluded(self, real_path: str, is_dir: bool) -> bool:
        """Check whether a followed link leads to an excluded path, or to one inside an excluded directory.

        Args:
            real_path: Path of the link's target relative to the root directory.
            is_dir: Whether the target is a directory.

        Returns:
            True if the target, or a directory above it, is excluded.
        """
        parts = real_path.split("/")
        return any(
            self._is_excluded("/".join(parts[:depth]), is_dir=True, is_symlink=False) for depth in range(1, len(parts))
        ) or self._is_excluded(real_path, is_dir=is_dir, is_symlink=False)

    def _path_inside_root(self, path: Path) -> str | None:
        """Resolve a path and return it relative to the root directory, or None if it lies outside."""
        root = os.path.realpath(self.root_path)
        resolved = os.path.realpath(path)
        if resolved == root:
            return ""
        prefix = root.rstrip(os.sep) + os.sep
        if not resolved.startswith(prefix):
            return None
        relative = resolved[len(prefix) :]
        return relative if os.sep == "/" else relative.replace(os.sep, "/")

    def _create_node(
        self,
        path: Path,
        relative_path: str,
        visited_inodes: set[FileIdentifier],
        parent: FileSystemNode | None = None,
        real_path: str | None = "",
    ) -> FileSystemNode | None:
        """Recursively create tree nodes for a path and its children.

        Args:
            path: Path to the entry.
            relative_path: Path relative to the root directory. Empty for the root itself.
            visited_inodes: Identifiers of the directories above this entry.
            parent: Parent node.
            real_path: Where the entry really is, relative to the root directory. It differs from
                relative_path below a followed link, and is None outside the root directory.

        Returns:
            The new node, or None if the entry is excluded.
        """
        is_root = not relative_path
        try:
            # None if the entry disappeared after its directory was listed.
            entry_stat: os.stat_result | None = os.lstat(path)
        except PermissionError:
            if self._is_excluded(relative_path, is_dir=False, is_symlink=False):
                return None
            raise
        except OSError:
            entry_stat = None

        # The root is always scanned, even when it is given as a symbolic link.
        is_symlink = not is_root and entry_stat is not None and stat.S_ISLNK(entry_stat.st_mode)
        follow = is_symlink and self.follow_symlinks
        target_stat = entry_stat
        dangling = False
        if follow or is_root:
            try:
                target_stat = os.stat(path)
            except PermissionError:
                # Treated as a file, so the permission action applies when it is opened.
                target_stat = None
            except OSError:
                # The target does not exist, or the link leads back to itself.
                target_stat = None
                dangling = is_symlink

        is_dir = target_stat is not None and stat.S_ISDIR(target_stat.st_mode)

        if self._is_excluded(relative_path, is_dir=is_dir, is_symlink=is_symlink):
            return None
        if follow and not dangling:
            real_path = self._path_inside_root(path)
            if real_path and self._is_target_excluded(real_path, is_dir):
                return None
        elif (
            real_path
            and real_path != relative_path
            and self._is_excluded(real_path, is_dir=is_dir, is_symlink=is_symlink)
        ):
            return None

        name = path.name

        if is_symlink and (not follow or dangling):
            symlink_target = None
            with contextlib.suppress(OSError):
                symlink_target = os.readlink(path)
            return FileSystemNode(name, parent=parent, is_symlink=True, symlink_target=symlink_target)

        if not is_dir or target_stat is None:
            return FileSystemNode(name, parent=parent)

        # A directory that is already open further up is a loop.
        directory_id = FileIdentifier(target_stat.st_dev, target_stat.st_ino)
        if directory_id in visited_inodes:
            if is_symlink:
                return FileSystemNode(name, parent=parent, is_symlink=True, symlink_target=_LOOP_MARKER)
            return FileSystemNode(name, parent=parent, is_dir=True)

        node = FileSystemNode(name, parent=parent, is_dir=True)

        # The inode is tracked in visited_inodes for the duration of this directory's
        # subtree so we can detect loops. The finally clause guarantees the inode is
        # removed on every exit path (normal completion, early return on IGNORE'd
        # permission error, or propagating exception in RAISE mode). If the inode
        # were left behind, a later path reaching the same inode via a symlink or
        # hardlink would be falsely flagged as a loop.
        visited_inodes.add(directory_id)
        try:
            try:
                children = sorted(os.listdir(path))
            except PermissionError as e:
                if self.permission_action == PermissionAction.RAISE:
                    raise PermissionError(f"Access denied to {path}: {e}") from e
                if self.permission_action == PermissionAction.WARN:
                    logger.warning("Skipping directory %s: %s", relative_path or path, e)
                # For IGNORE and WARN, we keep the directory node but skip its contents
                return node

            for child in children:
                child_relative_path = f"{relative_path}/{child}" if relative_path else child
                child_real_path = f"{real_path}/{child}" if real_path else child if real_path == "" else None
                self._create_node(
                    path / child, child_relative_path, visited_inodes, parent=node, real_path=child_real_path
                )

        except OSError as e:
            if self.permission_action == PermissionAction.RAISE:
                raise PermissionError(f"Error accessing {path}: {e}") from e
            if self.permission_action == PermissionAction.WARN:
                logger.warning("Skipping contents of %s: %s", relative_path or path, e)
            # For IGNORE and WARN, we keep the node but skip its contents
        finally:
            visited_inodes.discard(directory_id)

        return node

    def _visible_children(self, node: FileSystemNode) -> list[FileSystemNode]:
        """Return a node's children without the links that loop back when following symlinks."""
        return [child for child in node.children if not self._is_loop(child)]

    def _is_loop(self, node: FileSystemNode) -> bool:
        """Return True for a followed link that leads back to a directory above it."""
        return self.follow_symlinks and node.is_symlink and node.symlink_target == _LOOP_MARKER

    def _count_files_and_directories(self) -> None:
        """Count the total number of files, directories, and symlinks in the tree.

        Updates _file_count, _directory_count, and _symlink_count based on the current tree.
        The root directory is not included in the directory count.
        """
        self._file_count = 0
        self._directory_count = 0
        self._symlink_count = 0

        # Track visited paths to avoid double-counting
        visited_paths: set[str] = set()

        def count(node: FileSystemNode, path: str) -> None:
            full_path = os.path.join(str(self.root_path), path) if path else str(self.root_path)

            if full_path in visited_paths:
                return

            visited_paths.add(full_path)

            if node.is_symlink:
                if not self._is_loop(node):
                    self._symlink_count += 1
            elif node.is_dir:
                self._directory_count += 1
                for child in node.children:
                    child_path = os.path.join(path, child.name) if path else child.name
                    count(child, child_path)
            else:
                self._file_count += 1

        if self._tree:
            count(self._tree, "")
            self._directory_count -= 1  # Subtract 1 to exclude the root directory from the count

    def get_file_count(self) -> int:
        """Get the total number of files in the tree.

        Returns:
            Number of files (excluding those filtered by exclusion rules).

        Example:
            >>> tree = FileSystemTree(".")  # doctest: +SKIP
            >>> tree.get_file_count()  # doctest: +SKIP
            42
        """
        if self._tree is None:
            self._build_tree()
        return self._file_count

    def get_directory_count(self) -> int:
        """Get the total number of directories in the tree (excluding root).

        Returns:
            Number of directories (excluding root and those filtered by exclusion rules).

        Example:
            >>> tree = FileSystemTree(".")  # doctest: +SKIP
            >>> tree.get_directory_count()  # doctest: +SKIP
            5
        """
        if self._tree is None:
            self._build_tree()
        return self._directory_count

    def get_symlink_count(self) -> int:
        """Get the total number of symlinks in the tree.

        Returns:
            Number of symlinks detected during tree traversal.
            When follow_symlinks is True, only links whose target does not exist are counted,
            because the others are shown as their targets.

        Example:
            >>> tree = FileSystemTree(".")  # doctest: +SKIP
            >>> tree.get_symlink_count()  # doctest: +SKIP
            1
        """
        if self._tree is None:
            self._build_tree()
        return self._symlink_count

    def iterate_files(self) -> Iterator[tuple[str, str]]:
        """Iterate over all files in the tree.

        Yields each file's absolute path and path relative to the root directory.
        Files are yielded in sorted order (by directory, then filename).

        If follow_symlinks is False (default), symlinks are not included in the iteration.
        If follow_symlinks is True, symlink targets are followed and included in the iteration.

        Yields:
            Pairs of (absolute_path, relative_path) for each file.

        Raises:
            PermissionError: If access is denied and permission_action is RAISE.

        Example:
            >>> tree = FileSystemTree("src")  # doctest: +SKIP
            >>> for abs_path, rel_path in tree.iterate_files():  # doctest: +SKIP
            ...     print(f"{rel_path}")
            main.py
            utils/helpers.py
        """
        if self._tree is None:
            self._build_tree()

        if self._tree is not None:
            yield from self._iterate(self._tree, "")

    def iterate_symlinks(self) -> Iterator[tuple[str, str, str]]:
        """Iterate over all symlinks in the tree.

        Yields each symlink's absolute path, path relative to the root directory,
        and the symlink target.

        When follow_symlinks is True, only links whose target does not exist are yielded,
        because the others are shown as their targets.

        Yields:
            Tuples of (absolute_path, relative_path, target) for each symlink.

        Raises:
            PermissionError: If access is denied and permission_action is RAISE.

        Example:
            >>> tree = FileSystemTree("src")  # doctest: +SKIP
            >>> for abs_path, rel_path, target in tree.iterate_symlinks():  # doctest: +SKIP
            ...     print(f"{rel_path} -> {target}")
            link -> ./actual_path
        """
        if self._tree is None:
            self._build_tree()

        if self._tree is not None:
            yield from self._iterate_symlinks(self._tree, "")

    def _iterate(
        self, node: FileSystemNode, current_path: str, visited_paths: set[str] | None = None
    ) -> Iterator[tuple[str, str]]:
        """Recursive helper for iterate_files.

        Args:
            node: Current node to process.
            current_path: Path to the current node relative to root.
            visited_paths: Set of paths that have already been visited (to prevent loops).

        Yields:
            Pairs of (absolute_path, relative_path) for each file.
        """
        # Initialize visited_paths if not provided (first call)
        if visited_paths is None:
            visited_paths = set()

        # When following symlinks, we need to track visited paths to avoid duplication
        full_path = os.path.join(str(self.root_path), current_path) if current_path else str(self.root_path)
        if full_path in visited_paths:
            # We've already visited this path, skip to avoid loops/duplicates
            return

        # Add to visited paths
        visited_paths.add(full_path)

        if node.is_symlink:
            # Followed links are not symlink nodes, except for broken ones and loops
            return
        elif not node.is_dir:
            abs_path = self.root_path / current_path
            yield (str(abs_path), current_path)
        else:
            for child in node.children:
                child_path = os.path.join(current_path, child.name) if current_path else child.name
                yield from self._iterate(child, child_path, visited_paths)

    def _iterate_symlinks(self, node: FileSystemNode, current_path: str) -> Iterator[tuple[str, str, str]]:
        """Recursive helper for iterate_symlinks.

        Args:
            node: Current node to process.
            current_path: Path to the current node relative to root.

        Yields:
            Tuples of (absolute_path, relative_path, target) for each symlink.
        """
        if node.is_symlink and not self._is_loop(node):
            abs_path = self.root_path / current_path
            target = node.symlink_target or ""
            yield (str(abs_path), current_path, target)

        if node.is_dir:
            for child in node.children:
                child_path = os.path.join(current_path, child.name) if current_path else child.name
                yield from self._iterate_symlinks(child, child_path)

    def stream_tree_representation(self) -> Iterator[str]:
        """Generate a tree representation of the filesystem one line at a time.

        Generates output similar to the Unix 'tree' command, with files and directories
        shown in a hierarchical structure using ASCII characters.

        Yields:
            Lines of the tree representation, including the connecting lines.

        Raises:
            PermissionError: If access is denied and permission_action is RAISE.

        Example:
            >>> tree = FileSystemTree("src")  # doctest: +SKIP
            >>> for line in tree.stream_tree_representation():  # doctest: +SKIP
            ...     print(line)
            src/
            ├── main.py
            └── utils/
                └── helpers.py
        """
        if self._tree is None:
            self._build_tree()
        if self._tree is None:
            return

        def write_node(
            node: FileSystemNode, prefix: str = "", is_last: bool = True, is_root: bool = False
        ) -> Iterator[str]:
            # Handle root node
            if is_root:
                # For the root node, use its name which should now include user specification if needed
                yield f"{node.name}/"
            else:
                # Handle child nodes
                connector = "└── " if is_last else "├── "

                # Add a special marker for symlinks
                suffix = ""
                if node.is_dir and not node.is_symlink:
                    suffix = "/"
                elif node.is_symlink:
                    suffix = f" → {node.symlink_target} [symlink]" if node.symlink_target else " [symlink]"

                yield f"{prefix}{connector}{node.name}{suffix}"

            if node.is_dir:
                # Sort children: directories first, then files, both alphabetically
                sorted_children = sorted(self._visible_children(node), key=lambda n: (not n.is_dir, n.name.lower()))

                # Process each child
                for i, child in enumerate(sorted_children):
                    is_last_child = i == len(sorted_children) - 1

                    # Calculate new prefix for child - for direct children of root, don't add initial spaces
                    new_prefix = "" if is_root else prefix + ("    " if is_last else "│   ")

                    yield from write_node(child, new_prefix, is_last_child, is_root=False)

        # Start with the root node, explicitly marking it as root
        for line in write_node(self._tree, is_root=True):
            # Names that are not valid UTF-8 could not be printed
            yield _SURROGATES.sub("\N{REPLACEMENT CHARACTER}", line)

    def get_tree_representation(self) -> str:
        """Get a complete string representation of the filesystem tree.

        Returns:
            The complete tree representation as a string.

        Raises:
            PermissionError: If access is denied and permission_action is RAISE.

        Example:
            >>> tree = FileSystemTree("src")  # doctest: +SKIP
            >>> print(tree.get_tree_representation())  # doctest: +SKIP
            src/
            ├── main.py
            └── utils/
                └── helpers.py
        """
        return "\n".join(self.stream_tree_representation())

    def refresh(self) -> None:
        """Refresh the tree to reflect current filesystem state.

        Clears the cached tree and counts, forcing a rebuild on next access.
        Use this method if the filesystem has changed and you need up-to-date
        information.

        Example:
            >>> tree = FileSystemTree("src")  # doctest: +SKIP
            >>> tree.get_file_count()  # doctest: +SKIP
            5
            >>> # ... files added to src/ ...
            >>> tree = FileSystemTree("src")  # doctest: +SKIP
            >>> tree.refresh()  # doctest: +SKIP
            >>> tree.get_file_count()  # doctest: +SKIP
            6
        """
        self._tree = None
        self._file_count = 0
        self._directory_count = 0
        self._symlink_count = 0
        self._build_tree()
