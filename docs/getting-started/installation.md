# Installation Guide

This guide covers installation methods for dir2text and its optional token
counting feature.

## Prerequisites

- Python 3.11 or later
- pip for package installation
- Optional: Rust compiler and Cargo (only if `tiktoken` has no prebuilt wheel
  for your platform)

## Basic Installation

```bash
# Basic installation
pip install dir2text

# With token counting support
pip install "dir2text[token_counting]"
```

## Token Counting Support

Token counting needs the `tiktoken` library, which the `token_counting` extra
installs. Prebuilt wheels cover common platforms. `tiktoken` downloads each
encoding the first time it is used, so the first run needs network access.

### Installing Rust (only if no tiktoken wheel is available)

#### Linux/macOS

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
```

#### Windows

1. Download and run [rustup-init.exe](https://win.rustup.rs/)
2. Follow the installation prompts

If you need Rust, make sure it is in your PATH before installing dir2text with
token counting.

## Virtual Environments

Using virtual environments is recommended:

```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# On Windows:
venv\Scripts\activate
# On Unix-like systems:
source venv/bin/activate

# Install dir2text
pip install dir2text
```

## Verifying Installation

After installation, verify everything works:

```bash
# Check CLI availability
dir2text --help

# Check Python package import
python -c "import dir2text; print(dir2text.__version__)"

# Test token counting if installed
python -c "from dir2text.token_counter import TokenCounter; print(TokenCounter('gpt-4').count('Hello').tokens)"
```

The last command prints a number if token counting works. It raises
`TokenizerNotAvailableError` if the extra is not installed.

## Common Issues and Solutions

### Token Counter Not Available

If you see `TokenizerNotAvailableError` in Python, or "the required tiktoken
library is not installed" on the command line:

1. Install with token counting support:
   ```bash
   pip install "dir2text[token_counting]"
   ```
2. If pip tries to build `tiktoken` from source, install a Rust compiler
3. Verify Python version is 3.11 or later

### Permission Errors

If pip reports a permission error, install in a virtual environment (see above)
or use `pip install --user`.

## Upgrading

```bash
pip install --upgrade dir2text
```

## Uninstallation

```bash
pip uninstall dir2text
```

## Getting Help

If the solutions above do not help, create an issue in the
[GitHub repository](https://github.com/rlichtenwalter/dir2text)
