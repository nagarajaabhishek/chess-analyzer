# Splitting ChessNow into three repositories

Makes the iPhone and Android repositories from one commit, locally. Nothing here pushes or changes this repository. Why and when: [the design](../../docs/designs/frontend-repo-split.md).

Names and owner are at the top of `split.py`. Files for the new repositories are in `templates/`.

Needs Xcode 27, Node 24, JDK 21 and the Android SDK. For Android, set `JAVA_HOME` and `ANDROID_HOME` as in `client/README.md`.

```bash
python3 scripts/split/split.py build <commit> <new folder>
```

```bash
python3 scripts/split/split.py compare <commit> <new folder>
```

```bash
python3 scripts/split/split.py cleanup <commit> <new folder>
```

- **build** stops if the Capacitor versions differ, or if `client/` has something new that it doesn't know about.
- **compare** builds each app from the commit and from the new repository. IDs, versions, packages, project files and bundled web files must match.
- **cleanup** writes `website-cleanup.patch` and checks that it applies and that the web tests pass. It stops if the text it edits has changed; update `split.py` then.

## On the day

Everything below the line needs the user's go-ahead.

1. Use the commit that is `main` on GitHub. The app repositories point at it, so it must be pushed first; otherwise nobody else can download the screens.
2. Run the three commands. Open both apps and do the hand check in the design.

---

3. Create the two empty repositories on GitHub, then push `main` from each new folder. In each, turn on Dependabot alerts.
4. Check that the checks pass. The iPhone build uses GitHub's `xcode-27` machine.
5. Merge a small website change and wait for both Dependabot pull requests.
6. On a new branch here, run `git apply --index <new folder>/website-cleanup.patch`, commit and open a pull request.
7. Delete `scripts/split/` once the split is done.
