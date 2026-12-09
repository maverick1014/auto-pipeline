---
name: store-release-play
description: Build a signed Flutter Android App Bundle, check it, upload it to Google Play Console through the browser (internal track first), then promote it to production. Use when an Android build must reach a Play track. Every app value is a store_* repo fact in agent_repo.conf. Run --dry-run first (PLAY_PUBLISH=0 is not a dry run: it uploads).
---
# /store-release-play — an AAB into Play, with no hands

`${CLAUDE_PLUGIN_ROOT}/bin/store-play-release.sh` is the script; `${CLAUDE_PLUGIN_ROOT}/bin/store-check-16kb.py` is the 16 KB gate. This skill says when, who presses what, and what goes wrong. It moves an artefact that has already earned its release; whether to ship is the owner's call.

## 0. Repo facts (the app repo's private `agent_repo.conf`, never this plugin)

A missing fact stops the script with one line that names it. Each is a `store_x = value` line; the file is committed in the app repo, which is private.

- `store_app_dir`: the Flutter app folder, default `.`.
- `store_build_args`: extra build flags, such as `--dart-define=KEY=value`.
- `store_android_package`: the application id. The script warns when the bundle's manifest does not name it.
- `store_play_dev_id`, `store_play_app_id`: the two ids in every Play Console URL.
- `store_play_account`: the Google account for `?authuser=`. Chrome is paired to one Google profile; the account is chosen by the URL, so never switch Chrome profiles.
- `store_play_notes_langs`: the listing's release-notes languages, default `en-US`. Play refuses a language the store listing lacks; the script drops other blocks.
- `store_keystore_where`: free text, where the keystore and `key.properties` come from. Never the secret itself.
- `store_demo_check`: optional, a command whose exit 0 means the store reviewer's demo entry is ready. Empty = no check.
- `store_symbols_dir`: default `crash-symbols`.

## 1. Who presses what

- The agent alone publishes only the INTERNAL track ("Save and publish"). It reaches a named tester list and the next upload supersedes it.
- The owner's verified word, every time: alpha, beta and production (open testing is public). That covers the production final Publish after approval, and the script refuses any upload to those tracks unless `PLAY_OWNER_OK=1`, set only after he said it; `PLAY_PUBLISH=0` does not lift it (staging still uploads), only `--dry-run` opens nothing. Also any write to a production database (the owner runs it himself, with `!` in the session). Approval for one release is not approval for the next, nor for another track.
- The agent never creates a store API key or a service account: that is an owner account-settings action.

## 2. Before you build

- Build from a clean git worktree at a named commit. Say which commit you shipped.
- Signing files are never committed and never printed: a `*.keystore` in the repo root and `<app>/android/key.properties`, both git-ignored. `key.properties` holds `storeFile` (a FULL path: a relative one is resolved from `android/app/`), `storePassword`, `keyAlias`, `keyPassword`; see `key.properties.example` beside this file. A fresh worktree has neither: copy `key.properties` in first (read `store_keystore_where`). A stale `storeFile` path fails `:app:validateSigningRelease`. Losing the keystore means no more updates to the app.
- Version: `pubspec.yaml` `version: X.Y.Z+N`. N goes up on EVERY upload and is burned on that store for good, even if the upload is discarded. A split APK's versionCode is `1000*abi_index + N` (armeabi-v7a `1000+N`, arm64 `2000+N`); the AAB's is `N`.
- Does N beat what Play already has on that track?
- Ask the owner which track. Default `internal`: a real device pass makes a build verified, not a green upload.

## 3. Build and check

From `store_app_dir`:

```sh
flutter build appbundle --release <store_build_args> --obfuscate --split-debug-info=build/symbols
# test APKs, with their own symbols folder so the AAB's are not overwritten:
flutter build apk --release --split-per-abi <store_build_args> --obfuscate --split-debug-info=build/symbols-apk
python3 "${CLAUDE_PLUGIN_ROOT}/bin/store-check-16kb.py" build/app/outputs/bundle/release/app-release.aab
```

The 16 KB check is Play's page-size gate: exit 1 names every 64-bit `.so` below 16384. No new `.so` may enter unaligned.

Crash symbols are committed per version under `store_symbols_dir/<v>+<b>/`: `mapping.txt.gz`, `symbols-<b>.tgz`, `symbols-ios-<b>.tgz` when there is an iOS build, `BUILD_SHA.txt` (write it BEFORE the commit: it names the build's source). Take the mapping from the AAB itself, because a later APK build overwrites `build/app/outputs/mapping`:

```sh
unzip -p app-release.aab BUNDLE-METADATA/com.android.tools.build.obfuscation/proguard.map | gzip -9 -n > <dir>/mapping.txt.gz
```

Play needs no mapping upload; the bundle carries it. Check the version's bundle explorer lists the ReTrace mapping file.

Release notes: only the listing languages, in `<xx-XX>` tags, kept beside the artefact as `releases/<v>+<b>/play-notes.txt`.

## 4. Upload

```sh
${CLAUDE_PLUGIN_ROOT}/bin/store-play-release.sh --dry-run <aab> internal <notes>   # the run that opens nothing: prints the Play URL and the notes languages
PLAY_PUBLISH=0 ${CLAUDE_PLUGIN_ROOT}/bin/store-play-release.sh <aab> internal <notes>   # uploads the bundle and stages it; burns the build number
${CLAUDE_PLUGIN_ROOT}/bin/store-play-release.sh <aab> internal <notes>                   # stage and publish
PLAY_RESUME=1 ${CLAUDE_PLUGIN_ROOT}/bin/store-play-release.sh <aab> internal <notes>    # continue on the open Prepare page
```

Tracks: `internal` -> `tracks/internal-testing`, `alpha` -> `tracks/closed-testing`, `beta` -> `tracks/open-testing`, `production` -> `tracks/production`. `--dry-run` first on any path not driven before: it is the only run that opens nothing. `PLAY_PUBLISH=0` is not a dry run: it uploads the bundle, so that build number is burned on Play. alpha, beta and production are refused without `PLAY_OWNER_OK=1`, even with `PLAY_PUBLISH=0` (the owner's word, each time). An unknown flag, a missing notes file, or notes with no listing-language block stops the script before anything opens. Before the upload and again before any Save, `bin/store-check-track.py` reads the window tree and passes only when a heading line (for example `heading Create internal testing release`) names the asked track, or, with no track named in any heading, when the address bar's `tracks/<id>` path does. The menu is never read, since it lists every track. It refuses when a heading names another track, and it fails closed: no heading and no path, or an unreadable tree, also stops the run. The managed-publishing Save is refused unless the track is production. With managed publishing ON, an approved alpha or beta run stops at the managed Save; finish those tracks by hand in the console, with the owner's word.

Success is the track page reading "Available to ..." together with the release name (set `PLAY_RELEASE_NAME` and the script requires both) and time, not the click returning. Quote that line back. Did not see it: say so.

Warnings on the review page are printed; ERRORS stop the script. Two warnings are standing and non-blocking: devices dropped against the previous release, and a missing deobfuscation file on a release that predates the mapping.

## 5. Production

Keep managed publishing ON for production (an owner setting); it is the last guard. The review page ends in Save, then "Go to Publishing overview", then "Submit N change(s) for review". Submit right away; do not wait for the "Running quick checks" to end, the button is already clickable. The final Publish after approval is the owner's word.

Production reuses the bundle already on Play: promote the internal release, or pick it with "Add from library". Never upload the same bundle again for production.

The Play production promote from internal carries only the first language's notes: re-enter every language and check "Release notes provided for <n> language". Release notes are capped at 500 characters per language: count before pasting.

Before a store review, when `store_demo_check` is set, run it: it must exit 0. A missing demo entry means a certain rejection. The rows behind it need the owner's word.

## 6. Machines

The scripts drive native windows with `orca computer`. Ask `${CLAUDE_PLUGIN_ROOT}/bin/agent-runtime.sh kind` first: `orca` means the driver is there; `plain` or `cloud` has no `orca computer` here, so run only the dry-run and the build, and tell the owner the upload needs a laptop session with Orca.

The Android build may run on the connected machine or on the laptop. The upload runs on the laptop (Chrome signed in to Play Console, the Open panel). Move artefacts from the connected machine through a throwaway orphan branch, push with `git -c http.postBuffer=524288000 push`, fetch on the laptop, `git cat-file` the files out, delete the branch.

Needed: Flutter SDK, Android SDK platform and build-tools, a pinned NDK, JDK 21, Chrome signed in to Play Console, Claude in Chrome, `orca computer` with accessibility permission. Not used: fastlane, bundletool, a service-account JSON.

## 7. When it goes wrong

1. The Chrome file tool caps uploads at 10 MB: the bundle goes through the native Open panel, driven by accessibility.
2. The Open panel or the Play window is on another Space: background clicks are refused. Open the Play page in its own new Chrome window and target the window by id; keystrokes go to the FRONTMOST window, so a typed path can land in a chat app.
3. The Open panel needs TWO Returns: the first selects the file, the second presses Open.
4. "Save and publish" exists twice (page and confirm dialog "Publish change on Google Play?"). Click the one after that heading; the script takes the last match.
5. Promote to production loses all notes but the first language (see section 5). Typing in the tab works, an accessibility set-value registers one language.
6. A Next button pressed on a window on another Space does nothing: save as draft, reopen the draft in your own tab.
7. Notes typed by keystrokes lose their tail ("tag not closed", Next greyed): the script pastes from the clipboard.
8. Play says "Unsupported language translation found": a language not in the listing. Drop that block.
9. The review page says "does not support 16 KB memory page sizes" and names nothing: run `store-check-16kb.py`.
10. A licence or policy banner on the console (an updated developer agreement, a policy notice) can disable Save or Publish until the account holder accepts it: the owner does that, never the agent. Read the banner before blaming the script.
11. bash 3.2 (macOS): no `declare -A` (bash 3.2 reads `X[internal]` as arithmetic and dies with "internal: unbound variable"), no `mapfile`, no `${x,,}`. Prove a snippet with `/bin/bash -c`, never by reading it. Dry-run first.

## Release history

Repo fact `store_release_history` (a path from the repo root, in `agent_repo.conf`). Unset: both the script and `${CLAUDE_PLUGIN_ROOT}/bin/store-release-history.py` print `RELEASE HISTORY: skipped: ...` and go on. Set: the upload script ends every run, `--dry-run` too, with the exact `record` line to run.

Run these after the event is confirmed on screen or in the owner's words, never before. Store status comes from the console or the owner, never from a brief; a fact nobody saw is `not recorded`.

```sh
H=${CLAUDE_PLUGIN_ROOT}/bin/store-release-history.py
python3 $H record --store play --event upload|submit|publish|release|withdraw --version V --build B [--track T] [--note TEXT] [--changed TEXT]
python3 $H gate --platform android|ios|both --latest V --min V --force true|false --why TEXT
python3 $H never --version V --build B --why TEXT
```

Events: upload (after the script's success line), submit for review, publish, withdraw, every gate change (`gate`: read the values back from the app's gate, the owner's words or the live endpoint) and a build that never reached a store (`never`). Version and build come from the artefact (the upload script's line fills them); the build commit from `<store_symbols_dir>/<v>+<b>/BUILD_SHA.txt`.

Commit the file in the same push as the step it records: an upload goes in the crash-symbols commit; a later event is its own commit `release history: <v> (<b>) play <event>` on the branch the crash-symbols commits go to. The command never commits.
