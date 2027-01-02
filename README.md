# dir2text

A Python library and command-line tool that prints a directory tree and the
contents of its files as XML or JSON, for use as input to Large Language Models
(LLMs). File contents are streamed rather than loaded into memory.

## Features

- Tree-style directory structure visualization
- Complete file contents with proper escaping
- File contents streamed in chunks
- Multiple output formats (XML, JSON)
- Support for exclusion patterns (e.g., .gitignore rules)
- Symbolic links shown as links, or followed with loop detection
- Optional token counting for LLM context management
- Summary reporting with configurable output destination

## Installation

```bash
pip install dir2text
```

### Optional Features

Install with token counting support (for LLM context management):

```bash
pip install "dir2text[token_counting]"
```

**Note:** The `token_counting` extra installs `tiktoken`, which has prebuilt
wheels for common platforms. A Rust compiler is needed only where no wheel
exists. `tiktoken` downloads each encoding the first time it is used, so the
first run needs network access.

## Usage

### Command Line Interface

Basic usage:

```bash
dir2text /path/to/project

# Show version information
dir2text --version

# Exclude files matching patterns from one or more exclusion files
dir2text -e .gitignore -i ".git/" /path/to/project
dir2text -e .gitignore -e .npmignore -e custom-ignore /path/to/project

# Exclude files with direct patterns
dir2text -i "*.pyc" -i "node_modules/" /path/to/project

# Enable token counting for LLM context management
dir2text -t gpt-4 /path/to/project

# Write one JSON object per line (-T leaves out the plain-text tree)
dir2text -T -f json -o output.jsonl /path/to/project

# Follow symbolic links
dir2text -L /path/to/project

# Skip tree or content sections
dir2text -T /path/to/project     # Skip tree visualization
dir2text -C /path/to/project     # Skip file contents

# Handle binary files
dir2text -B ignore /path/to/project   # Leave out binary contents silently (default)
dir2text -B warn /path/to/project     # Leave out binary contents, with warnings
dir2text -B encode /path/to/project   # Include binary files as base64
dir2text -B fail /path/to/project     # Stop on binary files

# Leave out files larger than a given size
dir2text -M 500KB /path/to/project

# Handle files and directories that cannot be read
dir2text -P ignore /path/to/project   # Leave out their contents silently (default)
dir2text -P warn /path/to/project     # Leave out their contents, with warnings
dir2text -P fail /path/to/project     # Stop with exit status 126
```

The path given to `-e` is relative to the current directory, not to the scanned
directory. Its patterns are matched against paths relative to the scanned
directory. Only the files you name are read, so nested `.gitignore` files have
no effect. dir2text excludes nothing by default: to leave out the Git data of a
repository, add `-i ".git/"`.

### Symbolic Link Handling

By default, symbolic links are represented as symlinks without following them:

```bash
dir2text /path/to/project
```

This shows symlinks with their targets in the tree output, and as separate
elements in content output.

To follow symbolic links during traversal (similar to Unix `find -L`):

```bash
dir2text -L /path/to/project
```

This includes the content that symlinks point to. Links that would loop are left
out.

### Summary Reporting

Dir2text can generate a summary describing the processed directory including
file counts, line counts, and optionally token counts. You can control where
this information is displayed:

```bash
# Print summary to stderr
dir2text -s stderr /path/to/project

# Print summary to stdout
dir2text -s stdout /path/to/project

# Append summary to the output file
dir2text -s file -o output.txt /path/to/project

# Include token counts in summary by specifying a tokenizer model
dir2text -s stderr -t gpt-4 /path/to/project
```

Summary includes counts of directories, files, symlinks, lines, and characters.
Token counts are only included when a tokenizer model is specified with the `-t`
option.

Line, token and character counts cover the tree and the file contents as
printed, but not the XML tags or JSON wrappers, so the full output is somewhat
larger than the counts.

### Python API

Basic usage:

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules (optional)
rules = GitIgnoreExclusionRules()
rules.add_rule("*.pyc")  # Add rules directly
# And/or load them from a file (path relative to the current directory)
rules.load_rules(".gitignore")

# Initialize the analyzer
analyzer = StreamingDir2Text("path/to/project", exclusion_rules=rules)

# Stream the directory tree
for line in analyzer.stream_tree():
    print(line, end='')

# Stream file contents
for chunk in analyzer.stream_contents():
    print(chunk, end='')

# Get metrics
print(f"Processed {analyzer.file_count} files in {analyzer.directory_count} directories")
print(f"Found {analyzer.symlink_count} symbolic links")
```

Streaming to a file with token counting:

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules from multiple files
rules = GitIgnoreExclusionRules()
rules.load_rules(".gitignore")
rules.load_rules(".npmignore")
rules.load_rules("custom.ignore")

# Initialize with options
analyzer = StreamingDir2Text(
    directory="path/to/project",
    exclusion_rules=rules,
    output_format="json",
    tokenizer_model="gpt-4",
    follow_symlinks=False,  # Default behavior, don't follow symlinks
    binary_action="ignore"  # How to handle binary files: "ignore", "raise", or "encode"
)

# Write one JSON object per line
with open("output.jsonl", "w", encoding="utf-8") as f:
    for chunk in analyzer.stream_contents():
        f.write(chunk)

# Print statistics
print(f"Files: {analyzer.file_count}")
print(f"Directories: {analyzer.directory_count}")
print(f"Symlinks: {analyzer.symlink_count}")
print(f"Lines: {analyzer.line_count}")
print(f"Tokens: {analyzer.token_count}")
print(f"Characters: {analyzer.character_count}")
```

Immediate processing (for smaller directories):

```python
from dir2text import Dir2Text
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules
rules = GitIgnoreExclusionRules()
rules.load_rules(".gitignore")

# Process everything immediately
analyzer = Dir2Text(
    "path/to/project",
    exclusion_rules=rules,
    follow_symlinks=True,  # Optionally follow symlinks
    binary_action="encode"  # Include binary files as base64
)

# Access complete content
print(analyzer.tree_string)
print(analyzer.content_string)
```

## Output Formats

### XML Format

```xml
<file path="relative/path/to/file.py" content_type="text" tokens="150">
def example():
    print("Hello, world!")
</file>
<symlink path="docs/api.md" target="../README.md" />
```

The output has no root element. To parse it as XML, leave out the tree with `-T`
and wrap the output in an element of your own.

### JSON Format

```json
{"type": "file", "path": "relative/path/to/file.py", "content_type": "text", "content": "def example():\n    print(\"Hello, world!\")\n", "tokens": 150}
{"type": "symlink", "path": "docs/api.md", "target": "../README.md"}
```

Each file or symlink is one JSON object on its own line (JSON Lines). Unless it
is turned off with `-T`, the directory tree comes first as plain text.

## Signal Handling

The command-line tool handles two signals:

- **SIGPIPE**: When a program such as `head` or `less` closes the pipe before
  reading all the output, dir2text stops with exit status 141 and prints no
  error.
- **SIGINT** (Ctrl+C): dir2text stops with exit status 130.

For example:

```bash
# The first 10 lines of output
dir2text /path/to/project | head -n 10

# Only output lines containing "function"
dir2text /path/to/project | grep "function"
```

## Development

### Prerequisites

- Python 3.11 or later
- [uv](https://docs.astral.sh/uv/getting-started/installation/) for dependency
  management
- Git for version control
- Optional: Rust compiler and Cargo (only if `tiktoken` has no prebuilt wheel
  for your platform)

### Setup

```bash
git clone https://github.com/rlichtenwalter/dir2text.git
cd dir2text

# Install all dependencies (creates virtual environment automatically)
uv sync --group dev --extra all

# Install pre-commit hooks (pre-commit is a pinned uv tool, not a project dependency)
make hooks-install
```

### Quality Checks

```bash
# Format code (auto-fix lint issues + reformat)
uv run ruff check --fix src tests
uv run ruff format src tests

# Lint (check only, no modifications)
uv run ruff check src tests
uv run ruff format --check src tests

# Type check
uv run pyright src

# Run unit tests
uv run pytest

# Run tests with coverage
uv run pytest --cov=dir2text --cov-report=xml

# Run CLI integration tests
uv run pytest tests/integration/test_cli.py --run-cli-tests
```

### Pre-commit Hooks

The project uses a two-tier hook strategy:

- **On commit**: ruff (fix and format), prettier for Markdown, gitleaks and file
  checks
- **On push**: markdownlint, linting, format check, type check, dependency and
  security checks, unit tests and integration tests

Hooks run automatically after setup. To run all hooks manually:

```bash
make check-commit   # Commit-stage hooks
make check-push     # Push-stage hooks
```

### CI Pipeline

CI runs automatically on pushes and pull requests to `main`:

1. **Quality**: all pre-commit hooks, both stages
2. **Lint & Format**: ruff check and format check
3. **Type Check**: pyright in strict mode
4. **Test**: pytest on Python 3.11, 3.12, 3.13 and 3.14
5. **Build**: package build and wheel check
6. **Secret Scan**: gitleaks over the tree

## Contributing

Contributions are welcome.

1. Fork the repository
2. Create a new branch (`git checkout -b feature/short-description`)
3. Make your changes
4. Add a changelog fragment (see the
   [Development Guide](docs/contributing/development.md#changelog-fragments))
5. Run the quality checks (see above)
6. Commit your changes with a conventional message
   (`git commit -m "feat: add short description"`)
7. Push to the branch (`git push origin feature/short-description`)
8. Open a Pull Request

## Requirements

- Python 3.11+
- Optional: Rust compiler and Cargo (only if `tiktoken` has no prebuilt wheel
  for your platform)

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file
for details.

## Acknowledgments

- This project uses [anytree](https://github.com/c0fec0de/anytree) for tree data
  structures
- .gitignore pattern matching uses
  [pathspec](https://github.com/cpburnz/python-pathspec)
- Token counting functionality is provided by OpenAI's
  [tiktoken](https://github.com/openai/tiktoken)

## FAQ

**Q: Why use streaming processing?** A: File contents are read in chunks, so
memory use does not depend on file size. The directory tree is held in memory
and grows with the number of files.

**Q: How does dir2text handle symbolic links?** A: By default, dir2text
represents symlinks as symbolic links in both tree and content output without
following them. With the `-L` option, it follows symlinks similar to Unix tools
like `find -L`. With `-L`, links that would loop are left out.

**Q: Can I use this with binary files?** A: Yes, with the `-B/--binary-action`
option:

- `ignore` (default): Leave out binary contents silently
- `warn`: Leave out binary contents, with a warning on stderr for each file
- `encode`: Include binary files as base64-encoded content
- `fail`: Stop processing when a binary file is encountered

With `ignore` and `warn`, binary files still appear in the tree and the file
count. To leave them out entirely, exclude them with `-i` or `-e`.

**Q: What models are supported for token counting?** A: Any model name that
OpenAI's tiktoken library knows, for example:

- `gpt-4o` (o200k_base encoding)
- `gpt-4` and `gpt-3.5-turbo` (cl100k_base encoding)
- `text-davinci-003` (p50k_base encoding)

There is no default model: tokens are counted only when you name one. For other
language models, a similar model's tokenizer gives an estimate.

**Q: What happens if I specify a model that doesn't have a dedicated
tokenizer?** A: The run stops with an error that names models you can use
instead. The command-line tool exits with status 1, and the library raises
`ValueError`.

**Q: How can I control where summary information is displayed?** A: Use the
`-s/--summary` option to control where summary information is displayed:

- `-s stderr`: Print summary to stderr
- `-s stdout`: Print summary to stdout
- `-s file`: Include summary in the output file (requires `-o`)

**Q: Is token counting required for summary reporting?** A: No. Basic statistics
(directories, files, symlinks, lines and characters) are available without token
counting. Including token counts in summary requires the `-t/--tokenizer` option
to be specified along with `-s/--summary`.

## Contact

Ryan N. Lichtenwalter - <rlichtenwalter@gmail.com>

Project Link:
[https://github.com/rlichtenwalter/dir2text](https://github.com/rlichtenwalter/dir2text)
