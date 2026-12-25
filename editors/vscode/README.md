# BFSL in VS Code

Editor support comes from [textX-LS](https://github.com/textX/textX-LS), the textX language server and its VS Code extension. BFSL is registered as a textX language through the `textx_languages` entry point in `pyproject.toml`, so textX-LS can generate and install the BFSL extension itself. Nothing in this folder is installed by hand, and the generated extension is not kept in the repository.

The generated extension provides:

- recognition of `.bfsl` files (language id `bfsl`);
- syntax highlighting, a TextMate grammar that [textx-gen-coloring](https://github.com/textX/textx-gen-coloring) generates from `src/bfsl/frontends/text/bfsl.tx`;
- syntax and textX model errors (for example an unknown type name), shown by textX-LS when a `.bfsl` file is opened or changed.

Checks beyond the textX model (the `bfsl check` analysis) are not shown in the editor yet.

## Setup

1. Install the project in a virtual environment, as described in the root README (`pip install -e ".[dev]"`).
2. In VS Code, install the **textX** extension (`textX.textX`), select the project's virtual environment as the Python interpreter (**Python: Select Interpreter**), then run **Developer: Reload Window**. The language server takes the interpreter only when it starts. It must be the project's Python 3.13 environment: with any other interpreter, installing the project fails with `requires a different Python`. On first activation, textX-LS installs its language server, `textx-gen-vscode` and `textx-gen-coloring` into that environment.
3. In the Explorer, right-click `pyproject.toml` and choose **Install textX project**. textX-LS installs the `bfsl` project in editable mode, generates the BFSL extension (`textX.bfsl`) and installs it.
4. Open any `.bfsl` file, for example `tests/fixtures/text/png.bfsl`.

Because the project is installed in editable mode, textX-LS watches the grammar: after a change to a `.tx` file it regenerates the highlighting and validates the open files again.

To remove the extension, use **Uninstall textX project** from the textX view or from the context menu.

## Generating the extension manually

The extension can also be generated as a `.vsix` file without textX-LS, with the same generator that textX-LS uses:

```bash
textx generate src/bfsl/frontends/text/bfsl.tx --target vscode --project_name bfsl -o bfsl.vsix
code --install-extension bfsl.vsix
```

The generator reads the languages of the installed `bfsl` project; the grammar path is required by the `textx` command but not used. The extension still depends on the textX extension, which provides the diagnostics. `*.vsix` files are ignored by git.

## Known limitations

- textX-LS reads the project version from `[project] version` in `pyproject.toml` and uses it as the extension's version, so the version must stay static (not `dynamic`). Otherwise the extension is generated with version `None` and VS Code refuses to install it.
- textx-gen-coloring parses the grammar with textX's own `.tx` grammar. In textX 4.4.0 that grammar requires an RREL in every reference with a match rule (fixed upstream in textX/textX#447, not yet released), so `NamedType` in `bfsl.tx` gives its reference the explicit RREL `^declarations`. It resolves the same types as the default lookup.
- The generated highlighting comes from the grammar alone: keywords and punctuation are colored, but identifiers, `$value`/`$remaining` and hexadecimal literals are not. textx-gen-vscode also HTML-escapes the operator patterns, so `=>`, `<=`, `>=`, `&&`, `<<` and `>>` are not colored.
- textX stops at the first error, so at most one error is shown per file.
