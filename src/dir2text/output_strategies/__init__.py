"""Output strategies that format file content as XML or JSON."""

from .base_strategy import OutputStrategy
from .json_strategy import JSONOutputStrategy
from .xml_strategy import XMLOutputStrategy

__all__ = ["JSONOutputStrategy", "OutputStrategy", "XMLOutputStrategy"]
