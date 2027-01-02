# Creating Custom Output Formats

This guide shows how to create a custom output format by implementing the
`OutputStrategy` interface. Custom strategies work with `FileContentPrinter`.
`StreamingDir2Text`, `Dir2Text` and the command line accept only `xml` and
`json`.

## Basic Implementation

### Simple Text Format

```python
from dir2text import FileSystemTree
from dir2text.file_content_printer import FileContentPrinter
from dir2text.output_strategies import OutputStrategy


class SimpleTextStrategy(OutputStrategy):
    @property
    def requires_tokens_in_start(self) -> bool:
        return True  # The token count is written by format_start

    def format_start(
        self, relative_path: str, file_type: str = "text", file_token_count: int | None = None
    ) -> str:
        header = f"=== {relative_path} ==="
        if file_token_count is not None:
            header += f" ({file_token_count} tokens)"
        return f"{header}\n"

    def format_content(self, content: str) -> str:
        return content

    def format_end(self, file_token_count: int | None = None) -> str:
        return "\n" + "=" * 40 + "\n"

    def format_symlink(self, relative_path: str, target_path: str) -> str:
        return f"=== {relative_path} -> {target_path} ===\n"

    def get_file_extension(self) -> str:
        return ".txt"


# Usage
fs_tree = FileSystemTree("/path/to/project")
printer = FileContentPrinter(fs_tree, SimpleTextStrategy(), errors="replace")
for _abs_path, _rel_path, chunks in printer.yield_file_contents():
    for chunk in chunks:
        print(chunk, end="")
```

All of these methods are required. If `requires_tokens_in_start` is `False`, the
token count is passed to `format_end` instead. `format_content` is called for
each chunk of a file, and not at all for an empty file.

`errors="replace"` replaces bytes that are not valid UTF-8. The default,
`"strict"`, raises an error for such a file.

With `binary_action=BinaryAction.ENCODE`, a binary file is passed as base64 text
with `file_type` set to `"binary"`, and its `relative_path` already ends in
`[binary]`.

### Markdown Format

````python
from dir2text.output_strategies import OutputStrategy


class MarkdownStrategy(OutputStrategy):
    @property
    def requires_tokens_in_start(self) -> bool:
        return True

    def format_start(
        self, relative_path: str, file_type: str = "text", file_token_count: int | None = None
    ) -> str:
        header = f"## File: {relative_path}\n\n"
        if file_token_count is not None:
            header += f"*Tokens: {file_token_count}*\n\n"
        return f"{header}```\n"

    def format_content(self, content: str) -> str:
        return content

    def format_end(self, file_token_count: int | None = None) -> str:
        return "\n```\n\n---\n\n"

    def format_symlink(self, relative_path: str, target_path: str) -> str:
        return f"## Symlink: {relative_path} -> {target_path}\n\n---\n\n"

    def get_file_extension(self) -> str:
        return ".md"
````

A file that itself contains a line of three backticks ends the code block early.

## Advanced Implementations

### HTML with Syntax Highlighting

This example needs Pygments (`pip install pygments`).

```python
import html

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_for_filename
from pygments.util import ClassNotFound

from dir2text.output_strategies import OutputStrategy


class HTMLStrategy(OutputStrategy):
    def __init__(self) -> None:
        self.formatter = HtmlFormatter(style="monokai")
        self.lexer = TextLexer()
        self._write_css = True

    @property
    def requires_tokens_in_start(self) -> bool:
        return True

    def format_start(
        self, relative_path: str, file_type: str = "text", file_token_count: int | None = None
    ) -> str:
        try:
            self.lexer = get_lexer_for_filename(relative_path)
        except ClassNotFound:
            self.lexer = TextLexer()

        result = []

        # Add CSS on first file
        if self._write_css:
            result.append(f"<style>{self.formatter.get_style_defs()}</style>")
            self._write_css = False

        result.append('<div class="file-container">')
        result.append(f"<h3>{html.escape(relative_path)}</h3>")
        if file_token_count is not None:
            result.append(f'<div class="token-count">Tokens: {file_token_count}</div>')

        return "\n".join(result)

    def format_content(self, content: str) -> str:
        return highlight(content, self.lexer, self.formatter)

    def format_end(self, file_token_count: int | None = None) -> str:
        return "</div>\n"

    def format_symlink(self, relative_path: str, target_path: str) -> str:
        return f"<p>{html.escape(relative_path)} → {html.escape(target_path)}</p>\n"

    def get_file_extension(self) -> str:
        return ".html"
```

Files are read in chunks of about 64 KB and each chunk is highlighted on its
own, so highlighting can be wrong where a chunk of a larger file begins.
