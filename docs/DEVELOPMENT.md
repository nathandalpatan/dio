# Development

## Prerequisites

Windows with Rust (MSVC toolchain), Node.js, pnpm, Microsoft C++ Build Tools and WebView2. See the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/).

## Run and build

```bash
pnpm install
pnpm tauri dev        # debug build with a console showing backend logs
pnpm tauri build      # installer in src-tauri/target/release/bundle/nsis/
```

## Project layout

| Path | Contents |
|---|---|
| `src/` | React + TypeScript popup and Settings (`main.tsx`, `style.css`) |
| `src-tauri/src/` | Rust backend; module map in [Architecture](ARCHITECTURE.md) |
| `src-tauri/resources/` | Bundled SQLite data, ONNX Runtime and their licences |
| `src-tauri/installer/` | NSIS template with DIO's changes (see [Releasing](RELEASING.md)) |
| `site/` | Download page and changelog (`pnpm site:dev`, `pnpm site:build`) |
| `tools/` | Data build scripts and the changelog checker |
| `scripts/` | Demo capture automation |
| `research/` | Dictionary quality benchmark (not shipped) |
| `prototypes/` | Design explorations (not shipped) |

## Tests

```bash
pnpm test
pnpm build

cd src-tauri
cargo test
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test --release -- --ignored   # also downloads the real voice model and synthesises on the CPU
```

Two ignored tests use the real desktop and are best run on their own:

- `probe_selection`: checks whether DIO can read a selection in any app ([Troubleshooting](TROUBLESHOOTING.md#testing-a-specific-app)).
- `waits_for_a_busy_clipboard`: holds the real clipboard open for 100 ms and checks that DIO waits for it.

## Bundled data

- `english.sqlite3`: `python tools/build_local_dictionary.py <CloudBytes v2 JSONL> <out.sqlite3>`
- `acronyms.sqlite3`: `python tools/build_acronym_dictionary.py` with the five source files it lists
- `pronunciations.sqlite3`: `python tools/build_pronunciation_dictionary.py <kaikki-English.jsonl.gz> <cmudict.dict> <out.sqlite3>`
- `onnxruntime.dll` (ONNX Runtime 1.31.1, CPU): `python tools/fetch_onnxruntime.py src-tauri/resources`

Every script checks pinned SHA-256 hashes of its inputs. Sources and licences are in [Data sources](DATA_SOURCES.md).

## README screenshots and demo

`scripts/capture_demo.py` regenerates the README's demo assets in `docs/assets/` by driving the real app with sample text in a controlled Microsoft Edge window.

```powershell
python -m pip install -r scripts/requirements-capture.txt
$env:CARGO_TARGET_DIR = "src-tauri/target/capture"
pnpm tauri build --no-bundle --config scripts/demo/capture.conf.json
python scripts/capture_demo.py --check   # preflight only
python scripts/capture_demo.py --wait 30 # waits up to 30 min for an idle desktop, then captures
```

It writes `docs/assets/demo.gif` (about 9 s, 800 px wide), `popup-light.png` and `saved-words.png`. Look at all three before committing them.

What keeps it safe:

- **Isolated data:** the capture build uses the identifier `app.dio.capture`, so its settings, database, WebView2 data, single-instance lock and registry key are separate from an installed DIO, which keeps running. Its shortcuts (<kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Shift</kbd>+<kbd>F9</kbd>/<kbd>F10</kbd>) differ, so the installed copy is never triggered. The voice model is copied in, read-only.
- **Reproducible:** online dictionaries are blocked through an unreachable proxy, so every entry comes from the bundled dictionary.
- **Verified:** for each lookup it checks that UI Automation exposes the selection, that the clipboard is untouched and `capture.log` stays empty, and that the popup shows the requested word with no error. The recorder pauses during these checks, so the GIF shows only the interaction itself.
- **Preflight:** it refuses to start unless the desktop has been idle for 20 seconds with no full-screen app in front, and before every click or key press it checks that one of its own windows is in front.
- **Cleanup:** it removes only processes, folders and the registry key it created. `--cleanup` clears leftovers from an interrupted run.

Don't touch the mouse or keyboard during the run (about two minutes). Moving the pointer into a screen corner aborts it.
