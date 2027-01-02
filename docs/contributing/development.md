# Development Guide

## Setting Up Development Environment

### Prerequisites

- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/getting-started/installation/) for dependency
  management
- Git for version control
- Optional: Rust compiler and Cargo (only if `tiktoken` has no prebuilt wheel
  for your platform)

### Initial Setup

1. Clone the repository:

```bash
git clone https://github.com/rlichtenwalter/dir2text.git
cd dir2text
```

2. Install dependencies (creates virtual environment automatically):

```bash
uv sync --group dev --extra all
```

3. Install pre-commit hooks:

```bash
make hooks-install
```

## Development Workflow

### Branch Management

1. Create a feature branch:

```bash
# For new features
git checkout -b feature/your-feature-name

# For bug fixes
git checkout -b fix/bug-description

# For documentation
git checkout -b docs/topic-name
```

2. Keep your branch up to date:

```bash
git fetch origin
git rebase origin/main
```

### Changelog Fragments

Add a file `changelog.d/+<slug>.<type>.md` to each branch, where `<type>` is
`added`, `changed`, `deprecated`, `removed`, `fixed` or `security`. It holds one
line that describes the change for users, with no leading dash. Do not edit
`CHANGELOG.md`: it is built from the fragments at release time.

### Code Quality

`make check` runs the format check, linter, type checker, security and
dependency checks, and tests. To run the steps one at a time:

```bash
# Format code (auto-fix lint issues + reformat)
uv run ruff check --fix src tests
uv run ruff format src tests

# Lint (check only)
uv run ruff check src tests
uv run ruff format --check src tests

# Type checking (pyright)
uv run pyright src

# Run tests
uv run pytest
```

### Running Tests

```bash
# Run all tests except the CLI integration tests
uv run pytest

# Run specific test file
uv run pytest tests/file_system_tree/test_file_system_tree.py

# Run specific test
uv run pytest tests/file_system_tree/test_file_system_tree.py::test_file_system_tree_refresh

# Run with coverage
uv run pytest --cov=dir2text --cov-report=xml

# Run CLI integration tests
uv run pytest tests/integration/test_cli.py --run-cli-tests
```

## Project Structure

```text
dir2text/
├── src/
│   └── dir2text/
│       ├── cli/                # Command-line interface
│       ├── exclusion_rules/    # Exclusion rule implementations
│       ├── file_system_tree/   # Directory tree and binary detection
│       ├── io/                 # I/O utilities
│       ├── output_strategies/  # Output formatting
│       └── *.py               # Core modules
├── tests/                     # Test directory (mirrors src/dir2text/)
├── docs/                      # Documentation
└── pyproject.toml            # Project configuration
```

## Development Standards

### Code Style

1. Follow PEP 8 with these adjustments:

```python
# Maximum line length is 120 characters
from dir2text.exclusion_rules import (
    CompositeExclusionRules,
    GitIgnoreExclusionRules,
    SizeExclusionRules,
)

# Use trailing commas in multiline collections
my_list = [
    1,
    2,
    3,  # Note trailing comma
]
```

2. Use type hints:

```python
from collections.abc import Sequence

def process_items(
    items: Sequence[str],
    separator: str | None = None
) -> str:
    """Process items with an optional separator."""
    sep = separator or ','
    return sep.join(items)
```

### Documentation

1. Module Documentation:

```python
"""Module description.

This module provides functionality for... It includes classes for...
and utilities that help with...

Example:
    Basic usage example:
    >>> from dir2text import FileSystemTree
    >>> tree = FileSystemTree("path")  # doctest: +SKIP
    >>> print(tree.get_tree_representation())  # doctest: +SKIP
"""
```

2. Class Documentation:

```python
class ExampleClass:
    """Class purpose and behavior.

    Detailed description of the class, its behavior, and important
    notes about usage.

    Attributes:
        attr_name: Description of attribute

    Example:
        >>> obj = ExampleClass()
        >>> obj.method()
    """
```

3. Method Documentation:

```python
def example_method(self, param: str) -> bool:
    """Short description.

    Detailed description of what the method does, important
    notes about usage, and any special behaviors.

    Args:
        param: Description of parameter

    Returns:
        Description of return value

    Raises:
        ValueError: Description of when this is raised

    Example:
        >>> obj.example_method("test")
        True
    """
```

### Error Handling

Exceptions are defined in `exceptions.py` and derive directly from `Exception`:

- `TokenizerNotAvailableError`: tokens were requested but tiktoken is not
  installed
- `TokenizationError`: the tokenizer failed on a text
- `BinaryFileError`: a binary file was found and the binary action is `RAISE`

## Testing Guidelines

### Test Organization

1. Test File Structure:

```python
"""Tests for module_name."""

import pytest
from dir2text import TestedClass

@pytest.fixture
def test_instance():
    """Provide a test instance."""
    return TestedClass()

class TestTestedClass:
    """Tests for TestedClass."""

    def test_basic_operation(self, test_instance):
        """Test basic operations."""
        result = test_instance.operation()
        assert result == expected

    def test_error_conditions(self, test_instance):
        """Test error handling."""
        with pytest.raises(ValueError):
            test_instance.invalid_operation()
```

2. Test Categories:

```python
# Unit tests (test_*.py)
def test_individual_function():
    assert function(input) == expected
```

### Writing Tests

1. Arrange-Act-Assert Pattern:

```python
def test_file_processing(tmp_path):
    # Arrange
    content = "test content"
    test_file = tmp_path / "test.txt"
    test_file.write_text(content)

    # Act
    processor = FileProcessor(test_file)
    result = processor.process()

    # Assert
    assert result.content == content
    assert result.lines == 1
```

2. Using Fixtures:

```python
@pytest.fixture
def test_directory(tmp_path):
    """Create a test directory structure."""
    # Create files and directories
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.py").write_text("print('test')")
    return tmp_path

def test_tree_building(test_directory):
    tree = FileSystemTree(test_directory)
    assert tree.get_file_count() == 1
```

## Release Process

1. On a branch, update the version in `pyproject.toml` and build `CHANGELOG.md`
   from the fragments in `changelog.d/` with towncrier (see `towncrier.toml`).

2. Commit, and merge through a pull request:

   ```bash
   git commit -m "chore: release version X.Y.Z"
   ```

3. Tag the merge commit on `main`:

   ```bash
   git tag -a vX.Y.Z -m "Version X.Y.Z"
   git push origin vX.Y.Z
   ```

4. Build and publish to PyPI (reads the token from `~/.pypirc`):

   ```bash
   make publish TAG=X.Y.Z CONFIRM=yes
   ```
