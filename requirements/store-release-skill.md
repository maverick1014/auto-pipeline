# store-release-skill: general Play Store and App Store upload skills in the plugin

Owner words (2026-12-03, this repo's main manager session): "for the auto upload to playstore and appstore skill can you keep in the repo also ? so next that everyone will know how to use it". The question was "上架 Play Store / App Store 的 skill 放到哪里？A：放进 auto-pipeline 插件，改写成通用版，所有 repo 都能用。B：只确保它们提交在 pos-app-next 自己的 repo 里。" He answered: "1a will do".

Source: the pos-app-next manager's handoff of its two working skills (pos-release-play, pos-release-ios), their scripts and its runbook, from pos-app-next acfed1e5. Their newer lessons are in PART1-newer-truth.md, which wins where the files differ. The handoff copy is in the main manager's scratchpad; this repo never reads pos-app-next.

## What ships

- `skills/store-release-play/SKILL.md`: build a signed Flutter Android App Bundle, check it, upload it to Play Console through the browser (internal track first), then promote to production.
- `skills/store-release-ios/SKILL.md`: build a Flutter iOS archive (IPA), deliver it with Transporter, and fill App Store Connect up to submit.
- `bin/store-play-release.sh`, `bin/store-ios-upload.sh` and `bin/store-check-16kb.py`: the general forms of play-release.sh, ios-upload.sh and check-16kb-alignment.py. They are bash 3.2 clean. They keep the dry-run switches (PLAY_PUBLISH=0 stages without publishing, PLAY_RESUME=1, IOS_DELIVER=0) and the same track names.
- One line in rules/map.md for each skill and each script. One line in rules/setup.md (or where repo facts are listed) for the store_* repo facts.

## General, never company-specific

This repo is PUBLIC on GitHub. The shipped text and scripts hold no app or company value: no package, bundle, team or app id, no console id or URL id, no email, no company or product name, no API URL, no shared-drive path, no demo-table name. Every such value is a repo fact in the app repo's own agent_repo.conf, which is private. The scripts read the facts from agent_repo.conf, and a missing fact stops them with one line that names it:
- store_app_dir (the Flutter app folder, default `.`);
- store_build_args (extra build flags such as --dart-define=...);
- store_android_package; store_play_dev_id; store_play_app_id; store_play_account (the Google account for ?authuser=);
- store_play_notes_langs (default en-US);
- store_ios_bundle; store_ios_apple_id; store_ios_team; store_ios_notes_langs (default en-US);
- store_keystore_where (free text: where the keystore and key.properties come from, never the secret);
- store_demo_check (optional: a command whose exit 0 means the store reviewer's demo entry is ready; empty = no check);
- store_symbols_dir (default crash-symbols).

## Rules the skills keep (general wording)

- Who presses what:
  - The agent: the Play internal-track "Save and publish".
  - The owner's verified word, each time: the Play production final Publish, the App Store "add for review" and "submit for review", and any write to a production database (the owner runs it himself).
  - The agent never creates store API keys or service accounts (an owner account-settings action).
- Machines: the Android build may run on the connected machine or the laptop. The iOS build and every upload run on the laptop (signing account, browser, Transporter). Artefacts move from the connected machine through a throwaway orphan branch (pushed with a large http.postBuffer, deleted after).
- Version: the build number goes up on every upload and is burned on that store. A released iOS marketing version cannot take a new build. The split-APK versionCode formula.
- Signing files are never committed and never printed. A fresh worktree needs key.properties copied in (a full storeFile path).
- Release notes: the listing languages only. The App Store text must not mention Android, Play, Google, APK, AAB or a device brand (Guideline 2.3.10).
- Export compliance: use the owner's standing answer from the repo fact `store_export_compliance` when it is set. If the dialog wording differs, stop and ask.
- Crash symbols and the mapping (taken from the AAB itself) are committed per version under store_symbols_dir.
- Before a store review: when store_demo_check is set, it must pass.
- The 10 failure cases of PART1 as a troubleshooting list (Open panel, Spaces, the 10 MB upload cap, the double "Save and publish", notes lost on promote, Transporter rows only by coordinate, the Xcode pod deployment target, the disabled button until reload, the bash 3.2 traps, dry-run first).

## Examples (EXAMPLES TEST)

1. Every shipped store file holds no email address, no 10-or-more-digit id, and none of the private company name, the word pos-app or "Sdn Bhd" (case-insensitive). The test scans skills/store-*/ and bin/store-*.
2. store-play-release.sh with a fact missing (store_android_package unset) exits 1 with one line naming store_android_package. Nothing is opened.
3. store-play-release.sh with PLAY_PUBLISH=0 and a stub browser opener builds the Play URLs from the facts (dev id, app id, authuser account, track internal -> tracks/internal-testing). Shown by a dry-run flag that prints the URL and opens nothing.
4. store-ios-upload.sh with IOS_DELIVER=0 and no IPA path finds build/ios/ipa/*.ipa under store_app_dir. With no IPA it exits 1 with one line.
5. store-check-16kb.py on a tiny fake AAB (a zip with a 64-bit .so aligned to 16 KB, and one that is not) passes the first and fails the second, naming the file.
6. `bash -n` under /bin/bash (3.2) passes for both scripts. Neither uses declare -A, mapfile or ${x,,}.
7. Each SKILL.md has frontmatter (name, description) and names the owner-word gates and the dry-run switches.

## pos-app-next afterwards (their call)

After the release, tell the pos-app-next manager: the plugin's store-release-play and store-release-ios read store_* facts from agent_repo.conf. They may set those facts and retire their own copies, or keep theirs.
