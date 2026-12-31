# BFSL in VS Code

Two language servers work side by side:

| | Provides |
| --- | --- |
| [textX-LS](https://github.com/textX/textX-LS) | highlighting, syntax errors and unknown type names |
| BFSL language server (`src/bfsl/editor`) | semantic and layout errors, completion, go to definition, find references, folding, outline |

## Setup

1. Install the project in a virtual environment: `pip install -e ".[dev]"`.
2. In VS Code, install the **textX** extension (`textX.textX`), choose that environment with **Python: Select Interpreter** and run **Developer: Reload Window**.
3. Right-click `pyproject.toml` and choose **Install textX project**.
4. Build and install the extension from this folder (requires Node.js 22+):

   ```bash
   cd editors/vscode
   npm install
   npm run package
   code --install-extension bfsl-language-server.vsix
   ```

5. Reload the window and open a `.bfsl` file, for example `tests/fixtures/text/png.bfsl`.

After changing the Python code of the server, reload the window. Repeat step 4 only after changing this folder.

To try the extension without installing it, run `npm install`, then `code --extensionDevelopmentPath=<path to this folder>`.

## Troubleshooting

**View → Output → BFSL Language Server** should say `BFSL language server ... started`. If it does not, check the selected interpreter.

## Limitations

- While a document has errors, navigation does not work on the edited lines, and positions in the outline can be shifted.
- Completion offers nothing below a syntax error, and in expressions it can offer names that do not fit.
- Only the first syntax error or unknown type name is shown, and semantic and layout errors appear after it is fixed.
- Operators such as `=>` and `<=`, identifiers, hexadecimal literals and `$value` are not highlighted.

## Notes for developers

- Keep `version` in `pyproject.toml` static: textX-LS cannot read a dynamic one.
- Keep the RREL `^declarations` in `NamedType` (`bfsl.tx`): textx-gen-coloring needs it with textX 4.4.0.
