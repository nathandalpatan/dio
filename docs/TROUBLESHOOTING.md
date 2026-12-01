# Troubleshooting

## The popup says the text couldn't be captured

DIO reads the selection with Windows UI Automation, and falls back to copying it (see [Architecture](ARCHITECTURE.md#1-capturing-the-selection)). The popup message tells you which step failed:

| Message | Cause | What to do |
|---|---|---|
| Another app is using the clipboard | Another program kept the clipboard open for longer than 250 ms | Try again; close clipboard managers if it keeps happening |
| The app didn't copy the selection | The app ignored the copy keystroke or the text is no longer selected | Highlight the text again |
| Your clipboard holds something DIO can't safely restore | The clipboard holds a screenshot or another format DIO can't back up | Copy some plain text, then try again |
| The app that last copied something isn't responding | The program that owns the clipboard didn't hand over its data | Copy some text yourself, or restart that program |
| Windows blocked DIO from copying in this app / DIO can't access this app | The app runs as administrator | Run DIO as administrator too, or use another app |
| Release the shortcut keys | The shortcut's keys were still held after a second | Press and release the shortcut |
| The terminal has no selection | The program in Windows Terminal handles the mouse | Double-click the word and leave the pointer on it, or hold <kbd>Shift</kbd> while selecting |
| DIO can't read selections in the classic console | The old console window can't be verified safely | Use Windows Terminal |
| Couldn't capture the selected text | An unexpected error | See `capture.log` below |

### `capture.log`

Each failure is recorded in `%APPDATA%\app.dio.dictionary\capture.log` with the app name and the error from both capture methods. It never contains your text ([Privacy](PRIVACY.md#capturelog)). Include the latest lines when reporting a problem.

### Testing a specific app

From a clone of the repository, run the selection probe, switch to the app within five seconds and highlight some text:

```bash
cargo test --manifest-path src-tauri/Cargo.toml probe_selection -- --ignored --nocapture
```

It reports the app, what UI Automation returned, what the clipboard fallback returned, and the message the popup would show. `DIO_PROBE_DELAY=10` gives you more time. The probe sends a real copy keystroke to the app and restores the clipboard as DIO does.

## Apps that can't be read

- Apps running as administrator, unless DIO also runs as administrator (Windows blocks input from lower-privilege apps)
- Games and other apps that draw their own text without exposing it
- Remote-desktop and virtual-machine windows
- Password fields, deliberately

## Speech

- **No voice:** install it in **Settings → Pronunciation**. Until then, the speaker plays a dictionary recording when one exists.
- **The first speech takes a moment:** the model loads into memory when DIO starts or after installation.
- **Odd pronunciation:** words outside Kokoro's lexicon fall back to CMUdict, then to spelling out the letters.

## Installation

- **SmartScreen warning:** the installer isn't Authenticode-signed yet. Choose **More info → Run anyway**.
- **The shortcut does nothing:** another app may own it. Settings shows an error if registration failed; choose a different shortcut. The lookup and read-aloud shortcuts must differ.
