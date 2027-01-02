"""Binary file detection utilities."""

from pathlib import Path

from dir2text.types import PathType

# Common binary file extensions (high confidence)
BINARY_EXTENSIONS = frozenset(
    {
        # Executables
        ".exe",
        ".dll",
        ".so",
        ".class",
        ".bin",
        ".dat",
        # Images
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".bmp",
        ".tiff",
        ".psd",
        ".ico",
        ".webp",
        # Videos
        ".mp4",
        ".mkv",
        ".avi",
        ".mov",
        ".mpg",
        ".vob",
        ".wmv",
        ".m4v",
        # Audio
        ".mp3",
        ".aac",
        ".wav",
        ".flac",
        ".ogg",
        ".mka",
        ".wma",
        ".m4a",
        # Archives
        ".zip",
        ".rar",
        ".7z",
        ".tar",
        ".gz",
        ".bz2",
        ".iso",
        ".xz",
        # Database
        ".mdb",
        ".sqlite",
        ".db",
        ".sqlite3",
    }
)

# Common text file extensions (high confidence)
TEXT_EXTENSIONS = frozenset(
    {
        # Source code
        ".py",
        ".js",
        ".html",
        ".css",
        ".xml",
        ".json",
        ".c",
        ".cpp",
        ".h",
        ".hpp",
        ".java",
        ".cs",
        ".rb",
        ".pl",
        ".php",
        ".sh",
        ".go",
        ".rs",
        ".ts",
        ".tsx",
        ".jsx",
        ".vue",
        ".svelte",
        ".scala",
        ".kt",
        ".swift",
        ".m",
        ".mm",
        # Documents/Config
        ".txt",
        ".md",
        ".markdown",
        ".tex",
        ".csv",
        ".tsv",
        ".log",
        ".logs",
        ".ini",
        ".cfg",
        ".conf",
        ".yaml",
        ".yml",
        ".toml",
        ".properties",
        # Web/Markup
        ".htm",
        ".xhtml",
        ".svg",
        ".rss",
        ".atom",
    }
)

# Control characters other than tab, newline and carriage return
_CONTROL_CHARACTERS = bytes(set(range(32)) - {9, 10, 13})


def is_binary_file(file_path: PathType, chunk_size: int = 8192) -> bool:
    """Detect if a file is binary using extension hints and content analysis.

    This function uses a two-phase approach:
    1. Fast-path: Check file extension for high-confidence classification
    2. Fallback: Content analysis for unknown/uncertain extensions using:
       - Null byte detection
       - Control character ratio analysis

    Args:
        file_path: Path to the file to analyze. Can be any path-like object.
        chunk_size: Number of bytes to read for content analysis. Defaults to 8192.

    Returns:
        True if the file appears to be binary, False if it appears to be text.

    Raises:
        OSError: If the file cannot be read.
        FileNotFoundError: If the file doesn't exist.

    Example:
        >>> is_binary_file("README.txt")  # doctest: +SKIP
        False
        >>> is_binary_file("image.png")  # doctest: +SKIP
        True
    """
    path_obj = Path(file_path)

    # Phase 1: Fast-path extension checking for performance optimization
    extension = path_obj.suffix.lower()

    if extension in BINARY_EXTENSIONS:
        return True

    if extension in TEXT_EXTENSIONS:
        return False

    # Phase 2: Content-based analysis for unknown extensions

    # Empty files are considered text
    try:
        if path_obj.stat().st_size == 0:
            return False
    except OSError:
        # If we can't get file stats, let the actual read operation handle the error
        pass

    try:
        with open(path_obj, "rb") as file:
            chunk = file.read(chunk_size)

        # Empty files are text
        if not chunk:
            return False

        # Check for null bytes - common indicator of binary files
        if b"\0" in chunk:
            return True

        # If more than 1% are control characters, consider it binary
        control_chars = len(chunk) - len(chunk.translate(None, _CONTROL_CHARACTERS))
        return control_chars / len(chunk) > 0.01

    except OSError:
        # Re-raise OS errors so they can be handled at higher levels
        raise
