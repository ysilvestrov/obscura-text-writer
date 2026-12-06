# Installation and launch

## Requirements

- Windows 10 or 11, the only officially supported system. On Linux and macOS the application can run from source, but unofficially and without guarantees: these systems are not tested, and some features (such as “Connect to Claude”) work only on Windows.
- [Python](https://www.python.org/downloads/) 3.10 or newer, only for installing from source.
- A model API: a local OpenAI-compatible server (for example LM Studio) or an OpenRouter, Venice, Anthropic or OpenAI account.

## Microsoft Store

To work through a chat, install the corresponding client. You can test first run through Codex from a source checkout using the wizard instructions. [The Codex option](first-run.md#the-codex-option)

Obscura is available in the Microsoft Store: [Obscura Text Writer](https://apps.microsoft.com/detail/9NQBVZW2SW2X?hl=en-US). It installs from there without Python or a console, with the bridge for chat clients and the Claude skills included, and updates through the Store. The free Store version has no [parts and arcs](book-structure.md), no [book series](series.md) and no level 2 of sexual content ([Age rating](content-rating.md)). The workspace has no buttons for running several scenes automatically: a chat over [MCP](mcp.md#the-microsoft-store-version) runs several stages or scenes in a row. One book with parts or one series of two books can be tried for free: see [Trial in the Microsoft Store build](paid.md#trial-in-the-microsoft-store-build). What the paid version adds is described on the [Paid version](paid.md) page. For the full set of features, install the application from source with the steps below.

Obscura connects to chat clients (Claude Desktop, Claude Code) with the “Connect to Claude” button in the library; see [Chat clients (MCP)](mcp.md).

## Installing from source

Download the [obscura-text-writer](https://github.com/ysilvestrov/obscura-text-writer) repository and open PowerShell in its folder:

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements-lock.txt
./.venv/Scripts/python.exe -m pip install --no-deps -e ".[web,publication]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The last command creates `.env` only when the file does not exist yet, so running the block again does not erase your keys.

## Provider keys

The simplest way is the **Set up models** wizard in the top bar: it checks and stores the OpenRouter key without `.env` ([First run](first-run.md)). For other providers, or without the wizard:

Open `.env` in a text editor and fill in the key only for the provider you will use:

- `OPENROUTER_API_KEY` for OpenRouter;
- `VENICE_API_KEY` for Venice (only models with `uncensored=true`);
- `ANTHROPIC_API_KEY` for Anthropic;
- `OPENAI_API_KEY` for OpenAI.

A local provider needs no key. Keys stay on your computer; do not publish the `.env` file.

### A key in the settings instead of `.env`

You can also enter the key in the application: **Settings → Models**, the "Provider key" block under the provider and model fields (the evaluator and helper classification settings have the same block). The key is kept in the Windows credential store, works at once without a restart, and is never shown again: you only see where it comes from.

- If a key exists both in `.env` and in the store, the one from `.env` is used; the block says so.
- A key in the store belongs to the variable name ("Connection parameters" → "Environment variable with the key") and is shared by all your stories and data folders on this computer.
- "Delete saved key" removes it from the store; on Windows the entry is also visible in Credential Manager under the name `Obscura`.

In an installation from source this needs the `keyring` package, which is not in `requirements-lock.txt`:

```powershell
./.venv/Scripts/python.exe -m pip install "keyring>=25,<26"
```

Without it the block reports that the store is unavailable, and the key has to be set in `.env`.

## Launch

Keep personal stories in a separate folder outside the application folder:

```powershell
./scripts/start.ps1 -DataDir "$env:LOCALAPPDATA/ObscuraTextWriter/data"
```

The browser opens `http://127.0.0.1:8760`. The server listens only on your computer. The Store application uses port 8765 by default, so both can run at the same time. The `-Port` parameter sets another port, for example `-Port 8770`. Stop it with `Ctrl+C` in the PowerShell window.

If running PowerShell scripts is not allowed, use the direct command:

```powershell
./.venv/Scripts/python.exe -m storygen.server --data-dir "$env:LOCALAPPDATA/ObscuraTextWriter/data" --env-file .env --open-browser
```

### Launch without a console

The `storygen-desktop` command starts the application without a PowerShell window:

```powershell
./.venv/Scripts/pythonw.exe -m storygen.desktop --env-file .env
```

`./scripts/start.ps1 -Desktop` does the same: it starts the application without a console, with the same stories folder as the ordinary launch (`data` in the application folder or the `-DataDir` value) and with the application's `.env`. The `-Port` option has no effect in this mode.

- `--env-file .env` takes provider keys from the same `.env` file as the ordinary launch. Without this option the application looks for `.env` in the stories folder; a key saved in the settings (Windows credential store) works in both cases.

- Stories are kept in the `Obscura` folder of your profile (`%USERPROFILE%\Obscura`); `--data-dir` sets another folder.
- The log is `logs\obscura.log` in the stories folder. If the application cannot start, it shows a message in the Windows display language with a short reason and the path of the log. The log keeps the diagnostic details in English.
- If port 8765 is busy, the application takes a free one; the address is in the log and in the `server.json` file.
- Before the database format is upgraded, the application makes a backup into the neighbouring `Obscura-backups` folder and does not start if the backup cannot be made. It never deletes old backups.
- Launching it again while it is running only shows its window.

On Windows the application opens in a separate Microsoft Edge window, without tabs or an address bar. The window has its own profile in the hidden `.window` folder inside the stories folder: your bookmarks, extensions and site sign-ins are not there, and backups leave this profile out. Links to other sites open from the window in your usual browser. Without Edge the application opens in the browser as an ordinary page.

On Windows the tray icon appears right away. A left click shows the Obscura window: an open window comes to the front and a minimized one is restored; a new one opens only when the previous one is closed. A right click shows the menu "Open Obscura", "Stories folder", "Quit"; "Quit" also closes the window. On other systems there is no icon: stop the application with Ctrl+C in the terminal.

## Models

The **Set up models** wizard picks an OpenRouter model bundle and a budget for all new stories ([First run](first-run.md)). To set up the roles by hand, after the first launch open **Settings → Models** and, for each role, set the provider, the API address, the exact model ID and the limits. A local server usually listens on `http://localhost:1235/v1`. The model list button shows available IDs and known prices.

## Backup

Stop the server before copying. The built-in backup checks integrity and hashes:

```powershell
./.venv/Scripts/storygen.exe backup --data-dir "$env:LOCALAPPDATA/ObscuraTextWriter/data" --destination "D:/Backups/obscura-2026-11-11" --json
./.venv/Scripts/storygen.exe restore --backup-dir "D:/Backups/obscura-2026-11-11" --destination "D:/Restored/obscura" --json
```

Destination parent folders must exist. Restore creates only a new folder and overwrites nothing. You can also copy the **whole** data folder of a stopped server; do not copy the database apart from the texts.

To check the data folder without changing it, run `./.venv/Scripts/storygen.exe fsck --data-dir "<folder>" --json`. It reports problems but repairs and deletes nothing. Service commands (`fsck`, `backup`, `restore` and the other `storygen-*` tools) always write in English, whatever the interface language. If a backup or restore was interrupted, do not use the incomplete folder: repeat the restore from a verified backup into another new folder.

## Updating

Save manual edits, stop the server, update the code and start the server again. The data schema is updated when the storage opens. After a crash, unfinished runs are marked interrupted and continue only on your command.
