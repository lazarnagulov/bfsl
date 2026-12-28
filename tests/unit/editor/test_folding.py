from bfsl.editor.folding import Fold, find_folds


def test_nested_blocks() -> None:
    text = """\
struct A {
    x: u8;
    validate {
        x > 0;
    }
}
struct B { y: u8; }
"""
    assert find_folds(text) == [Fold(2, 3), Fold(0, 4)]


def test_comments() -> None:
    text = """\
// first
// second
const A: u8 = 1; // after code
// alone
const B: u8 = 2;
// at the
// end"""
    assert find_folds(text) == [Fold(0, 1, is_comment=True), Fold(5, 6, is_comment=True)]


def test_unbalanced_braces() -> None:
    assert find_folds("}\nstruct A {\n    x: u8;\n") == []


def test_unfinished_block_does_not_hide_the_finished_one() -> None:
    assert find_folds("struct A {\n    x: u8;\n}\nstruct B {\n    y:") == [Fold(0, 1)]


def test_braces_in_strings_and_comments() -> None:
    assert find_folds('const A: bytes[1] = ascii("{"); // {\n\n\n}') == []
