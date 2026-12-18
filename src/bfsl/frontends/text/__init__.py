"""Textual frontend: textX grammar and textX model to IR adapter."""

from bfsl.frontends.text.adapter import TextResult, load_text, translate_text
from bfsl.frontends.text.language import bfsl_language, metamodel

__all__ = ["TextResult", "bfsl_language", "load_text", "metamodel", "translate_text"]
