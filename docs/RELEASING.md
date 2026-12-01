# Releasing

## Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request to `main`. It checks that the version files agree with `CHANGELOG.md`, then runs the frontend and Rust tests. It never publishes anything.

## Cutting a release

1. Set the same version in `package.json`, `src-tauri/Cargo.toml` and `src-tauri/tauri.conf.json`.
2. Add a `CHANGELOG.md` entry headed `## [X.Y.Z] - YYYY-MM-DD` with a `Summary:` line. This one entry becomes the GitHub release notes, the notes DIO shows when it updates, and the website's changelog.
3. Run `node tools/changelog.mjs check X.Y.Z --release`, merge to `main`, then tag and push:

```bash
git tag vX.Y.Z
git push origin vX.Y.Z
```

`.github/workflows/release.yml` checks the tag, versions and changelog, runs the tests, then builds, signs and publishes the installer, its signature, `latest.json` for the updater, and a `DIO-setup.exe` copy for the website. A tag with a suffix such as `vX.Y.Z-rc.1` publishes a prerelease, which installed copies and the website ignore.

## Update signing

Updates are signed with a minisign key; this is separate from Windows Authenticode, which DIO's installer doesn't have yet. One-time setup:

```bash
pnpm tauri signer generate -w ~/.tauri/dio.key
```

Put the public key in `plugins.updater.pubkey` in `src-tauri/tauri.conf.json`. Create a `release` environment in the repository settings with yourself as a required reviewer, and add the private key and its password there as `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`. Keep a backup of the key: without it, installed copies can't be updated.

## Installer template

The installer's update-preference page lives in `src-tauri/installer/installer.nsi`, a copy of Tauri's NSIS template with DIO's changes marked `; DIO:`. Re-apply them to the new upstream template when upgrading the Tauri CLI.

## Website

The download page in `site/` renders the design from `prototypes/design/`, and `site/changelog/` renders `CHANGELOG.md`. `pnpm site:build` builds it. `.github/workflows/pages.yml` publishes it to GitHub Pages when the site, the design, the changelog or its parser change on `main`.
