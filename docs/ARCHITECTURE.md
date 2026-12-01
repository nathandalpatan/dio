# Architecture

DIO is a Tauri 2 app: a Rust backend (`src-tauri/src/`) that talks to Windows, and a React + TypeScript frontend (`src/main.tsx`) that renders the popup and Settings in WebView2. This page follows a lookup from the shortcut to the speaker.

| Module | Responsibility |
|---|---|
| `main.rs` | App setup, tray, shortcuts, lookup pipeline (`activate`, `resolve`), popup state, Tauri commands |
| `native.rs` | UI Automation selection reader, `capture.log`, low-level mouse/Escape hooks |
| `clipboard.rs` | Clipboard fallback: backup, copy keystroke, read, restore |
| `dictionary.rs` | Online providers (Simple English Wiktionary, Free Dictionary API) and recordings |
| `local_dictionary.rs` | Bundled SQLite dictionary and acronym index |
| `storage.rs` | Local cache, saved words and `settings.json` |
| `pronunciation.rs` | IPA resolution from entries, Wiktionary, CMUdict and the voice lexicon |
| `tts/` | Kokoro speech: model download and verification, phonemes, ONNX inference |
| `updates.rs` | Update scheduler and state machine around the Tauri updater |
| `popup.rs`, `toast.rs`, `settings.rs`, `install_prefs.rs` | Popup placement, notifications, settings changes, installer preference |

## 1. Capturing the selection

The lookup shortcut (default <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>D</kbd>, or a middle click when enabled) starts `activate` in `main.rs`, which asks `SelectionReader::read` (`native.rs`) for the selection in the foreground window. Only one capture runs at a time.

```mermaid
%%{init: {"theme": "base", "flowchart": {"wrappingWidth": 320, "padding": 18, "nodeSpacing": 40, "rankSpacing": 46}, "themeVariables": {"fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "14px", "primaryColor": "#FAF9F6", "primaryTextColor": "#141619", "primaryBorderColor": "#002147", "lineColor": "#6B6F76", "edgeLabelBackground": "#FAF9F6", "tertiaryColor": "#F0EEE9"}}}%%
flowchart TD
    start("Shortcut or middle click") --> uia("UI Automation reads the selection<br>from the focused element (1.2 s limit)")
    uia -->|"#nbsp;#nbsp;selection found#nbsp;#nbsp;"| done("Selected text + its screen bounds")
    uia -->|"#nbsp;#nbsp;password field#nbsp;#nbsp;"| refuse("Refused, nothing copied")
    uia -->|"#nbsp;#nbsp;terminal with no selection#nbsp;#nbsp;"| pointer("Word under the mouse pointer")
    pointer -->|"#nbsp;#nbsp;found#nbsp;#nbsp;"| done
    uia -->|"#nbsp;#nbsp;anything else#nbsp;#nbsp;"| fallback("Window type")
    pointer -->|"#nbsp;#nbsp;not found#nbsp;#nbsp;"| fallback
    fallback -->|"#nbsp;#nbsp;classic console#nbsp;#nbsp;"| refuse2("Refused: its clipboard owner can't be verified")
    fallback -->|"#nbsp;#nbsp;Windows Terminal#nbsp;#nbsp;"| insert("Clipboard fallback with Ctrl+Insert")
    fallback -->|"#nbsp;#nbsp;other apps#nbsp;#nbsp;"| ctrlc("Clipboard fallback with Ctrl+C")
    insert --> done
    ctrlc --> done
    classDef default fill:#FAF9F6,stroke:#002147,stroke-width:1px,color:#141619
    classDef decision fill:#002147,stroke:#002147,color:#FFFFFF
    classDef result fill:#DCE6F2,stroke:#002147,stroke-width:2px,color:#002147
    classDef refused fill:#FAF9F6,stroke:#B3261E,stroke-dasharray:4,color:#B3261E
    class fallback decision
    class done result
    class refuse,refuse2 refused
```

**UI Automation** is tried first because it reads the selection without side effects and returns its bounds, which anchor the popup beside the word. It walks up from the focused element to the first one with a `TextPattern`, on its own COM thread with a 1.2 s timeout.

**The clipboard fallback** (`clipboard::capture`) exists because many apps don't expose their selection to accessibility. To avoid damaging the user's clipboard it:

1. snapshots every clipboard format first, and refuses to continue when one can't be restored safely (GDI handles, private formats, more than 64 formats or 32 MB),
2. waits for the shortcut's modifier keys to be released, then sends the copy keystroke,
3. waits up to 1 s for the app to add text, accepting only a change made by the selected app's process,
4. restores the snapshot unless something else has changed the clipboard since.

Opening the clipboard is retried for up to 250 ms, since clipboard listeners briefly hold it after every change. If restoring fails, the captured text is still used and the problem is logged.

**Terminals** get <kbd>Ctrl</kbd>+<kbd>Insert</kbd>, which copies without sending an interrupt to the running program. Apps that handle the mouse themselves (Claude Code, for example) leave Windows Terminal without a selection; for lookups DIO then uses the word under the pointer, so double-click a word and leave the pointer on it. Read-aloud still needs a real selection (hold <kbd>Shift</kbd> while selecting).

Every failed capture appends a line to `capture.log` (see [Privacy](PRIVACY.md)) and the popup shows a message that says what to do next.

## 2. Resolving a word

`resolve` in `main.rs` decides what to show, and never lets the network delay the first definition:

```mermaid
%%{init: {"theme": "base", "flowchart": {"wrappingWidth": 320, "padding": 18, "nodeSpacing": 40, "rankSpacing": 46}, "themeVariables": {"fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "14px", "primaryColor": "#FAF9F6", "primaryTextColor": "#141619", "primaryBorderColor": "#002147", "lineColor": "#6B6F76", "edgeLabelBackground": "#FAF9F6", "tertiaryColor": "#F0EEE9"}}}%%
flowchart TD
    w("Word") --> special("Name, DIO itself,<br>or an ALL-CAPS acronym?")
    special -->|"#nbsp;#nbsp;yes#nbsp;#nbsp;"| bundledSpecial("Bundled entry (final)")
    special -->|"#nbsp;#nbsp;no#nbsp;#nbsp;"| cache("Cached entry<br>under 30 days old?")
    cache -->|"#nbsp;#nbsp;yes#nbsp;#nbsp;"| cached("Cached entry (final)")
    cache -->|"#nbsp;#nbsp;no#nbsp;#nbsp;"| interim("Show the stale cached entry,<br>or else the bundled dictionary entry")
    interim --> online("Online lookup: Simple English Wiktionary<br>and Free Dictionary API in parallel<br>(5 s connect, 10 s total)")
    online -->|"#nbsp;#nbsp;success#nbsp;#nbsp;"| replace("Replace the popup, update the cache")
    online -->|"#nbsp;#nbsp;failure#nbsp;#nbsp;"| keep("Keep the interim entry,<br>or show an error if there was none")
    classDef default fill:#FAF9F6,stroke:#002147,stroke-width:1px,color:#141619
    classDef decision fill:#002147,stroke:#002147,color:#FFFFFF
    classDef result fill:#DCE6F2,stroke:#002147,stroke-width:2px,color:#002147
    classDef refused fill:#FAF9F6,stroke:#B3261E,stroke-dasharray:4,color:#B3261E
    class special,cache decision
    class bundledSpecial,cached,replace result
```

When both providers answer, the Simple English definition leads the compact view and the Free Dictionary API's fuller meanings follow under **Expand**. DIO is therefore *offline-capable* rather than offline-first: it prefers the online sources whenever they answer.

The bundled dictionary (`english.sqlite3`) tries a few inflection rules (`-ies`, `-es`, `-s`) and also checks the acronym index (`acronyms.sqlite3`).

## 3. Pronunciation

IPA is resolved after the definition is shown, in this order (`pronunciation.rs`):

1. IPA from the Free Dictionary API entry
2. Bundled Wiktionary transcriptions labelled US or UK
3. Bundled CMUdict entries, converted to American IPA
4. Kokoro's own lexicon, shown with **≈** because it isn't a dictionary transcription

Accents are only labelled when the source labels them. A word found in none of these gets no IPA rather than a guess.

**Which sound plays:** when the Kokoro voice is installed and enabled, the speaker speaks the word with a voice matching your accent setting. Otherwise it plays the Free Dictionary API's recording, preferring your accent (`pronounce` in `src/main.tsx`).

## 4. Speech

```mermaid
%%{init: {"theme": "base", "flowchart": {"wrappingWidth": 320, "padding": 18, "nodeSpacing": 40, "rankSpacing": 46}, "themeVariables": {"fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "14px", "primaryColor": "#FAF9F6", "primaryTextColor": "#141619", "primaryBorderColor": "#002147", "lineColor": "#6B6F76", "edgeLabelBackground": "#FAF9F6", "tertiaryColor": "#F0EEE9"}}}%%
flowchart LR
    text("Text") --> g2p("misaki-rs phonemes")
    g2p -->|"#nbsp;#nbsp;unknown word#nbsp;#nbsp;"| cmu("CMUdict")
    cmu -->|"#nbsp;#nbsp;still unknown#nbsp;#nbsp;"| spell("Letter names")
    g2p --> onnx("Kokoro-82M (quantized ONNX)<br>ONNX Runtime, CPU")
    cmu --> onnx
    spell --> onnx
    onnx --> rodio("rodio playback")
    classDef default fill:#FAF9F6,stroke:#002147,stroke-width:1px,color:#141619
    classDef decision fill:#002147,stroke:#002147,color:#FFFFFF
    classDef result fill:#DCE6F2,stroke:#002147,stroke-width:2px,color:#002147
    classDef refused fill:#FAF9F6,stroke:#B3261E,stroke-dasharray:4,color:#B3261E
    class rodio result
```

Speech runs in-process: no Python, no server and no extra process. The model (about 95 MB) is downloaded only when you choose **Install voice**, from a pinned Hugging Face commit, and each file is checked against a SHA-256 hash compiled into DIO (`tts/model_store.rs`). A damaged file is detected and removed. Read-aloud (<kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>R</kbd>) uses the same capture path with a configurable limit (2,000 characters by default) and refuses longer selections rather than cutting them off.

## 5. Updates

`updates.rs` runs a scheduler around the Tauri updater in one of three modes:

| Mode | Behaviour |
|---|---|
| Automatic (default) | Checks two minutes after launch and then daily, downloads, and installs only when DIO is idle: no popup, no speech, no capture, and 10 minutes without keyboard or mouse input |
| Notify | Checks daily and shows a Windows notification |
| Manual | Never checks unless you click **Check for updates** |

Every download must match the minisign public key in `tauri.conf.json` (`requireSignedVersion`). The installer updates in place, so settings, saved words and the voice model are kept. Release and signing details are in [Releasing](RELEASING.md).
