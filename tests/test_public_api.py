"""The import paths the README and docs use resolve."""

import dir2text
import dir2text.file_system_tree
import dir2text.output_strategies
from dir2text.dir2text import Dir2Text, StreamingDir2Text
from dir2text.file_system_tree.file_system_tree import FileSystemTree
from dir2text.file_system_tree.permission_action import PermissionAction
from dir2text.output_strategies.base_strategy import OutputStrategy
from dir2text.output_strategies.json_strategy import JSONOutputStrategy
from dir2text.output_strategies.xml_strategy import XMLOutputStrategy


def test_top_level_exports():
    """``from dir2text import ...`` works for the documented classes."""
    assert dir2text.StreamingDir2Text is StreamingDir2Text
    assert dir2text.Dir2Text is Dir2Text
    assert dir2text.FileSystemTree is FileSystemTree


def test_file_system_tree_package_exports():
    """``from dir2text.file_system_tree import ...`` works for the documented names."""
    assert dir2text.file_system_tree.FileSystemTree is FileSystemTree
    assert dir2text.file_system_tree.PermissionAction is PermissionAction


def test_output_strategies_package_exports():
    """``from dir2text.output_strategies import ...`` works for the documented names."""
    assert dir2text.output_strategies.OutputStrategy is OutputStrategy
    assert dir2text.output_strategies.XMLOutputStrategy is XMLOutputStrategy
    assert dir2text.output_strategies.JSONOutputStrategy is JSONOutputStrategy
