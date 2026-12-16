---
name: release-appstore
description: Build a Flutter iOS archive (IPA), deliver it to App Store Connect with Transporter, and fill App Store Connect up to submit for review. Use for any App Store work. Every app value is a store_* repo fact in agent_repo.conf. Every delivery burns a build number; use IOS_DELIVER=0 first.
---
# /release-appstore — an IPA to Apple, and then through review

`${CLAUDE_PLUGIN_ROOT}/bin/store-ios-upload.sh` loads the IPA into Transporter and delivers it. This skill says what comes before and after, and who presses what. Whether to ship is the owner's call.

## 0. Repo facts (the app repo's private `agent_repo.conf`, never this plugin)

A missing fact stops the script with one line that names it.

- `store_app_dir`: the Flutter app folder, default `.`.
- `store_build_args`: extra build flags, such as `--dart-define=KEY=value`.
- `store_ios_bundle`: the bundle id. The script stops when the IPA names another.
- `store_ios_apple_id`: the App Store Connect app (Apple) id.
- `store_ios_team`: the team id.
- `store_ios_notes_langs`: the App Store localisations to write notes for, default `en-US`.
- `store_export_compliance`: the owner's standing answer for the export-compliance dialog, word for word. Empty = ask him.
- `store_demo_check`: optional, a command whose exit 0 means the store reviewer's demo entry is ready. Empty = no check.
- `store_symbols_dir`: default `crash-symbols`.

## 1. The two facts that get this wrong most

1. Every delivery burns a build number, forever. Apple never reuses one. Bump `pubspec.yaml` (`version: X.Y.Z+N`) before each upload and never test-deliver a throwaway build. A marketing version that is already released cannot take a new build: bump `X.Y.Z`. Check what is live before building.
2. iOS signing is automatic: the distribution certificate is cloud-managed and fetched at export. `security find-identity -v -p codesigning` showing only an Apple Development certificate is not evidence of a problem. Run the build before believing a keychain query.

## 2. Who presses what

- The agent: the build, the Transporter delivery, the App Store Connect version record, notes, build attach, save, and the export-compliance answer from `store_export_compliance` when it is set.
- The owner's verified word, each time: "add for review" (it builds a draft submission) and "submit for review" (the real submit). The release mode stays manual unless he says auto. Also any write to a production database (the owner runs it himself).
- The agent never creates an App Store Connect API key (an owner account-settings action). Without one `xcrun altool` is not usable, so delivery goes through Transporter, signed in on the machine.

## 3. Build and deliver (any machine that passes the preflight)

```sh
${CLAUDE_PLUGIN_ROOT}/bin/store-ios-upload.sh --preflight              # names what this machine lacks; run first
${CLAUDE_PLUGIN_ROOT}/bin/store-ios-upload.sh --build --dry-run        # shows the build line, builds nothing
${CLAUDE_PLUGIN_ROOT}/bin/store-ios-upload.sh --build                  # flutter build ipa, then deliver
${CLAUDE_PLUGIN_ROOT}/bin/store-ios-upload.sh [path-to.ipa]            # deliver the newest (or the named) IPA
IOS_DELIVER=0 ${CLAUDE_PLUGIN_ROOT}/bin/store-ios-upload.sh            # load into Transporter, stop before DELIVER
```

By hand, from `store_app_dir`: `flutter build ipa --release <store_build_args> --obfuscate --split-debug-info=build/symbols-ios`. The output is `build/ios/ipa/*.ipa`. `--dry-run` is the run that opens nothing; `--build --dry-run` shows the build line even before any IPA exists. `IOS_DELIVER=0` loads the package into Transporter, so use it for the first real run of any path. The script prints the version and build read from the IPA's own Info.plist: check them against `pubspec.yaml` before DELIVER.

Commit `build/symbols-ios` as `store_symbols_dir/<v>+<b>/symbols-ios-<b>.tgz` with the version's other crash-decoding files (see `/release-playstore`).

Delivery is confirmed by the Transporter row reading DELIVERED and "THE APP HAS FINISHED PROCESSING", not by the progress bar. Quote what you saw.

## 4. Then the part no script does (App Store Connect, in the browser)

1. Export compliance on the TestFlight build ("Manage" beside "Missing Compliance"). It is a legal declaration to export authorities: give the answer in `store_export_compliance` and Save. If the dialog's wording differs from it, stop and ask the owner.
2. Create the version record matching the build's marketing version. Screenshots and description carry over.
3. What's New (a separate App Store text), then add the build, then Save. The save control turning into a tick is the only proof. "Add for review" can stay disabled until a page reload; export-compliance Save is sometimes a link, not a button.
4. When `store_demo_check` is set it must pass before the owner is asked to submit. A missing demo entry means a certain rejection. The rows behind it need the owner's word.
5. "Add for review", then "submit for review": both on the owner's verified word, each time.

Use `find` to get a `ref`, then click the ref. Never coordinates in the browser: the viewport resizes between renders.

## 5. No Android in any App Store text (Guideline 2.3.10)

Every App Store field is metadata: What's New, promotional text, description, keywords, subtitle. None may mention Android, Play, Google, APK, AAB, or a device brand. A version was rejected for exactly this ("Revise the app's promotional text to remove Android references"). Write the App Store notes separately; never paste the Play block across. Save them as `releases/<v>+<b>/appstore-notes-<lang>.txt`. Scan every field before Save; a generic word such as "printers" is fine. Write only the `store_ios_notes_langs` localisations, and scan each.

## 6. Machines

The build and the upload run on any machine that has: Flutter SDK, Xcode, CocoaPods, Transporter signed in, Chrome signed in to App Store Connect, and `orca computer` with accessibility permission.

1. Pick the machine: the connected machine with room (the resource rule), else this one.
2. Run `store-ios-upload.sh --preflight` there. It names each missing tool; the sign-ins it cannot see (Transporter, Chrome) are asked of the owner. Something missing: pick another machine, or tell the owner what to install.
3. `${CLAUDE_PLUGIN_ROOT}/bin/agent-runtime.sh kind` giving `plain` or `cloud` means no `orca computer` there: run only the dry-run and the build.
4. Build and upload on the same machine. Only when they differ, move the IPA through a throwaway orphan branch (push with `git -c http.postBuffer=524288000 push`, fetch on the other machine, `git cat-file` the files out, delete the branch).

## 7. When it goes wrong

1. Transporter rows are not in the accessibility tree: DELIVER is clicked by coordinate (window coordinates = screenshot pixels / 2; `IOS_DELIVER_X` and `IOS_DELIVER_Y` override the default). Check the screenshot first.
2. `open -a Transporter <ipa>` adds the package with no file dialog; the Open panel is not needed.
3. Archive fails with "IPHONEOS_DEPLOYMENT_TARGET ... range 15.0 to <new Xcode>": in the Podfile `post_install`, set every pod target's `IPHONEOS_DEPLOYMENT_TARGET` to the app's floor, and commit `Podfile.lock`'s new checksum.
4. "Add for review" stays disabled after Save: reload the page.
5. Rejected under 2.3.10: Android words in the App Store text (section 5).
6. A released version cannot take a new build: bump the marketing version, which also needs its own version record and demo entry.
7. The agent drives native panels with `orca computer` and targets the window by id; keystrokes go to the FRONTMOST window.
8. Transporter loops on "Sending analysis to App Store Connect": the first send hit a network error and every retry fails its checksum, while the row still says uploading and the network meter shows traffic (it looks like progress and is not). Read the log, not the spinner: the ContentDelivery log folder of the Transporter app (under the user's Group Containers, `group.com.apple.contentdelivery`), and grep it for `ERROR`. The fix: the row's Stop button, then DELIVER again. The first send never finished, so no number was burned; the second send finishes in seconds. Stop deletes the first run's log, so read it first.
9. An "add for review" error leaves an empty draft submission behind: open it, remove it or finish it, then retry. Do not start a second draft beside it.
10. Notes are capped per store (Play: 500 characters per language) and App Store fields have their own limits: an over-long text is refused on Save, so shorten it rather than cutting it by hand in the page.
11. A licence banner (an updated Apple Developer Program License Agreement) says the account holder must accept it before apps can be updated or submitted; only the owner can accept it, never the agent. It did not block twice; check it, do not assume either way.
12. bash 3.2 (macOS): no `declare -A`, no `mapfile`, no `${x,,}`. Prove a snippet with `/bin/bash -c`. Dry-run first.

## Release history

Repo fact `store_release_history` (a path from the repo root, in `agent_repo.conf`). Unset: both the script and `${CLAUDE_PLUGIN_ROOT}/bin/store-release-history.py` print `RELEASE HISTORY: skipped: ...` and go on. Set: the upload script ends every run, `--dry-run` too, with the exact `record` line to run.

Run these after the event is confirmed on screen or in the owner's words, never before. Store status comes from the console or the owner, never from a brief; a fact nobody saw is `not recorded`.

```sh
H=${CLAUDE_PLUGIN_ROOT}/bin/store-release-history.py
python3 $H record --store ios --event upload|submit|publish|release|withdraw --version V --build B [--track T] [--note TEXT] [--changed TEXT]
python3 $H gate --platform android|ios|both --latest V --min V --force true|false --why TEXT
python3 $H never --version V --build B --why TEXT
```

Events: upload (after DELIVERED), submit for review, release, withdraw, every gate change (`gate`: read the values back from the app's gate, the owner's words or the live endpoint) and a build that never reached a store (`never`). Version and build come from the artefact (the upload script's line fills them); the build commit from `<store_symbols_dir>/<v>+<b>/BUILD_SHA.txt`.

Commit the file in the same push as the step it records: an upload goes in the crash-symbols commit; a later event is its own commit `release history: <v> (<b>) ios <event>` on the branch the crash-symbols commits go to. The command never commits.
