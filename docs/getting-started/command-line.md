# Command Line Interface

## Overview

The `dir2text` command-line interface converts directory structures into text
representations suitable for analysis or LLM processing.

## Basic Usage

```bash
dir2text [OPTIONS] DIRECTORY
```

## Options

| Option                           | Description                                                     | Example                                      |
| -------------------------------- | --------------------------------------------------------------- | -------------------------------------------- |
| `-h, --help`                     | Show help and exit                                              | `dir2text --help`                            |
| `-V, --version`                  | Show version information and exit                               | `dir2text --version`                         |
| `-o, --output FILE`              | Output file path                                                | `dir2text dir -o output.txt`                 |
| `-e, --exclude FILE`             | Path to exclusion file (can be specified multiple times)        | `dir2text dir -e .gitignore -e .npmignore`   |
| `-i, --ignore PATTERN`           | Individual pattern to exclude (can be specified multiple times) | `dir2text dir -i "*.pyc" -i "node_modules/"` |
| `-L, --follow-symlinks`          | Follow symbolic links during traversal                          | `dir2text dir -L`                            |
| `-f, --format FORMAT`            | Output format (xml/json)                                        | `dir2text dir -f json`                       |
| `-T, --no-tree`                  | Skip directory tree                                             | `dir2text dir -T`                            |
| `-C, --no-contents`              | Skip file contents                                              | `dir2text dir -C`                            |
| `-s, --summary DEST`             | Print summary report (stderr, stdout, or file)                  | `dir2text dir -s stderr`                     |
| `-t, --tokenizer MODEL`          | Model for token counting                                        | `dir2text dir -t gpt-4`                      |
| `-P, --permission-action ACTION` | Permission error handling                                       | `dir2text dir -P warn`                       |
| `-B, --binary-action ACTION`     | Binary file handling                                            | `dir2text dir -B encode`                     |
| `-M, --max-file-size SIZE`       | Maximum file size to include                                    | `dir2text dir -M 50MB`                       |

## Version Information

```bash
dir2text --version

# Example output:
dir2text X.X.X
```

The program prints the version and exits. Options before `--version` are still
checked.

## Output Formats

### XML Format (Default)

```bash
dir2text -T /path/to/project

# Example output:
<file path="src/main.py" content_type="text">
def main():
    print("Hello, World!")
</file>
<symlink path="link/to/readme.md" target="../README.md" />
```

### JSON Format

```bash
dir2text -T /path/to/project -f json

# Example output:
{"type": "file", "path": "src/main.py", "content_type": "text", "content": "def main():\n    print(\"Hello, World!\")\n"}
{"type": "symlink", "path": "link/to/readme.md", "target": "../README.md"}
```

Each file or symlink is one JSON object on its own line (JSON Lines). Without
`-T`, both formats print the directory tree first as plain text.

## Directory Structure

```bash
# Show only directory structure
dir2text /path/to/project --no-contents

# Example output:
project/
├── src/
│   ├── main.py
│   └── utils/
│       └── helpers.py
├── link_to_src → ./src/ [symlink]
└── README.md
```

## Symbolic Link Handling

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

## File Selection

### Using Exclusion Files

```bash
# Use single exclusion file
dir2text /path/to/project -e .gitignore

# Combine multiple exclusion files
dir2text /path/to/project -e .gitignore -e .npmignore -e custom.ignore
```

When using multiple exclusion files, they are processed in the order specified
on the command line. This is important when using negation patterns (starting
with `!`), because later rules can override earlier ones. A file inside an
excluded directory cannot be re-included.

The path given to `-e` is relative to the current directory, not to the scanned
directory. Its patterns are matched against paths relative to the scanned
directory. Only the files you name are read, so nested `.gitignore` files have
no effect.

dir2text excludes nothing by default. To leave out the Git data of a repository,
add `-i ".git/"`.

Common exclusion patterns:

```gitignore
# Python artifacts
__pycache__/
*.pyc

# Build directories
build/
dist/
```

### Using Direct Patterns

```bash
# Exclude patterns directly
dir2text /path/to/project -i "*.pyc" -i "node_modules/"

# Mix file-based and direct pattern exclusions
dir2text /path/to/project -e .gitignore -i "*.log" -i "!important.log"
```

### Limiting File Sizes

Control which files are included based on their size:

```bash
# Exclude files larger than 50MB
dir2text /path/to/project -M 50MB

# Use different units
dir2text /path/to/project -M 1GB        # 1 gigabyte
dir2text /path/to/project -M 1GiB       # 1 gibibyte (binary)
dir2text /path/to/project -M 2048       # 2048 bytes
dir2text /path/to/project -M "2.5 MB"   # 2.5 megabytes (with spaces)

# Combine size limits with other exclusions
dir2text /path/to/project -e .gitignore -M 100MB
```

Supported size formats:

- **Decimal units**: KB, MB, GB, TB, PB (powers of 1000)
- **Binary units**: KiB, MiB, GiB, TiB, PiB (powers of 1024)
- **Raw bytes**: Any integer number
- **Decimal values**: 1.5MB, 2.75GB, etc.
- **With spaces**: "1 GB", "500 MB"

Files exceeding the size limit are completely excluded from both the directory
tree and file contents output. Directories are never excluded based on size
limits.

For symbolic links, the size of the target file is checked (not the symlink
itself), so large files remain excluded even when accessed through symlinks.

## Permission Handling

Control how permission errors are handled:

```bash
# Ignore permission errors (default)
dir2text /path/to/project -P ignore

# Skip unreadable files and directories, with a warning on stderr for each
dir2text /path/to/project -P warn

# Stop on permission errors (exit status 126)
dir2text /path/to/project -P fail
```

An unreadable file is checked before any of its output is written, so the output
never ends inside a partial file entry.

When the output file lies inside the scanned directory, whether named with `-o`
or reached by redirecting stdout (`dir2text proj > proj/out.xml`), dir2text
leaves it out of the tree and contents, so it never reads its own output back.

## Binary File Handling

Control how binary files are processed:

```bash
# Leave out binary contents silently (default); files stay in the tree
dir2text /path/to/project -B ignore

# Leave out binary contents, with a warning for each file
dir2text /path/to/project -B warn

# Include binary files as base64-encoded content
dir2text /path/to/project -B encode

# Stop processing when binary files are encountered
dir2text /path/to/project -B fail
```

### Binary File Detection

A file with a known extension (such as `.jpg`, `.exe`, `.py` or `.txt`) is
classed by that extension without being read. For any other file, dir2text reads
the first 8192 bytes. The file is binary if they contain a NUL byte, or if more
than 1% of them are control characters other than tab, newline and carriage
return. UTF-16 text is therefore treated as binary, unless the file has a known
text extension.

### Binary File Actions

#### ignore (default)

```bash
dir2text /path/to/project -B ignore

# A binary file appears in the tree but has no entry in the contents
```

#### warn

```bash
dir2text /path/to/project -B warn

# The contents are left out as with "ignore", and stderr shows:
Warning: Binary file detected: /path/to/project/images/photo.jpg
```

#### encode

```bash
dir2text /path/to/project -B encode

# Output: Binary content included as base64
<file path="images/logo.png [binary]" content_type="binary">
iVBORw0KGgoAAAANSUhEUg...</file>
```

#### fail

```bash
dir2text /path/to/project -B fail

# Processing stops at the first binary file with exit status 1.
# Output written before that file remains.
Error: Binary file detected: /path/to/project/images/photo.jpg
```

## Token Counting

Token counting requires the token_counting extra:

```bash
# Install with token counting
pip install "dir2text[token_counting]"

# Enable token counting by specifying tokenizer model
dir2text -t gpt-4 /path/to/project

# Example output with token counts:
<file path="src/main.py" content_type="text" tokens="42">
def main():
    print("Hello, World!")
</file>
```

Any model name that tiktoken knows is accepted, for example `gpt-4o`, `gpt-4` or
`gpt-3.5-turbo`. There is no default model. tiktoken downloads each encoding the
first time it is used, so the first run needs network access.

## Summary Reporting

The summary always includes directory, file, symlink, line, and character
counts. Token counts are only included when a tokenizer model is specified with
`-t`.

Line, token and character counts cover the tree and the file contents as
printed, but not the XML tags or JSON wrappers, so the full output is somewhat
larger than the counts.

Control where summary information is displayed:

```bash
# Print summary to stderr
dir2text -s stderr /path/to/project

# Print summary to stdout
dir2text -s stdout /path/to/project

# Append summary to the output file
dir2text -s file -o output.txt /path/to/project

# Include token counts in summary by specifying tokenizer
dir2text -s stderr -t gpt-4 /path/to/project
```

Example summary output (the `Tokens` line appears only with `-t`):

```text
Directories: 5
Files: 12
Symlinks: 2
Lines: 245
Tokens: 1503
Characters: 12450
```

## Common Use Cases

### Project Documentation

```bash
# Generate directory structure only
dir2text /path/to/project --no-contents > structure.txt

# File contents as JSON Lines
dir2text /path/to/project \
    -T \
    -f json \
    -o contents.jsonl
```

### LLM Analysis

```bash
# Prepare for LLM with token counting and size limits (skip binary files)
dir2text \
    -e .gitignore \
    -i ".git/" \
    -M 1MB \
    -B ignore \
    -t gpt-4 \
    -o project_for_llm.txt \
    /path/to/project

# Include binary files as base64 text (this can use many tokens)
dir2text \
    -e .gitignore \
    -i ".git/" \
    -M 1MB \
    -B encode \
    -t gpt-4 \
    -o project_with_media.txt \
    /path/to/project

# Show binary file warnings to track what's being skipped
dir2text \
    -e .gitignore \
    -i ".git/" \
    -M 500KB \
    -B warn \
    -t gpt-4 \
    -s stderr \
    /path/to/project \
    > project_for_llm.txt 2> stats_and_warnings.txt

# Leave out Markdown, text and JSON files, and files over 100 KB
dir2text \
    -e .gitignore \
    -i ".git/" \
    -i "*.md" -i "*.txt" -i "*.json" \
    -M 100KB \
    -B ignore \
    -t gpt-4 \
    /path/to/project
```

### Binary File Processing

```bash
# Leave out binary contents silently
dir2text /path/to/project -B ignore

# List binary files without including their content
dir2text /path/to/project -B warn 2> binary_files_found.log

# Include images and other binary files as base64 text
dir2text /path/to/project -B encode -o project_with_assets.txt

# Stop with an error if there is any binary file
dir2text /path/to/project -B fail
```

### Including External Content via Symlinks

```bash
# Follow symbolic links to include external content
dir2text -L /path/to/project -o project_with_linked_content.txt
```

## Exit Codes

| Code | Meaning                                                                    |
| ---- | -------------------------------------------------------------------------- |
| 0    | Success                                                                    |
| 1    | Runtime error, such as a missing directory or exclusion file, or `-B fail` |
| 2    | Command-line syntax error, including an invalid `-M` size                  |
| 126  | Permission denied                                                          |
| 130  | Interrupted by SIGINT (Ctrl+C)                                             |
| 141  | Broken pipe (SIGPIPE) on Unix-like systems                                 |

## Error Handling

### Token Counting Errors

If token counting is requested but tiktoken is not available, dir2text prints
this and exits with status 1:

```text
Error: Token counting was requested with -t/--tokenizer, but the required tiktoken library is not installed. To enable token counting, install dir2text with the 'token_counting' extra: 'pip install dir2text[token_counting]'.
To enable token counting, install dir2text with the 'token_counting' extra:
    pip install "dir2text[token_counting]"
    # or with uv:
    uv pip install "dir2text[token_counting]"
```
