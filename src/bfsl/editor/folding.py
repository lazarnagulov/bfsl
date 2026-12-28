import re
from dataclasses import dataclass

_TOKEN = re.compile(r'"[^"]*"|//.*|[{}]') # skip braces inside comments and strings


@dataclass(frozen=True)
class Fold:
    """
        Lines from start to end, counted from 0.
        When folded, only start stays visible.
    """
    
    start: int
    end: int
    is_comment: bool = False


def find_folds(text: str) -> list[Fold]:
    lines = text.split("\n")
    return _blocks(lines) + _comments(lines)


def _blocks(lines: list[str]) -> list[Fold]:
    folds = []
    opened: list[int] = []  # lines of the braces that are not closed yet
    for number, line in enumerate(lines):
        for token in _TOKEN.findall(line):
            if token == "{":
                opened.append(number)
            elif token == "}" and opened:
                start, end = opened.pop(), number - 1  # the closing brace stays visible
                if end > start:
                    folds.append(Fold(start, end))
    return folds


def _comments(lines: list[str]) -> list[Fold]:
    """Two or more consecutive lines that contain only a comment."""
    folds = []
    start = None
    for number, line in enumerate([*lines, ""]):  # the empty line ends a comment at the end of the file
        if line.lstrip().startswith("//"):
            if start is None:
                start = number
        elif start is not None:
            if number - 1 > start:
                folds.append(Fold(start, number - 1, is_comment=True))
            start = None
    return folds
