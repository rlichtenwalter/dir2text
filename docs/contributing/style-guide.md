# Style Guide

## Code Formatting

### Basic Rules

- Line length: 120 characters maximum
- Indentation: 4 spaces (no tabs)
- UTF-8 encoding for all Python files
- Two blank lines between top-level definitions
- One blank line between method definitions
- No trailing whitespace

### Tool Configuration

```toml
# pyproject.toml
[tool.ruff]
line-length = 120
target-version = "py311"

[tool.ruff.lint]
select = ["E", "W", "F", "I", "B", "UP", "S", "C4", "SIM", "RUF"]

[tool.ruff.lint.isort]
known-first-party = ["dir2text"]

[tool.pyright]
typeCheckingMode = "strict"
pythonVersion = "3.11"
```

### Import Organization

```python
# Standard library imports
import os
from collections.abc import Sequence
from pathlib import Path

# Third-party imports
import pytest
from pathspec import PathSpec
from pathspec.patterns.gitignore.spec import GitIgnoreSpecPattern

# Local imports
from dir2text.exceptions import TokenizationError
from dir2text.file_system_tree import FileSystemTree, PermissionAction
```

### Alignment and Wrapping

```python
# Function arguments
def long_function_name(
    arg1: str,
    arg2: str | None,
    *args: str,
    kwarg1: int = 0,
    kwarg2: str = "default",
) -> None:
    pass

# Lists, tuples, and sets
long_list = [
    item1,
    item2,
    item3,
]

# Dictionaries
config = {
    "key1": "value1",
    "key2": "value2",
    "key3": "value3",
}

# Multiple context managers
with (
    open("file1.txt") as f1,
    open("file2.txt") as f2
):
    pass
```

## Naming Conventions

### General Rules

- Package names: `lowercase`
- Module names: `lowercase_with_underscores`
- Class names: `PascalCase`
- Function/method names: `snake_case`
- Constants: `UPPER_CASE_WITH_UNDERSCORES`
- Variables: `snake_case`
- Type variables: `PascalCase` (prefer single letters like `T`, `U`)

### Examples

```python
# Module name: file_system_tree.py
from os import PathLike
from typing import TypeVar

# Constants
DEFAULT_CHUNK_SIZE = 8192
MAX_TOKEN_LIMIT = 150000

# Type variables
T = TypeVar('T')
PathType = str | PathLike[str]

# Classes
class FileSystemTree:
    """Tree representation of filesystem."""

    def __init__(self, root_path: PathType) -> None:
        # Instance variables
        self.root_path = root_path
        self._cached_data: dict[str, int] | None = None

# Functions
def process_directory(path: PathType) -> None:
    """Process a directory."""
    pass
```

## Type Hints

### Basic Usage

```python
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar

# Function arguments and return types
def process_items(
    items: Sequence[str],
    separator: str | None = None,
) -> str:
    """Process items with separator."""
    return (separator or ',').join(items)

# Variable annotations
names: list[str] = []
config: dict[str, str | int] = {}

# Class attributes
class Configuration:
    debug: bool = False
    retry_count: int = 3
    paths: ClassVar[list[Path]] = []
```

### Advanced Types

```python
from collections.abc import Callable, Iterator, Sequence
from typing import Protocol, TypeVar

T = TypeVar('T')

class Processor(Protocol):
    """Protocol for content processors."""

    def process(self, content: str) -> str:
        """Process content."""
        ...

def process_with_callback(
    items: Sequence[T],
    callback: Callable[[T], None],
) -> None:
    """Process items with callback."""
    for item in items:
        callback(item)

def generate_items() -> Iterator[str]:
    """Generate items."""
    yield from []
```

## Documentation

### Module Documentation

```python
"""File system tree representation with exclusion support.

This module provides classes and utilities for building and manipulating
tree representations of directory structures. The tree is built when it is
first needed.

Example:
    Basic usage:
    >>> from dir2text import FileSystemTree
    >>> tree = FileSystemTree("/path/to/directory")  # doctest: +SKIP
    >>> print(tree.get_tree_representation())  # doctest: +SKIP
"""

# Rest of module...
```

### Class Documentation

```python
class StreamingDir2Text:
    """Streaming directory analyzer.

    File contents are read and yielded in chunks, so memory use does not
    depend on file size.

    Attributes:
        directory: Path to the root directory
        streaming_complete: Whether all streaming is finished

    Example:
        >>> analyzer = StreamingDir2Text("src")  # doctest: +SKIP
        >>> for line in analyzer.stream_tree():  # doctest: +SKIP
        ...     print(line, end='')
    """
```

### Method Documentation

```python
def process_content(
    self,
    content: str,
    *,
    normalize: bool = False,
) -> str:
    """Process content with optional normalization.

    This method handles content processing while ensuring proper
    character encoding and normalization.

    Args:
        content: The content to process
        normalize: Whether to normalize whitespace (default: False)

    Returns:
        The processed content string

    Raises:
        ValueError: If content contains invalid characters
        UnicodeError: If content cannot be encoded

    Example:
        >>> processor.process_content("  text  ", normalize=True)
        'text'
    """
```

### Property Documentation

```python
@property
def token_count(self) -> int | None:
    """Total number of tokens processed.

    This count accumulates during streaming operations and represents
    the total number of tokens processed so far.

    Returns:
        Current token count, or None if token counting is disabled

    Example:
        >>> analyzer.token_count  # doctest: +SKIP
        150
    """
    return self._counter.get_total_tokens()
```

## Error Handling

### Exception Definition

```python
class TokenizationError(Exception):
    """Exception raised when token counting fails during execution."""


class BinaryFileError(Exception):
    """Exception raised when a binary file is encountered and binary_action is RAISE."""

    def __init__(self, file_path: str) -> None:
        """Initialize the exception with the path to the binary file."""
        self.file_path = file_path
        super().__init__(f"Binary file detected: {file_path}")
```

### Error Handling Patterns

```python
def process_safely(self, path: str) -> None:
    """Process a path, applying the permission action."""
    try:
        self._process(path)
    except FileNotFoundError as e:
        # Add context to filesystem errors
        raise FileNotFoundError(
            f"Failed to process {path}: {e}"
        ) from e
    except PermissionError as e:
        if self.permission_action == PermissionAction.RAISE:
            raise
        # Log and continue
        logging.warning("Skipping %s: %s", path, e)
    except UnicodeError as e:
        # Handle encoding issues
        logging.error(
            "Failed to decode %s: %s",
            path,
            e,
            exc_info=True
        )
```

## Testing

### Test Documentation

```python
def test_file_system_tree_initialization(temp_directory):
    """Test basic initialization of FileSystemTree.

    This test verifies that:
    1. The tree is initialized with correct path
    2. The tree is not built until accessed
    3. Attributes are properly set
    """
    fs_tree = FileSystemTree(str(temp_directory))
    assert fs_tree.root_path == Path(temp_directory)
    assert fs_tree._tree is None
```

### Test Organization

```python
class TestFileSystemTree:
    """Tests for FileSystemTree class."""

    class TestInitialization:
        """Initialization tests."""

        def test_basic_init(self):
            """Test basic initialization."""

    class TestTreeBuilding:
        """Tree building tests."""

        def test_lazy_building(self):
            """Test lazy tree building."""
```

## Next Steps

- Read the [Development Guide](development.md) for setup information
