import json
import zipfile
from pathlib import Path
from typing import Any

from textx import generator_for_language_target, language_descriptions


def _generate_extension(tmp_path: Path) -> zipfile.ZipFile:
    """Generate the extension the way textX-LS does when the project is installed."""
    vsix = tmp_path / "bfsl.vsix"
    generate = generator_for_language_target("textX", "vscode")
    generate(None, None, str(vsix), True, False, project_name="bfsl")
    return zipfile.ZipFile(vsix)


def test_language_is_registered_for_bfsl_files() -> None:
    language = language_descriptions()["bfsl"]

    assert language.pattern == "*.bfsl"
    assert language.project_name == "bfsl"


def test_extension_recognizes_bfsl_files(tmp_path: Path) -> None:
    with _generate_extension(tmp_path) as vsix:
        package: dict[str, Any] = json.loads(vsix.read("extension/package.json"))

    assert package["contributes"]["languages"] == [{"id": "bfsl", "extensions": ["bfsl"]}]
    assert package["contributes"]["grammars"][0]["path"] == "syntaxes/bfsl.json"
    # diagnostics come from the textX language server, which this extension activates
    assert package["extensionDependencies"] == ["textX.textX"]


def test_extension_highlights_keywords_and_comments(tmp_path: Path) -> None:
    with _generate_extension(tmp_path) as vsix:
        syntax: dict[str, Any] = json.loads(vsix.read("extension/syntaxes/bfsl.json"))

    repository = syntax["repository"]
    keywords = " ".join(pattern["match"] for pattern in repository["language_keyword"]["patterns"])
    comments = [pattern.get("match") or pattern.get("begin") for pattern in repository["comment"]["patterns"]]
    assert syntax["scopeName"] == "source.bfsl"
    for keyword in ("struct", "format", "endian", "switch", "u32", "bytes"):
        assert keyword in keywords
    assert comments == ["//.*$", "/\\*"]
