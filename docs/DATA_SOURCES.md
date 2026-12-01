# Data sources and third-party licences

DIO's own source code is MIT-licensed ([LICENSE](../LICENSE)). Everything below is third-party material with its own terms, which apply to anyone redistributing DIO.

## Bundled data

Counts were queried from the shipped SQLite files.

| File | Contents | Source | Licence |
|---|---|---|---|
| `english.sqlite3` | 152,459 headwords, 212,659 senses | [Open English WordNet](https://github.com/globalwordnet/english-wordnet) via the [CloudBytes Academy](https://github.com/CloudBytes-Academy/English-Dictionary-Open-Source) v2 export | CC BY 4.0 plus the WordNet 3.1 licence ([details](../src-tauri/resources/DICTIONARY-LICENSE.md)) |
| `acronyms.sqlite3` | 32,906 meanings for 16,637 acronyms, initialisms and abbreviations | English Wiktionary via [Wiktextract/Kaikki](https://kaikki.org/dictionary/) | CC BY-SA 4.0 ([details](../src-tauri/resources/ACRONYM-LICENSE.md)) |
| `pronunciations.sqlite3`, table `wiktionary` | 150,454 IPA transcriptions for 94,177 headwords | English Wiktionary via Wiktextract/Kaikki | CC BY-SA 4.0 ([details](../src-tauri/resources/PRONUNCIATION-LICENSE.md)) |
| `pronunciations.sqlite3`, table `cmudict` | 135,166 ARPABET entries | [CMU Pronouncing Dictionary](https://github.com/cmusphinx/cmudict) | BSD-style, notice retained ([details](../src-tauri/resources/PRONUNCIATION-LICENSE.md)) |
| `onnxruntime.dll` | ONNX Runtime 1.31.1 (CPU) | Microsoft | MIT ([licence](../src-tauri/resources/ONNXRUNTIME-LICENSE.txt), [third-party notices](../src-tauri/resources/ONNXRUNTIME-THIRD-PARTY-NOTICES.txt)) |

Every licence file in `src-tauri/resources/` ships with the installer. The dictionary and pronunciation files also record the exact source revision, its SHA-256 hash and how the data was built. The scripts are listed in [Development](DEVELOPMENT.md#bundled-data).

**Obligations:** keep the attribution files with any redistribution. The CC BY-SA 4.0 data (acronyms and Wiktionary IPA) must stay under CC BY-SA 4.0 if you modify and share it. DIO's MIT licence doesn't change that.

## Downloaded or fetched at runtime

| Material | Source | Licence |
|---|---|---|
| Kokoro-82M voice model (optional, downloaded on request) | [onnx-community/Kokoro-82M-v1.0-ONNX](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX), pinned commit | Apache 2.0 ([details](../src-tauri/resources/SPEECH-LICENSE.md)) |
| Online definitions | [Simple English Wiktionary](https://simple.wiktionary.org/) | CC BY-SA, credited in the popup |
| Online definitions, IPA and recordings | [Free Dictionary API](https://dictionaryapi.dev/) | Per entry, credited in the popup |

DIO shows each entry's source and licence in the expanded popup.

## Code dependencies

| Area | Licences |
|---|---|
| Rust crates (`cargo metadata`, 589 packages across all platforms) | Mostly MIT and/or Apache 2.0. Also Unicode-3.0, BSD-3-Clause, Zlib, Unlicense, and `misaki-rs`'s tokenizer `language-tokenizer` (WTFPL) |
| MPL-2.0 crates in the Windows build | `cssparser`, `selectors`, `dtoa-short`, `option-ext` (unmodified; their source is available from crates.io, which is all MPL-2.0 requires here) |
| npm runtime packages (`pnpm licenses list --prod`) | React and `@tauri-apps/api`: MIT or Apache 2.0. Inter and Source Serif 4 fonts: SIL OFL 1.1 |

The voice uses misaki-rs (Apache 2.0, a port of hexgrad/misaki) without eSpeak NG, so no GPL component is involved.

## Related research

`research/dictionary-benchmark/` holds a reproducible definition-quality study of a fixed, deliberately difficult 500-term set. Offline, the bundled data returned a non-empty entry for 388 of 500 terms. That number describes this challenge set only, not English vocabulary in general; see its `BENCHMARK_METHODOLOGY.md` and `audit_notes.md`.
