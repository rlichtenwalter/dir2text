# Creating Custom Exclusion Rules

This guide shows how to use the built-in exclusion rules and how to write your
own.

## Built-in Rule Types

- **GitIgnoreExclusionRules**: Pattern-based exclusions using .gitignore syntax
- **SizeExclusionRules**: Size-based exclusions for filtering large files
- **CompositeExclusionRules**: Combines multiple rule types

## Basic Implementation

### Using Built-in Size-Based Rules

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.size_rules import SizeExclusionRules

# The limit can be "50MB", "1.5GB", "2GiB" (binary) or a number of bytes
rules = SizeExclusionRules("50MB", root_dir="/path/to/project")

analyzer = StreamingDir2Text(
    directory="/path/to/project",
    exclusion_rules=rules
)
```

Always pass `root_dir`, the directory being scanned. Without it, paths are
looked up in the current directory, and a file that is not found there is not
excluded.

### Custom Size-Based Rule Implementation

A rule must implement `exclude` and `has_rules`. `exclude` receives a path
relative to the scanned directory, so a rule that reads the file system needs to
know that directory:

```python
from pathlib import Path

from dir2text.exclusion_rules.base_rules import BaseExclusionRules


class CustomSizeRules(BaseExclusionRules):
    def __init__(self, max_size_bytes: int, root_dir: str):
        self.max_size = max_size_bytes
        self.root_dir = Path(root_dir)

    def exclude(self, path: str) -> bool:
        try:
            path_obj = self.root_dir / path
            if not path_obj.is_file():
                return False
            return path_obj.stat().st_size > self.max_size
        except OSError:
            return False  # Don't exclude if we can't check size

    def has_rules(self) -> bool:
        return True


# Usage
rules = CustomSizeRules(1_000_000, root_dir="/path/to/project")  # 1MB limit
```

`load_rules` and `add_rule` are optional. The base class versions raise
`NotImplementedError`.

Overriding `exclude_entry(path, is_dir)` is optional too. The tree calls it for
each file and directory it finds, and by default it calls `exclude`, so override
it only if files and directories need different treatment.

### Time-Based Rule

```python
import time
from pathlib import Path

from dir2text.exclusion_rules.base_rules import BaseExclusionRules


class TimeBasedExclusionRules(BaseExclusionRules):
    def __init__(self, root_dir: str, max_age_days: float = 30):
        self.root_dir = Path(root_dir)
        self.max_age = max_age_days * 86400  # Convert to seconds
        self.reference_time = time.time()

    def exclude(self, path: str) -> bool:
        try:
            path_obj = self.root_dir / path
            if not path_obj.is_file():
                return False  # An old directory can contain new files
            return (self.reference_time - path_obj.stat().st_mtime) > self.max_age
        except OSError:
            return False

    def has_rules(self) -> bool:
        return True

    def load_rules(self, rules_files: str | list[str]) -> None:
        # Convert to list if it's a single string
        if isinstance(rules_files, str):
            rules_files = [rules_files]

        for rules_file in rules_files:
            with open(rules_file) as f:
                days = float(f.read().strip())
            # Use the smallest age (most restrictive) from multiple files
            self.max_age = min(self.max_age, days * 86400)


# Usage
rules = TimeBasedExclusionRules("/path/to/project", max_age_days=30)
```

## Advanced Implementations

### Using Built-in Composite Rules

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.composite_rules import CompositeExclusionRules
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules
from dir2text.exclusion_rules.size_rules import SizeExclusionRules

# Combine Git exclusions with size limits
git_rules = GitIgnoreExclusionRules(".gitignore")
size_rules = SizeExclusionRules("100MB", root_dir="/path/to/project")

composite = CompositeExclusionRules([git_rules, size_rules])

# Use with dir2text - files excluded by EITHER rule are filtered out
analyzer = StreamingDir2Text(
    directory="/path/to/project",
    exclusion_rules=composite
)

# Files are excluded if they match Git patterns OR exceed the size limit
print(f"Processing {analyzer.file_count} files...")
tree_output = "".join(analyzer.stream_tree())
content_output = "".join(analyzer.stream_contents())
```

A composite can hold custom rules as well. It stops at the first rule that
excludes a path, so put rules that read the file system last.

### Supporting Multiple Rule Files

If your rule supports `load_rules`, the method should:

1. Accept either a single file path or a list of file paths
2. Process each file according to your rule logic
3. Determine how rules from multiple files interact (e.g., most restrictive
   wins, last rule wins)

Example pattern for handling multiple files:

```python
def load_rules(self, rules_files: str | list[str]) -> None:
    # Normalize input to a list
    if isinstance(rules_files, str):
        rules_files = [rules_files]

    # Process each file (open raises FileNotFoundError if it does not exist)
    for rules_file in rules_files:
        with open(rules_file) as f:
            # Process the file contents according to your rule logic
            pass  # Your implementation here
```

## Performance Optimization

### Caching Rules

A scan checks most paths only once, so a cache helps only if you use the same
rules object for several scans.

```python
from functools import lru_cache

from dir2text.exclusion_rules.base_rules import BaseExclusionRules


class CachedExclusionRules(BaseExclusionRules):
    def __init__(self, base_rules: BaseExclusionRules):
        self.base_rules = base_rules
        self._cached_entry = lru_cache(maxsize=1000)(base_rules.exclude_entry)

    def exclude(self, path: str) -> bool:
        return self.base_rules.exclude(path)

    def exclude_entry(self, path: str, is_dir: bool) -> bool:
        return self._cached_entry(path, is_dir)

    def has_rules(self) -> bool:
        return self.base_rules.has_rules()

    def load_rules(self, rules_files: str | list[str]) -> None:
        self.base_rules.load_rules(rules_files)
        self._cached_entry.cache_clear()

    def add_rule(self, rule: str) -> None:
        self.base_rules.add_rule(rule)
        self._cached_entry.cache_clear()
```

A rule that wraps another one should pass on `exclude_entry` as well as
`exclude`. Otherwise `GitIgnoreExclusionRules` does not match exactly as Git
does.

## Best Practices

Decide what `exclude` returns when a check fails. Returning `False` keeps the
file in the output. Return `True` if the file could hold something that must not
be printed.

## API Usage Examples

### Dynamic Rule Management

```python
from dir2text.exclusion_rules.composite_rules import CompositeExclusionRules
from dir2text.exclusion_rules.git_rules import GitIgnoreExclusionRules
from dir2text.exclusion_rules.size_rules import SizeExclusionRules

# Start with basic size rules
size_rules = SizeExclusionRules("100MB", root_dir="/path/to/project")
composite = CompositeExclusionRules([size_rules])

# Add more rules dynamically
git_rules = GitIgnoreExclusionRules()
git_rules.add_rule("*.tmp")
git_rules.add_rule("build/")

composite.add_rule_object(git_rules)

# Check rule composition
print(f"Composite has {composite.get_rule_count()} rule types")

# Use rules programmatically
test_files = ["large_data.csv", "build/output.js", "src/main.py"]
for file_path in test_files:
    if composite.exclude(file_path):
        print(f"Would exclude: {file_path}")
    else:
        print(f"Would include: {file_path}")
```

### Advanced Configuration

```python
from dir2text import StreamingDir2Text
from dir2text.exclusion_rules.size_rules import SizeExclusionRules

# Configure with multiple parameters
rules = SizeExclusionRules("25MB", root_dir="/path/to/project")

analyzer = StreamingDir2Text(
    directory="/path/to/project",
    exclusion_rules=rules,
    output_format="json",           # JSON output
    tokenizer_model="gpt-4",        # Token counting
    follow_symlinks=True,           # Follow symlinks
    permission_action="warn"        # Warn on permission errors
)

# Counts available before streaming
print(f"Directories: {analyzer.directory_count}")
print(f"Files: {analyzer.file_count}")
print(f"Symlinks: {analyzer.symlink_count}")

for line in analyzer.stream_tree():
    print(line, end='')

for chunk in analyzer.stream_contents():
    print(chunk, end='')

# Final metrics after processing
if analyzer.streaming_complete:
    print(f"Total lines: {analyzer.line_count}")
    print(f"Total characters: {analyzer.character_count}")
    if analyzer.token_count:
        print(f"Total tokens: {analyzer.token_count}")
```
