# Basic Concepts

## Overview

dir2text prints a directory tree and the contents of its files as text for Large
Language Models (LLMs) and other analysis tasks.

## Directory Trees

### Structure Representation

dir2text creates a tree representation of your directory structure:

```text
project/
├── src/
│   ├── main.py
│   └── utils/
│       └── helpers.py
├── docs → ./README.md [symlink]
└── README.md
```

- Directories marked with trailing `/`
- Files shown without trailing markers
- Symbolic links marked with an arrow (`→`) and target path
- Sorted alphabetically (directories first, then files)
- Unicode support for file and directory names

### Tree Building

`FileSystemTree` builds the tree when it is first needed and then keeps it in
memory. `StreamingDir2Text` and `Dir2Text` build it when they are created.

## Content Processing

### Output Formats

1. XML Format (default):

```xml
<file path="src/main.py" content_type="text" tokens="42">
def main():
    print("Hello, World!")
</file>
<symlink path="docs" target="./README.md" />
```

2. JSON Format:

```json
{"type": "file", "path": "src/main.py", "content_type": "text", "content": "def main():\n    print(\"Hello, World!\")\n", "tokens": 42}
{"type": "symlink", "path": "docs", "target": "./README.md"}
```

Note: Token counts are only included when token counting is enabled with a
tokenizer model.

Unless `-T` is given, the directory tree comes first as plain text. All files
come next, then all symlinks. Binary files appear in the tree, but their
contents are left out by default.

### Content Handling

- Escaping for the output format
- UTF-8 encoding (bytes that are not valid UTF-8 are replaced with U+FFFD)
- Well-formed XML (characters XML 1.0 forbids, such as NUL, become U+FFFD)
- Files read in chunks, so memory use does not depend on file size

## Symbolic Link Handling

### Overview

dir2text offers two modes for handling symbolic links:

1. **Default Mode**: Symbolic links are represented as symlinks (not followed)
   - Links appear in tree visualization with their target
   - Links are included in content output as symlink elements
   - No duplicate content

2. **Follow Mode** (`-L` option): Symbolic links are followed
   - Target contents are processed as if they were part of the tree
   - Symlink loops are detected and prevented
   - Files may appear multiple times through different paths

In default mode nothing is followed, so a link to a parent directory is shown
with its target like any other link. With `-L`, a link that leads back to a
directory containing it is left out, and a link whose target does not exist is
shown as a link.

### Representation in Tree Visualization

**Default Mode (without `-L`):**

```text
project/
├── src/
│   └── main.py
└── link_to_src → ./src/ [symlink]
```

**Follow Mode (with `-L`):**

```text
project/
├── link_to_src/
│   └── main.py
└── src/
    └── main.py
```

### Representation in Content Output

**Default Mode (without `-L`):**

```xml
<file path="src/main.py" content_type="text">
def main():
    print("Hello, World!")
</file>
<symlink path="link_to_src" target="./src/" />
```

**Follow Mode (with `-L`):**

```xml
<file path="link_to_src/main.py" content_type="text">
def main():
    print("Hello, World!")
</file>
<file path="src/main.py" content_type="text">
def main():
    print("Hello, World!")
</file>
```

### Interaction with Exclusion Rules

1. **Pattern matching for symlinks**:
   - Patterns like `build/` (with trailing slash) are intended to match
     directories
   - For non-followed symlinks, dir2text will also check if a symlink would
     match the pattern as if it had a trailing slash
   - This ensures patterns like `node_modules/` exclude symlinks named
     "node_modules" even though they're not directories

2. **Negation patterns** (starting with `!`):
   - Later patterns override earlier ones
   - As in Git, an excluded directory is not entered, so `links/` followed by
     `!links/important` still excludes everything in `links`
   - To keep one entry, exclude the contents instead: `links/*` followed by
     `!links/important`

3. **Symlink targets**:
   - With `-L`, a link is left out if its target is excluded, so an excluded
     file or directory is not shown through a link to it
   - This applies to targets inside the scanned directory. A target outside it
     is matched only by its path through the link
   - Without `-L`, the link is shown with its target path, and no contents

### Special Files

Named pipes, sockets and devices appear in the tree, but their contents are not
read. dir2text prints a warning to stderr for each one.

## Exclusion Rules

### Overview

Exclusion rules filter out files and directories. dir2text excludes nothing by
default, so the `.git/` directory of a repository is printed unless you exclude
it.

### GitIgnore Support

dir2text uses standard .gitignore pattern syntax:

```gitignore
# Python artifacts
__pycache__/
*.pyc
*$py.class

# Build directories
build/
dist/
```

Supported patterns:

- Basic globs (`*`, `?`)
- Character classes (`[abc]`)
- Any number of directories (`**`)
- Directory markers (`dir/`)
- Negation (`!important.txt`)
- Comments (`# comment`)

## Token Counting

### Purpose

Token counts show how much of a model's context window the output will use. They
cover the tree and the file contents, but not the XML tags or JSON wrappers.

### Models and Encodings

Any model name that tiktoken knows is accepted, for example:

- `gpt-4o` (o200k_base encoding)
- `gpt-4` and `gpt-3.5-turbo` (cl100k_base encoding)
- `text-davinci-003` (p50k_base encoding)

```python
from dir2text.token_counter import TokenCounter

counter = TokenCounter(model="gpt-4")
result = counter.count("Hello, world!")
print(f"Tokens: {result.tokens}")
```

### Optional Counting

Token counting is optional and must be explicitly enabled by specifying a model:

- Line and character counts are always calculated
- Token counts are only calculated when a tokenizer model is specified
- When token counting is disabled, the library returns `None` and the command
  line omits the count

## Memory Management

### Streaming Design

File contents are read and yielded in chunks. The directory tree is held in
memory and grows with the number of files.

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules
rules = GitIgnoreExclusionRules()
rules.load_rules(".gitignore")

# Create analyzer
analyzer = StreamingDir2Text(
    "/path/to/project",
    exclusion_rules=rules,
    follow_symlinks=False,  # Default behavior, don't follow symlinks
    tokenizer_model="gpt-4"  # Optional, enable token counting
)

# Stream the tree
for line in analyzer.stream_tree():
    print(line, end='')

# Stream the contents
for chunk in analyzer.stream_contents():
    print(chunk, end='')
```

## Permission Handling

dir2text provides three permission handling modes:

```python
from dir2text import FileSystemTree
from dir2text.file_system_tree import PermissionAction
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules
rules = GitIgnoreExclusionRules()
rules.load_rules(".gitignore")

# Ignore permission errors (default)
tree = FileSystemTree(
    "/path/to/project",
    exclusion_rules=rules,
    permission_action=PermissionAction.IGNORE
)

# Skip inaccessible items and log a warning on the "dir2text" logger
tree = FileSystemTree(
    "/path/to/project",
    exclusion_rules=rules,
    permission_action=PermissionAction.WARN
)

# Raise permission errors
tree = FileSystemTree(
    "/path/to/project",
    exclusion_rules=rules,
    permission_action=PermissionAction.RAISE
)
```

Behaviors:

- IGNORE: Leave out the contents of inaccessible items, which still appear in
  the tree
- WARN: The same, and log a warning for each item
- RAISE: Stop on permission errors

The action applies to directories that cannot be listed and to files that cannot
be read. A file is checked before any of its output is written, so a skipped or
failing file never leaves a partial entry behind.

## Common Usage Patterns

### Basic Tree Visualization

```python
from dir2text import FileSystemTree

# Create and print tree
tree = FileSystemTree("/path/to/project")
print(tree.get_tree_representation())
```

### Content Processing with Line and Character Counting

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules
rules = GitIgnoreExclusionRules()
rules.load_rules(".gitignore")

# Process with XML output
analyzer = StreamingDir2Text(
    "/path/to/project",
    exclusion_rules=rules,
    output_format="xml"
)

# Stream content
for chunk in analyzer.stream_contents():
    print(chunk, end='')

# Access line and character counts
print(f"Lines: {analyzer.line_count}")
print(f"Characters: {analyzer.character_count}")
```

### LLM Preparation with Token Counting

```python
from dir2text import Dir2Text
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules

# Create exclusion rules
rules = GitIgnoreExclusionRules()
rules.load_rules(".gitignore")

# Full processing with token counting
analyzer = Dir2Text(
    "/path/to/project",
    exclusion_rules=rules,
    output_format="json",
    tokenizer_model="gpt-4"
)

# Access processed content
print(analyzer.content_string)
print(f"Total lines: {analyzer.line_count}")
print(f"Total tokens: {analyzer.token_count}")
print(f"Total characters: {analyzer.character_count}")
```

### Processing with Symlinks

```python
from dir2text import Dir2Text

# Default mode - represent symlinks without following
analyzer = Dir2Text("/path/to/project")

# Follow mode - follow symlinks and include their targets' content
analyzer_follow = Dir2Text(
    "/path/to/project",
    follow_symlinks=True
)

# Print symlink count (with follow_symlinks=True, only broken links are counted)
print(f"Symlinks: {analyzer.symlink_count}")
```
