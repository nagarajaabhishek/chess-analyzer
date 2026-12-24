# ChessNow: splitting into website, iPhone and Android repositories

Status: layout approved by the user on 2026-12-24. **Do not start yet:** the split waits until every box in section 5 is ticked and the user says go. Nothing has been moved, created or pushed.

## 1. The plan in short

Three repositories:

| Repository | Holds |
| --- | --- |
| **Website** (today's `chess-analyzer`) | The shared screens in `client/static`, the voice server, and website publishing |
| **iPhone app** (new) | The iPhone project and widgets |
| **Android app** (new) | The Android project |

Each app repository contains a link to one exact version of the website repository (a git submodule, in a folder called `web/`). The app is built from the screens at that version.

**The reason against splitting:** all three products show the same screens, so each shared fix needs an extra update in both app repositories. This layout keeps that to one small, automatically opened pull request per app.

## 2. Why this layout

- **The website and server do not move.** The Python server on Render publishes chessnow.app: `server/app.py` serves `../client/static`, and `server/Dockerfile` copies `client/`. Web pages call it with short addresses such as `/api/voice`. Moving either one means rebuilding hosting. Here, nothing changes for them.
- **The history and links stay.** The open pull requests, their numbers and commit IDs remain in the website repository.
- **Voice work does not have to stop** for the split, because it stays where it is.
- **It has been rehearsed** (section 7).

Layouts not chosen:

| Layout | Why not |
| --- | --- |
| A fourth repository for the shared screens | The website and server would also need a link and an update for every fix, and publishing would have to be rebuilt. Makes sense if the website later gets its own screens |
| Both apps together in one repository | Less upkeep, but not the separate Android and iPhone repositories the user asked for |
| Copying the screens into each repository | Every fix would be made three times, and the copies would drift apart |

## 3. What goes where

| Today | After |
| --- | --- |
| `client/static/`, `server/`, `docs/`, web and server tests, keep-awake job | Website, same paths |
| `client/ios/` | iPhone: `ios/` |
| `client/android/` | Android: `android/` |
| `client/capacitor.config.json` | One in each app, with `webDir` set to `web/client/static` |
| `client/package.json` and lock file | Website keeps the engine and tests. Each app gets its own with only its Capacitor packages |
| `client/tests/ios-version.test.js` | iPhone, with paths changed |
| `static/js/widgets.js`, `static/js/android-back.js` | Stay in the website repository |
| `LICENSE` | Copied into each app |

An app repository looks like this. `ios/` must sit beside `node_modules/`, because the iPhone project points to `../../../node_modules`.

```text
chessnow-ios/
├── web/                    link to one version of the website repository
├── ios/                    Xcode project and widgets
├── capacitor.config.json
├── package.json, package-lock.json
└── LICENSE, README.md, .github/
```

**Why the two app scripts stay with the website:** they use names of buttons and functions inside `app.js` and `index.html`. Beside those files, a rename and its fix are one change. They do nothing in a browser.

The bundle ID stays `com.abhisheknagaraja.chesslens` in both apps.

## 4. How work flows afterwards

**One fix to the analysis board**

1. Fix it once in the website repository and merge.
2. Dependabot, GitHub's update tool, opens a pull request in each app repository to move `web/` to the new version.
3. That pull request builds the app. If it passes, merge it. The fix ships in that app's next release.

An app never changes until its pull request is merged, so a website edit cannot reach a store release unnoticed. The cost is that apps fall behind if these pull requests are ignored.

**A feature needing both screens and native code (such as a new widget)**

Merge the website part first, written so it does nothing when the native part is missing, as `widgets.js` does today. Then add the native part and the new `web/` version in one app pull request.

**Names both sides depend on.** Renaming one breaks an app without breaking the website:

- `ChessNowWidgets` and `ChessNowGoogleAuth`, the iPhone plugins used by `widgets.js` and `drive-backup.js`
- `window.handleAndroidBack`, called by Android's `MainActivity.java`
- the `chessnow://` links opened by widgets
- the `games` folder and the PGN file format

A website test and a test in each app repository check the first two.

**Checks**

| Repository | Runs |
| --- | --- |
| Website | Web tests, server tests, security scan, as in PR 12 |
| iPhone | Simulator build, Capacitor version check, secrets scan |
| Android | Debug build, secrets scan |

Dependabot also watches Capacitor in each app. Keep both apps on the same Capacitor version.

**Releases and licence.** Each app has its own version tags. The GPL requires offering the full source of each released app, including the screens. GitHub's automatic source download leaves out linked repositories, so every app release gets a complete source archive that names the `web/` commit. It also includes the Stockfish source, because the npm package holds only the compiled engine. The layout does not settle whether App Store terms fit GPL code owned by others, such as Stockfish. Check that before a store release. This is not legal advice.

## 5. How to tell it is time

Start when **every** box is ticked.

**Merged into `main`, in this order**

- [ ] 1. `claude/ci-security-b1af97` (PR 12 and newer local commits)
- [ ] 2. `phone-combined-test` (website bug fixes and iPhone widgets)
- [ ] 3. `claude/bottom-menu`
- [ ] 4. `claude/android-app-08d8aa`
- [ ] 5. `claude/website-features-d3b844` (PR 14 and newer local commits)
- [ ] 6. Google Drive backup (`claude/gallant-rhodes-7bfa9e`, not committed yet). It adds iPhone sign-in, so it must land before the iPhone project moves

`claude/voice-practice` (PR 13, friend games, comments) changes no app project files. It should also be merged, since it edits `app.js`, but **later voice work, such as puzzles and lessons, does not hold up the split**.

Expected conflicts, all small:

- `index.html`: Android against widgets. Keep both script lines.
- `index.html`: the bottom menu against Android, and against website features.
- `app.js`: voice against the website fixes. Remove both sides, as the voice notes say.
- `server/app.py`: voice against CI and security, in one place. Then run `merge-sign-in-tests.py` from the shared notes.

PRs 12 and 13 point at `ios27-launch-fix-and-review-variations`; change their target to `main`.

**Working**

- [ ] Both apps use the same Capacitor version (PR 12 moves to 8.7.2; Android is on 8.4.1).
- [ ] Web and server tests pass on `main`.
- [ ] Both apps build from `main` and pass a hand check: open, analyse a game, record a game, share it, tap each widget, use Android's Back button.
- [ ] The website has been deployed from `main` and works. The live copy is from July.

**Quiet**

- [ ] No unmerged branch or uncommitted work touches `client/ios`, `client/android`, `client/package.json` or `client/capacitor.config.json`. Update local `main` first (it is 9 commits behind). This must then print nothing:

```bash
for b in $(git branch --format='%(refname:short)' --no-merged main); do git diff --name-only main...$b -- client/ios client/android client/package.json client/package-lock.json client/capacitor.config.json; done
```

- [ ] No session is working on the apps.
- [x] Names and visibility: `chessnow-ios` and `chessnow-android`, both public (confirmed by the user, 2026-12-24).
- [ ] The user says go for pushing and for creating the repositories.

Useful but not required first: splitting `app.js` (about 6,000 lines) by feature. It stays in the website repository, so it can happen before or after.

## 6. The split, step by step

Steps 2 to 4 and the clean-up in step 6 are scripted: see `scripts/split/README.md`. Every product keeps building throughout. The app folders are deleted from the website repository only at the end.

1. **Mark the starting point.** Tag `main` as `before-split`. No app changes until step 6.
2. **Build the iPhone repository locally.** Run `git subtree split --prefix=client/ios` in a temporary clone. It is built into git, copies the folder's history and leaves the original alone. Put the result under `ios/`, then add `web/`, the settings, package files, licence, checks and README.
3. **Compare.** Build it, and build the same app from `before-split`. The bundled web files and bundle ID must match. Repeat the hand check. Install over the old app and confirm saved games are still there.
4. **Do the same for Android.**
5. **Create both repositories on GitHub and push**, once the user approves. Turn on Dependabot. Make one harmless website change and confirm that it reaches both apps as a pull request and that the checks run.
6. **Clean up the website repository** in one pull request: remove `client/ios`, `client/android`, the Capacitor settings and packages, and the iPhone version test. Update `ci.yml`, `dependabot.yml`, `security.yml`, `CLAUDE.md` and the READMEs. Keep `client/static` where it is. Confirm the website still runs from the server.
7. **Move app work over.** New app sessions start in the new repositories. Mark `repository_split_analysis.md` as replaced.

**Going back.** Before step 6, delete the new repositories; nothing else has changed. After step 6, revert its pull request, then copy over any app changes made since.

**Limits.** The copied history starts when `client/` was created in July. Older history stays in the website repository. Commit IDs in the new repositories differ from the old ones.

## 7. What was tested

Rehearsed with `scripts/split/split.py` in temporary copies on 2026-12-24, from the bottom-menu and Android branches, then from the finished `claude/combined` (`3a3d809`):

| Test | Result |
| --- | --- |
| Both apps built from the new repositories and from the source commit | IDs, versions, packages, project files and bundled web files match |
| New builds installed over the old ones | Both apps open and keep the saved game (iPhone 17e simulator, Android emulator). The iPhone link `chessnow://games` and Android's Back button work |
| Copying each app's history | Worked |
| Source archive for a release | Built, with the website and Stockfish source |
| Website clean-up patch | Applies; web tests pass |
| Merging five finished branches (without the bottom menu) | Three small conflicts, settled automatically for the trial. Web scripts pass a syntax check; 32 client tests pass |

Not tested:

- the full hand check in section 5, and real phones
- signed builds
- server tests on the merged copy
- the checks, releases and Dependabot settings on GitHub itself
- Render's settings, including whether it deploys automatically

This design has not had the independent "Goldfish" review from `docs/egm.md`.
