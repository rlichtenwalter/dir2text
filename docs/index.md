# dir2text Documentation

`dir2text` is a Python library and command-line tool that prints a directory
tree and the contents of its files as text, mainly as input for Large Language
Models (LLMs).

## Quick Start

```bash
# Install with pip
pip install dir2text

# Basic usage - output directory structure and contents
dir2text /path/to/directory

# Output as JSON instead of XML
dir2text /path/to/directory --format json

# Exclude files using a .gitignore in the current directory, and the Git data
dir2text /path/to/directory -e .gitignore -i ".git/"

# Enable token counting (requires token_counting extra)
dir2text /path/to/directory --tokenizer gpt-4
```

## Key Features

- Directory tree visualization similar to the Unix `tree` command
- File contents as XML or JSON
- Exclusions with `.gitignore` patterns
- Optional token counting for LLM context management (with `token_counting`
  extra)
- Python API for programmatic use

## Common Use Cases

1. **LLM Code Analysis**

   ```bash
   dir2text /path/to/project -e .gitignore -i ".git/" --tokenizer gpt-4 > project.txt
   ```

2. **Project Documentation**

   ```bash
   dir2text /path/to/project --no-contents > structure.txt
   ```

3. **Machine-Readable Output**

   ```bash
   dir2text /path/to/project --no-tree --format json > project.jsonl
   ```

## Basic Python Usage

```python
from dir2text import StreamingDir2Text

analyzer = StreamingDir2Text("/path/to/directory")

# Print directory structure
for line in analyzer.stream_tree():
    print(line, end="")

# Print file contents with XML formatting
for chunk in analyzer.stream_contents():
    print(chunk, end="")
```
