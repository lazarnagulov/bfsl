# BFSL - Project Proposal

## Repository layout

```text
bfsl/
├── pyproject.toml                  # Member 3
├── README.md
├── docs/language-design.md
├── src/bfsl/
│   ├── ir/                         # Member 3: IR classes, invariants, source locations
│   ├── diagnostics.py              # Member 3: one diagnostic type used everywhere
│   ├── frontends/
│   │   ├── text/                   # Member 2: grammar (.tx), textX language registration, textX → IR adapter
│   │   └── uml/                    # Member 4: XMI reader, XMI → IR adapter
│   ├── config/                     # Member 1: backend and frontend settings (pyproject.toml, bfsl.toml)
│   ├── analysis/
│   │   ├── resolve.py, types.py,
│   │   │   constants.py, checks.py # Member 3
│   │   └── layout.py               # Member 1: final pass
│   ├── pipeline.py                 # Member 3: load → analyze, the only entry point
│   ├── backends/c/                 # Member 1: generator and templates
│   ├── runtime/c/                  # Member 1: bfsl_runtime.h/.c with CRC-32
│   ├── editor/                     # Member 2: language server
│   └── cli.py                      # Member 3: bfsl check / generate
├── uml/                            # Member 4: MagicDraw profile, UML example models
├── editors/vscode/                 # Member 2: VS Code extension that starts the language server
├── examples/                       # mbr.bfsl, tcp.bfsl, png.bfsl
└── tests/
    ├── unit/                       # one folder per package above
    ├── fixtures/                   # valid and invalid binary files
    ├── e2e/                        # spec → C compile → run
    └── equivalence/                # text vs UML IR and behavior
```

## Development Setup

This project requires **Python 3.13+**.

1. **Create and activate a virtual environment:**

   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```

2. **Install the package in editable mode with development dependencies:**

   ```bash
   pip install -e ".[dev]"
   ```

### Editor Support

VS Code supports highlighting, errors, completion, navigation, folding and outline for `.bfsl` files. See [`editors/vscode/README.md`](editors/vscode/README.md) for setup.

### Running Checks Locally

Before opening a pull request, run the linter, formatter, typechecker, and test suite locally to match the CI pipeline:

* **Linter & Formatter (Ruff):**
  ```bash
  ruff check .
  ruff format --check .
  ```
  *(To automatically fix lint issues and format code, run `ruff check --fix .` and `ruff format .`)*

* **Type Checker (ty):**
  ```bash
  ty check
  ```

* **Test Suite (pytest):**
  ```bash
  pytest
  ```

## Adding a New Backend or Frontend

BFSL is built around a modular architecture that allows backends and frontends to be added independently. See [Extending Components](docs/extending-components.md) for details on implementing new components.