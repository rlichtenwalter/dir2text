import pytest

from dir2text.output_strategies.xml_strategy import XMLOutputStrategy


@pytest.fixture
def xml_strategy():
    """Fixture to provide a clean XMLOutputStrategy instance for each test."""
    return XMLOutputStrategy()


def test_format_start():
    """Test the format_start method with various inputs."""
    strategy = XMLOutputStrategy()

    # Test basic path with default text type
    assert strategy.format_start("test.py") == '<file path="test.py" content_type="text">\n'

    # Test path with special characters
    assert strategy.format_start("test & file.py") == '<file path="test &amp; file.py" content_type="text">\n'

    # Test with binary type
    assert strategy.format_start("image.png", "binary") == '<file path="image.png" content_type="binary">\n'

    # Test with token count
    assert strategy.format_start("test.py", "text", 42) == '<file path="test.py" content_type="text" tokens="42">\n'

    # Test binary file with token count
    assert (
        strategy.format_start("data.bin", "binary", 123)
        == '<file path="data.bin" content_type="binary" tokens="123">\n'
    )


def test_path_whitespace_round_trips(xml_strategy):
    """XML parsers normalize literal attribute whitespace to spaces."""
    import xml.etree.ElementTree as ET

    path = "a\tb\nc\rd &#10;.txt"
    target = "../" + path
    file_xml = xml_strategy.format_start(path) + xml_strategy.format_end()
    link_xml = xml_strategy.format_symlink(path, target)

    assert ET.fromstring(file_xml).get("path") == path  # noqa: S314 - synthetic output
    link = ET.fromstring(link_xml)  # noqa: S314 - synthetic output
    assert link.get("path") == path
    assert link.get("target") == target


def test_format_content():
    """Test the format_content method with various inputs."""
    strategy = XMLOutputStrategy()

    # Test plain text
    assert strategy.format_content("Hello, world!") == "Hello, world!"

    # Test content with special XML characters
    assert strategy.format_content("<test>&</test>") == "&lt;test&gt;&amp;&lt;/test&gt;"

    # Test content with multiple lines
    assert strategy.format_content("line1\nline2") == "line1\nline2"


def test_format_end():
    """Test the format_end method."""
    strategy = XMLOutputStrategy()

    # Test basic end tag
    assert strategy.format_end() == "</file>\n"

    # Test end tag with token count (should raise ValueError)
    with pytest.raises(ValueError):
        strategy.format_end(42)


def test_format_symlink():
    """Test the format_symlink method."""
    strategy = XMLOutputStrategy()

    # Test basic symlink
    assert strategy.format_symlink("link.py", "./real.py") == '<symlink path="link.py" target="./real.py" />\n'

    # Test symlink with special characters
    assert (
        strategy.format_symlink("link & symlink.txt", '../path/with "quotes"')
        == '<symlink path="link &amp; symlink.txt" target="../path/with &quot;quotes&quot;" />\n'
    )

    # Test symlink with path structure
    assert (
        strategy.format_symlink("dir1/dir2/link.md", "../../README.md")
        == '<symlink path="dir1/dir2/link.md" target="../../README.md" />\n'
    )


def test_file_extension():
    """Test the get_file_extension method."""
    strategy = XMLOutputStrategy()
    assert strategy.get_file_extension() == ".xml"


def test_complete_file_output():
    """Test a complete file output sequence."""
    strategy = XMLOutputStrategy()

    output = []
    output.append(strategy.format_start("test.py", "text", 100))
    output.append(strategy.format_content('def test():\n    print("Hello")'))
    output.append(strategy.format_end())

    expected = '<file path="test.py" content_type="text" tokens="100">\ndef test():\n    print("Hello")</file>\n'

    assert "".join(output) == expected


@pytest.mark.parametrize("char", ["\x00", "\x01", "\x08", "\x0b", "\x0c", "\x1f", "￾", "￿", "\ud800"])
def test_format_content_replaces_xml_illegal_characters(char):
    """Characters XML 1.0 forbids (even as character references) become U+FFFD."""
    strategy = XMLOutputStrategy()
    assert strategy.format_content(f"a{char}b") == "a�b"


def test_format_content_keeps_legal_whitespace_and_unicode():
    """Tab, newline, carriage return and ordinary non-ASCII text pass through."""
    strategy = XMLOutputStrategy()
    text = "a\tb\nc\rd café 世 \U0001f600"
    assert strategy.format_content(text) == text


def test_paths_with_xml_illegal_characters_are_replaced():
    """File and symlink paths are sanitized as well as content."""
    strategy = XMLOutputStrategy()
    assert strategy.format_start("bad\x01name.txt") == '<file path="bad�name.txt" content_type="text">\n'
    assert "\x02" not in strategy.format_symlink("link\x02", "target\x03")


_ILLEGAL_C0 = [chr(c) for c in (*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20))]


def _reference_replace(text: str) -> str:
    """The plain regex replacement the fast check must stay equivalent to."""
    from dir2text.output_strategies.xml_strategy import _XML_ILLEGAL_CHARS

    return _XML_ILLEGAL_CHARS.sub("�", text)


@pytest.mark.parametrize(
    "text",
    [
        "plain ascii text\twith\ttabs\r\nand newlines\n" * 5,
        "café naïve ÿ latin one " * 5,
        "日本語のテキスト CJK text\n" * 5,
        "",
    ],
    ids=["ascii", "latin1", "cjk", "empty"],
)
def test_replace_illegal_clean_text_is_unchanged(text):
    """Clean text is returned as is, matching the regex."""
    from dir2text.output_strategies.xml_strategy import _replace_illegal

    assert _replace_illegal(text) == _reference_replace(text) == text


@pytest.mark.parametrize("char", _ILLEGAL_C0, ids=[f"U+{ord(c):04X}" for c in _ILLEGAL_C0])
def test_replace_illegal_each_c0_control(char):
    """Each illegal C0 control is replaced by U+FFFD, alone and inside ASCII, Latin-1 and CJK text."""
    from dir2text.output_strategies.xml_strategy import _replace_illegal

    for text in (char, f"a{char}b", f"café{char}ÿ", f"日{char}本"):
        assert _replace_illegal(text) == _reference_replace(text)
        assert char not in _replace_illegal(text)
    assert _replace_illegal(char) == "�"


@pytest.mark.parametrize("char", ["￾", "￿", "\ud800", "\udfff"], ids=["fffe", "ffff", "lone-hi", "lone-lo"])
def test_replace_illegal_noncharacters_and_surrogates(char):
    """U+FFFE, U+FFFF and lone surrogates are replaced, as the regex does."""
    from dir2text.output_strategies.xml_strategy import _replace_illegal

    for text in (char, f"a{char}b", f"café{char}"):
        assert _replace_illegal(text) == _reference_replace(text)
        assert _replace_illegal(text).count("�") == 1


def test_replace_illegal_allowed_whitespace_kept():
    """Tab, newline and carriage return are legal and survive."""
    from dir2text.output_strategies.xml_strategy import _replace_illegal

    assert _replace_illegal("a\tb\nc\rd") == "a\tb\nc\rd"


def test_xml_escape_equivalent_to_regex_then_escape():
    """The public xml_escape matches regex replacement followed by saxutils.escape."""
    from xml.sax.saxutils import escape

    from dir2text.output_strategies.xml_strategy import xml_escape

    for text in ("a < b & c", "x\x00<y>日￾", "café \x1f &", "\ud800"):
        assert xml_escape(text) == escape(_reference_replace(text), {})
    assert xml_escape('say "hi"\x01', {'"': "&quot;"}) == "say &quot;hi&quot;�"
