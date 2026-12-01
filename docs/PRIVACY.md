# Privacy

DIO has no account, no analytics and no telemetry. This page lists everything it sends and stores, taken from the source code.

## Network requests

| Request | When | What is sent |
|---|---|---|
| `simple.wiktionary.org` and `api.dictionaryapi.dev` | A lookup that isn't a name, an acronym or a cache entry under 30 days old | The word, in the URL |
| Free Dictionary API audio URLs | You press the speaker while the Kokoro voice is unavailable | Nothing beyond the request for that recording |
| `huggingface.co` (pinned commit) | Only after you choose **Install voice** | Nothing beyond the file requests |
| `github.com/nathandalpatan/dio/releases/latest/download/latest.json`, then the installer | Automatic or notify mode: two minutes after launch and at most once a day. Manual mode: only when you click **Check for updates** | Nothing beyond the requests |

Text you **read aloud** is synthesised on your computer, kept in memory only while it plays, and never sent anywhere. Selected text is only sent when you look it up, and then only the word or expression itself.

## Stored on your computer

All under `%APPDATA%\app.dio.dictionary\` unless noted:

| File | Contents | Retention |
|---|---|---|
| `settings.json` | Your preferences | Until changed |
| `dio.sqlite3` | Cached online entries, and your saved words with the date saved | Cache: the 1,000 most recently used words, refreshed after 30 days, cleared by **Settings → Data → Clear dictionary cache**. Saved words: until you remove them |
| `update.json` | Last update check and pending-update state | Overwritten on each check |
| `kokoro\` | The voice model, if installed | Until you choose **Remove voice** |
| `capture.log` | Failed text captures only (below) | Newest 200 lines |
| `%LOCALAPPDATA%\app.dio.dictionary\` | WebView2 data for DIO's windows | Until uninstall |
| `HKCU\Software\app.dio.dictionary` | Your update preference, shared with the installer | Until uninstall |

The program itself installs to `%LOCALAPPDATA%\DIO`. Uninstalling with **Delete the application data** ticked removes both data folders and the registry key.

### `capture.log`

When a capture fails, DIO appends one line: a Unix timestamp, the app's process and window class (for example `discord.exe (Chrome_WidgetWin_1)`), and the error from each capture method. If a capture succeeds but the clipboard can't be restored, that is logged too. It **never contains the selected text or clipboard contents**. Each write keeps only the newest 200 lines, the file is never sent anywhere, and you can delete it at any time. It exists because release builds have no console, so without it a failure leaves no trace (`native.rs`).

## Clipboard

DIO only touches the clipboard when UI Automation can't read the selection (see [Architecture](ARCHITECTURE.md#1-capturing-the-selection)). Before copying, it backs up every clipboard format, and it won't copy at all if a format can't be restored safely: GDI handles, private formats, more than 64 formats or more than 32 MB. After reading the copied text it restores the backup, unless another app has changed the clipboard since, in which case the newer content is left alone.

Known gaps: if restoring fails after a successful copy (for example because another app keeps the clipboard open), the copied text stays on the clipboard and the failure is logged. Clipboard history (<kbd>Win</kbd>+<kbd>V</kbd>), when enabled, may record the temporary copy.

## Speech model integrity

Each model file has a size and SHA-256 hash compiled into DIO. Files are verified after download and again before use, and a mismatch removes the file.

## Updates

Update packages are signed with DIO's minisign key, and the updater refuses any package whose signature doesn't match the public key built into the app. Separately, the installer `.exe` is **not Authenticode-signed**, which is why Windows SmartScreen may warn on first install.
