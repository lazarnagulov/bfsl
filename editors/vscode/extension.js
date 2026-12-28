// Starts the BFSL language server (python -m bfsl.editor) and connects VS Code to it.
const vscode = require("vscode");
const { LanguageClient } = require("vscode-languageclient/node");

let client;

// The interpreter selected with "Python: Select Interpreter", where bfsl is installed.
async function pythonPath() {
  const python = vscode.extensions.getExtension("ms-python.python");
  if (python) {
    const { environments } = await python.activate();
    const selected = await environments.resolveEnvironment(environments.getActiveEnvironmentPath());
    if (selected?.executable.uri) return selected.executable.uri.fsPath;
  }
  return "python";
}

async function activate() {
  const command = await pythonPath();
  const serverOptions = { command, args: ["-m", "bfsl.editor"] };
  const clientOptions = { documentSelector: [{ language: "bfsl" }] };
  client = new LanguageClient("bfsl", "BFSL Language Server", serverOptions, clientOptions);
  try {
    await client.start();
  } catch (error) {
    vscode.window.showErrorMessage(`The BFSL language server did not start with '${command}': ${error}`);
  }
}

function deactivate() {
  return client?.isRunning() ? client.stop() : undefined;
}

module.exports = { activate, deactivate };
