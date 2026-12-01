<p align="center">
  <img src="site/assets/icon.png" width="88" alt="DIO">
</p>

<h1 align="center">DIO</h1>

<p align="center"><em>A dictionary wherever you work.</em></p>

<p align="center">
  Highlight a word. Press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>D</kbd>. Understand it without leaving your application.
</p>

<p align="center">
  <a href="https://github.com/nathandalpatan/dio/actions/workflows/ci.yml"><img src="https://github.com/nathandalpatan/dio/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/nathandalpatan/dio/releases/latest"><img src="https://img.shields.io/github/v/release/nathandalpatan/dio" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence"></a>
</p>

<p align="center">
  <a href="https://github.com/nathandalpatan/dio/releases/latest/download/DIO-setup.exe"><strong>Download for Windows</strong></a> ·
  <a href="https://nathandalpatan.github.io/dio/">Website</a> ·
  <a href="https://github.com/nathandalpatan/dio/releases">Releases</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <img src="docs/assets/demo.gif" width="800" alt="Double-clicking 'serendipity' in a text window, pressing the shortcut, and DIO's popup showing the definition, expanding to IPA and sources, then reading it aloud">
</p>

## Why DIO?

Looking a word up usually means switching to a browser, typing it again and losing your place. DIO is a small Windows tray app that reads the word you have already highlighted, in the app you are already using, and shows its meaning in a popup beside it. Its bundled dictionary keeps working offline, and its voice runs on your own computer.

## Features

- **System-wide lookups:** works in browsers, editors, PDF readers and Windows Terminal through Windows accessibility, with a careful clipboard fallback for apps that don't expose their text.
- **Offline dictionary:** 152,000+ English headwords and 32,000+ acronym meanings ship with the app.
- **Rich entries:** US and UK IPA, examples, synonyms grouped by meaning, and word origins when a source has them. Click any word in an entry to look it up.
- **Local speech:** the optional [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) voice pronounces words, reads entries, and reads any selection aloud with <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>R</kbd>.
- **Personal vocabulary:** save words, search them later, and step back and forward through lookups.
- **Privacy-conscious:** settings, history and saved words stay on your computer, your clipboard is restored after a fallback copy, and only the word you look up is sent to the online dictionaries.

Shortcuts, middle-click activation, theme, text size and update preferences (automatic, notify or manual) are all in Settings.

## Getting started

1. Download [`DIO-setup.exe`](https://github.com/nathandalpatan/dio/releases/latest/download/DIO-setup.exe) and run it. The installer isn't Authenticode-signed yet, so if SmartScreen warns you, choose **More info → Run anyway**.
2. Highlight a word in any app and press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>D</kbd>.
3. Choose **Expand** for every meaning, or the speaker to hear it. <kbd>Esc</kbd> or a click outside closes the popup.
4. For speech, open **Settings → Pronunciation → Install voice** (a one-time download of about 95 MB).

DIO lives in the system tray. Right-click its icon for Settings, Stop reading or Quit.

| Light theme | Saved words |
|---|---|
| <img src="docs/assets/popup-light.png" width="380" alt="DIO's popup in the light theme showing 'luminous' with IPA, an example and synonyms"> | <img src="docs/assets/saved-words.png" width="420" alt="DIO Settings listing six saved words"> |

<sub>Captured from the real app by <code>scripts/capture_demo.py</code>, using the bundled offline dictionary.</sub>

## How it works

```mermaid
%%{init: {"theme": "base", "flowchart": {"wrappingWidth": 320, "padding": 18, "nodeSpacing": 40, "rankSpacing": 46}, "themeVariables": {"fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "14px", "primaryColor": "#FAF9F6", "primaryTextColor": "#141619", "primaryBorderColor": "#002147", "lineColor": "#6B6F76", "edgeLabelBackground": "#FAF9F6", "tertiaryColor": "#F0EEE9"}}}%%
flowchart TD
    key("Shortcut pressed") --> uia("UI Automation:<br>selection exposed?")
    uia -->|"#nbsp;#nbsp;yes#nbsp;#nbsp;"| word("Selected word")
    uia -->|"#nbsp;#nbsp;no#nbsp;#nbsp;"| clip("Clipboard fallback:<br>back up, copy, restore")
    clip --> word
    word --> local("Name, acronym<br>or fresh cache?")
    local -->|"#nbsp;#nbsp;yes#nbsp;#nbsp;"| show("Popup")
    local -->|"#nbsp;#nbsp;no#nbsp;#nbsp;"| early("Show cached or<br>bundled entry") --> show
    early --> online("Simple English Wiktionary<br>+ Free Dictionary API<br>(in parallel)")
    online -->|"#nbsp;#nbsp;found#nbsp;#nbsp;"| show
    classDef default fill:#FAF9F6,stroke:#002147,stroke-width:1px,color:#141619
    classDef decision fill:#002147,stroke:#002147,color:#FFFFFF
    classDef result fill:#DCE6F2,stroke:#002147,stroke-width:2px,color:#002147
    classDef refused fill:#FAF9F6,stroke:#B3261E,stroke-dasharray:4,color:#B3261E
    class uia,local decision
    class show result
```

Selection capture tries one method at a time; the two online dictionaries are queried at the same time, and their answer replaces the offline entry when it arrives. Pronunciation and speech run after the definition appears, so they never delay it. Details, including terminal handling and the speech pipeline, are in [Architecture](docs/ARCHITECTURE.md).

**Built with** Rust and [Tauri 2](https://tauri.app/) (native Windows integration via the `windows` crate), a React 19 + TypeScript frontend, SQLite for the bundled data, and ONNX Runtime on the CPU for speech. Updates are downloaded from GitHub Releases and installed only if their signature matches DIO's update key.

## Privacy and security

- Looking up a word sends that word to [Simple English Wiktionary](https://simple.wiktionary.org/) and the [Free Dictionary API](https://dictionaryapi.dev/), unless a fresh cached or built-in entry answers first. Text you read aloud never leaves your computer.
- The voice model is downloaded only when you ask, from a pinned Hugging Face commit, and every file is checked against a SHA-256 hash built into DIO.
- Updates are checked at most once a day (never, in manual mode) and verified against DIO's minisign key before installing.
- Failed captures are noted in a local `capture.log` (app name and error, never the selected text).

See [Privacy](docs/PRIVACY.md) for every network request and stored file.

## Platform support and limitations

| | Status |
|---|---|
| Windows 11 x64 | Tested |
| Windows 10 x64 (with WebView2) | Expected to work, not tested |
| Windows on ARM, macOS, Linux | No builds |

DIO is English-only. Lookups take a continuous selection of up to 128 characters. Apps running as administrator, games, remote-desktop windows and the classic console window can't be read; see [Troubleshooting](docs/TROUBLESHOOTING.md).

## Development

```bash
git clone https://github.com/nathandalpatan/dio.git
cd dio
pnpm install
pnpm tauri dev
```

Requires Rust (MSVC), Node.js, pnpm and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/). Building, testing and project layout are in [Development](docs/DEVELOPMENT.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md): capture, lookup, caching, pronunciation and speech
- [Development](docs/DEVELOPMENT.md): setup, builds, tests and demo captures
- [Releasing](docs/RELEASING.md): versions, CI, signing and the website
- [Privacy](docs/PRIVACY.md): network requests and local data
- [Troubleshooting](docs/TROUBLESHOOTING.md): capture problems and their fixes
- [Data sources](docs/DATA_SOURCES.md): dictionaries, licences and attribution

## Licence

DIO's source code is released under the [MIT licence](LICENSE). The bundled dictionaries, pronunciation data, ONNX Runtime and the optional Kokoro voice keep their own licences (CC BY 4.0, CC BY-SA 4.0, BSD-style, MIT and Apache 2.0). See [Data sources](docs/DATA_SOURCES.md) for attribution and obligations.
