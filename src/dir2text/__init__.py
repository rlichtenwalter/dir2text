"""Directory to text conversion utilities.

This package provides tools for converting directory structures into
text formats suitable for use with Large Language Models (LLMs).
"""

from importlib.metadata import PackageNotFoundError, version

from dir2text.dir2text import Dir2Text, StreamingDir2Text
from dir2text.file_system_tree.file_system_tree import FileSystemTree

# Expose the version for both programmatic use and CLI
try:
    __version__ = version("dir2text")
except PackageNotFoundError:
    __version__ = "unknown"

__all__ = ["Dir2Text", "FileSystemTree", "StreamingDir2Text", "__version__"]
