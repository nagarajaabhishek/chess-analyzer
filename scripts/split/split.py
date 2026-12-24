#!/usr/bin/env python3
"""Split ChessNow into website, iPhone and Android repositories, locally.

  split.py build   <commit> <out>   make <out>/<iPhone repo> and <out>/<Android repo>
  split.py compare <commit> <out>   build both apps the old and the new way, and compare
  split.py cleanup <commit> <out>   write <out>/website-cleanup.patch

It never pushes and never changes the source repository: it works in clones under <out>.
Design: docs/designs/frontend-repo-split.md. How to use it: README.md beside this file.
"""
import argparse
import concurrent.futures
import filecmp
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ── Names: change them here only ─────────────────────────────
OWNER = "nagarajaabhishek"
WEBSITE_NAME = "chess-analyzer"
IOS_NAME = "chessnow-ios"
ANDROID_NAME = "chessnow-android"
# ─────────────────────────────────────────────────────────────

APP_ID = "com.abhisheknagaraja.chesslens"
WEBSITE_URL = f"https://github.com/{OWNER}/{WEBSITE_NAME}.git"
NAMES = {"ios": IOS_NAME, "android": ANDROID_NAME}
HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"
CREDIT = "\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
WEB = "web/client/static"
# What client/ may contain. Anything else stops the split, so new files are not forgotten.
KNOWN = {"README.md", "android", "capacitor.config.json", "ios", "package-lock.json",
         "package.json", "scripts", "static", "tests"}
NPM_QUIET = ("--ignore-scripts", "--no-audit", "--no-fund")


def run(*cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, text=True, capture_output=True)
    if r.returncode:
        sys.exit(f"FAILED in {cwd}: {' '.join(map(str, cmd))}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    return r.stdout.strip()


def git(*args, cwd):
    return run("git", "-c", "protocol.file.allow=always", *args, cwd=cwd)


def fill(text, app=None):
    values = {"SELF_NAME": NAMES.get(app, ""), "OWNER": OWNER, "WEBSITE_NAME": WEBSITE_NAME,
              "WEBSITE_URL": WEBSITE_URL, "IOS_NAME": IOS_NAME, "ANDROID_NAME": ANDROID_NAME}
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    return text


def readme_section(text, title):
    """One '## title' section of client/README.md, up to the line before its '---'."""
    m = re.search(rf"\n## {re.escape(title)}\n.*?(?=\n---\n|\n## |\Z)", text, re.S)
    if not m:
        sys.exit(f"client/README.md has no section {title!r}. Update split.py.")
    return m[0]


def native_notes(readme, app):
    """The app's notes from client/README.md, with paths as they are in the app repository."""
    if app == "ios":
        text = readme_section(readme, "iOS (Capacitor)")
        notes = text[text.index("\n### "):].replace("\n### ", "\n## ")
    else:
        text = readme_section(readme, "Android (Capacitor)")
        notes = "## Emulator and app notes\n\n" + text[text.index("**Board drawn"):]
    return notes.replace("`static/", f"`{WEB}/").strip()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ── Build the app repositories ───────────────────────────────

def build_app(app, source, sha, out):
    repo, tmp = out / NAMES[app], out / f".tmp-{app}"
    if repo.exists() or tmp.exists():
        sys.exit(f"{repo} or {tmp} already exists. Use a new folder.")

    # History: git subtree in a throwaway clone
    git("clone", "-q", "--no-local", "--no-checkout", source, tmp, cwd=out)
    git("checkout", "-q", "--detach", sha, cwd=tmp)
    git("subtree", "split", "-q", f"--prefix=client/{app}", "-b", "split-app", cwd=tmp)
    git("init", "-q", "-b", "main", repo, cwd=out)
    git("pull", "-q", "--ff-only", tmp, "split-app", cwd=repo)
    # The copied history has the project at the top level; the app needs it in ios/ or android/
    names = git("ls-tree", "--name-only", "HEAD", cwd=repo).splitlines()
    (repo / app).mkdir()
    for name in names:
        git("mv", name, f"{app}/{name}", cwd=repo)
    git("commit", "-q", "-m", f"Move the project into {app}/.\n\nHistory copied from client/{app} in "
        f"{WEBSITE_NAME} at {sha}." + CREDIT, cwd=repo)

    git("submodule", "add", "-q", source, "web", cwd=repo)
    git("checkout", "-q", "--detach", sha, cwd=repo / "web")
    git("config", "-f", ".gitmodules", "submodule.web.url", WEBSITE_URL, cwd=repo)
    git("config", "-f", ".gitmodules", "submodule.web.branch", "main", cwd=repo)
    client = repo / "web/client"

    config = json.loads((client / "capacitor.config.json").read_text())
    if config["appId"] != APP_ID:
        sys.exit(f"Unexpected appId {config['appId']}")
    write_json(repo / "capacitor.config.json", {**config, "webDir": WEB})

    package = json.loads((client / "package.json").read_text())
    for unwanted in ("main", "type", "keywords", "author"):
        package.pop(unwanted, None)
    package.update(name=NAMES[app], description=f"ChessNow for {'iPhone' if app == 'ios' else 'Android'}",
                   private=True, license="GPL-3.0-only",
                   scripts={"sync": f"cap sync {app}", "test": "node --test tests/*.test.js"})
    for unwanted in ("stockfish", "@capacitor/android" if app == "ios" else "@capacitor/ios"):
        package["dependencies"].pop(unwanted, None)
    write_json(repo / "package.json", package)
    # Start from the website's lock file so every remaining package keeps its version
    shutil.copy(client / "package-lock.json", repo)
    run("npm", "install", "--package-lock-only", *NPM_QUIET, cwd=repo)

    shutil.copy(repo / "web/LICENSE", repo)
    for folder in ("shared", app):
        for f in (TEMPLATES / folder).rglob("*"):
            if not f.is_file() or f.name == "README-common.md":
                continue
            target = repo / f.relative_to(TEMPLATES / folder)
            if f.name == "gitignore":
                target = target.with_name(".gitignore")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(fill(f.read_text(), app))
    if app == "ios":
        test = client / "tests/ios-version.test.js"
        text = (test if test.exists() else TEMPLATES / "ios-version.fallback.js").read_text()
        (repo / "tests/ios-version.test.js").write_text(
            text.replace("run `npx cap sync ios` in client/", "run `npm run sync`"))
    readme = (repo / "README.md").read_text()
    readme = readme.replace("@@NATIVE_NOTES@@", native_notes((client / "README.md").read_text(), app))
    readme = readme.replace("@@COMMON@@", fill((TEMPLATES / "shared/README-common.md").read_text(), app).strip())
    (repo / "README.md").write_text(readme)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", f"Set up {NAMES[app]}: screens from {WEBSITE_NAME}, packages, checks and releases." + CREDIT, cwd=repo)
    shutil.rmtree(tmp)
    return repo


def cmd_build(source, sha, out, apps):
    if not git("ls-tree", "--name-only", sha, "LICENSE", cwd=source):
        sys.exit("This commit has no LICENSE file. Use one that includes the current main.")
    unknown = set(git("ls-tree", "--name-only", f"{sha}:client", cwd=source).splitlines()) - KNOWN
    if unknown:
        sys.exit(f"New in client/. Decide where it belongs and update split.py: {sorted(unknown)}")
    packages = json.loads(git("show", f"{sha}:client/package-lock.json", cwd=source))["packages"]
    versions = {n: packages[f"node_modules/@capacitor/{n}"]["version"]
                for n in ("core", "cli", "ios", "android") if f"node_modules/@capacitor/{n}" in packages}
    if len(set(versions.values())) != 1:
        sys.exit(f"Capacitor versions differ. Align them in the source first: {versions}")
    with concurrent.futures.ThreadPoolExecutor() as pool:
        for repo in pool.map(lambda app: build_app(app, source, sha, out), apps):
            print(f"built {repo}: {git('rev-list', '--count', 'HEAD', cwd=repo)} commits")


# ── Compare with the app built from the source commit ────────

def compile_app(app, project):
    """Install, sync and build. Returns the .app folder, or the unpacked .apk."""
    run("npm", "ci", *NPM_QUIET, cwd=project)
    run("npx", "--no-install", "cap", "sync", app, cwd=project)
    built = project / "build-output"
    if app == "ios":
        run("xcodebuild", "build", "-quiet", "-project", "ios/App/App.xcodeproj", "-scheme", "App",
            "-sdk", "iphonesimulator", "-destination", "generic/platform=iOS Simulator", "-derivedDataPath", built,
            "-onlyUsePackageVersionsFromResolvedFile", "CODE_SIGNING_ALLOWED=NO", cwd=project)
        return built / "Build/Products/Debug-iphonesimulator/App.app"
    run("./gradlew", "--no-daemon", "-q", "assembleDebug", cwd=project / "android")
    shutil.unpack_archive(project / "android/app/build/outputs/apk/debug/app-debug.apk", built, "zip")
    return built


def app_ids(app, built, project):
    if app == "ios":
        ids = {}
        for part in [built, *sorted(built.glob("PlugIns/*.appex"))]:
            info = plistlib.loads((part / "Info.plist").read_bytes())
            ids[part.name] = (info["CFBundleIdentifier"], info["CFBundleShortVersionString"], info["CFBundleVersion"])
        return ids
    meta = json.loads((project / "android/app/build/outputs/apk/debug/output-metadata.json").read_text())
    apk = meta["elements"][0]
    return {"apk": (meta["applicationId"], apk["versionName"], str(apk["versionCode"]))}


def files(root):
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def compare_app(app, source, sha, out):
    repo, results, notes = out / NAMES[app], [], []

    def check(label, good, detail=""):
        results.append(bool(good))
        notes.append(f"  {'ok  ' if good else 'FAIL'} {label}{': ' + detail if detail else ''}")

    check("native project is identical to the source commit",
          git("rev-parse", f"{sha}:client/{app}", cwd=source) == git("rev-parse", f"HEAD:{app}", cwd=repo))
    check("web/ is the source commit", git("rev-parse", "HEAD:web", cwd=repo) == sha)
    old_lock = json.loads(git("show", f"{sha}:client/package-lock.json", cwd=source))["packages"]
    new_lock = json.loads(git("show", "HEAD:package-lock.json", cwd=repo))["packages"]
    moved = [n for n, v in new_lock.items() if n and v.get("integrity") != old_lock.get(n, {}).get("integrity")]
    check(f"{len(new_lock) - 1} packages have the same version and content", not moved, ", ".join(moved))
    # Build from fresh clones, so only committed files count
    with tempfile.TemporaryDirectory(prefix=f"compare-{app}-", dir=out) as folder:
        old, new = Path(folder) / "old", Path(folder) / "new"
        git("clone", "-q", "--no-local", "--no-checkout", source, old, cwd=out)
        git("checkout", "-q", "--detach", sha, cwd=old)
        git("clone", "-q", "--no-local", repo, new, cwd=out)
        git("submodule", "init", "-q", cwd=new)
        git("config", "submodule.web.url", source, cwd=new)  # the commit may not be on GitHub yet
        git("submodule", "update", "-q", cwd=new)
        with concurrent.futures.ThreadPoolExecutor() as pool:
            a, b = pool.map(lambda project: compile_app(app, project), [old / "client", new])
        run("npm", "test", cwd=new)
        check("the new repository's own tests pass", True)
        dirty = git("status", "--short", "--untracked-files=no", cwd=new)
        check("sync and build change no committed file", not dirty, dirty)
        ids, new_ids = app_ids(app, a, old / "client"), app_ids(app, b, new)
        check("IDs and versions match", ids == new_ids and any(v[0] == APP_ID for v in new_ids.values()), str(new_ids))
        prefix = "public/" if app == "ios" else "assets/public/"
        in_a, in_b = files(a), files(b)
        differ = {f for f in in_a & in_b if not filecmp.cmp(a / f, b / f, shallow=False)} | (in_a ^ in_b)
        web = [f for f in in_b if f.startswith(prefix)]
        web_differ = sorted(f for f in differ if f.startswith(prefix))
        check(f"{len(web)} bundled web files match", len(web) > 20 and not web_differ, ", ".join(web_differ[:5]))
        notes.append(f"  info other built files that differ: {sorted(differ - set(web_differ)) or 'none'}")
    return all(results), f"{NAMES[app]}: {'MATCHES' if all(results) else 'DIFFERS'}\n" + "\n".join(notes)


def cmd_compare(source, sha, out, apps):
    with concurrent.futures.ThreadPoolExecutor() as pool:
        results = list(pool.map(lambda app: compare_app(app, source, sha, out), apps))
    print("\n".join(text for _, text in results))
    if not all(good for good, _ in results):
        sys.exit(1)


# ── Clean up the website repository ──────────────────────────

def edit(path, *changes):
    """Exact replacements. Stops when the text has changed, so nothing is skipped silently."""
    text = path.read_text()
    for old, new in changes:
        if text.count(old) != 1:
            sys.exit(f"{path.name}: expected once, found {text.count(old)} times: {old[:80]!r}. Update split.py.")
        text = text.replace(old, new)
    path.write_text(text)


def cmd_cleanup(source, sha, out, apps):
    tmp, patch = out / ".tmp-website", out / "website-cleanup.patch"
    if tmp.exists():
        sys.exit(f"{tmp} already exists. Use a new folder.")
    git("clone", "-q", "--no-local", "--no-checkout", source, tmp, cwd=out)
    git("checkout", "-q", "--detach", sha, cwd=tmp)
    client = tmp / "client"
    git("rm", "-rq", "client/ios", "client/android", "client/capacitor.config.json",
        "client/tests/ios-version.test.js", cwd=tmp)

    package = json.loads((client / "package.json").read_text())
    package["dependencies"] = {k: v for k, v in package["dependencies"].items() if not k.startswith("@capacitor/")}
    if set(package["dependencies"]) != {"stockfish"}:
        sys.exit(f"Does the website need all of these? {package['dependencies']}. Update split.py.")
    write_json(client / "package.json", package)
    run("npm", "install", "--package-lock-only", *NPM_QUIET, cwd=client)
    (client / "tests/app-names.test.js").write_text(fill((TEMPLATES / "app-names.test.js").read_text()))

    ios, android = (f"[{n}](https://github.com/{OWNER}/{n})" for n in (IOS_NAME, ANDROID_NAME))
    readme = client / "README.md"
    text = readme.read_text()
    for title in ("iOS (Capacitor)", "Android (Capacitor)"):
        text = text.replace(readme_section(text, title) + "\n---\n", "", 1)
    readme.write_text(text)
    later = "\n## Board strategy (current vs later)"
    edit(readme,
         ("| iOS Capacitor wrapper | No — ships `static/` as the web assets |\n"
          "| Android Capacitor wrapper | No — same `static/` assets |\n", ""),
         ("├── ios/                    # Capacitor iOS project\n"
          "├── android/                # Capacitor Android project\n"
          "├── capacitor.config.json   # webDir = \"static\"\n", ""),
         (later, f"""
## iPhone and Android apps

The apps have their own repositories, {ios} and {android}. Both show the pages in `static/`.

- After a merge here, Dependabot opens a pull request in each app repository. Merge it there to take the change.
- `static/js/widgets.js` (iPhone) and `static/js/android-back.js` (Android) stay here, beside the pages they work with. They do nothing in a browser.
- `tests/app-names.test.js` protects the names the apps look up.

---
{later}"""))
    edit(tmp / "README.md",
         ("| iPhone | Build it with Xcode.", f"| iPhone | {ios}: build it with Xcode."),
         ("| Android | App in development |", f"| Android | {android}: app in development |"),
         ("Full setup, checklists, and iOS notes:", "Full setup and checklists:"),
         ("Analyzer UI, Stockfish WASM, Capacitor iOS", "Analyzer UI and Stockfish WASM, also shown by the apps"))
    guide = tmp / "CLAUDE.md"
    guide.write_text(re.sub(
        r"\* \*\*Capacitor Mobile Config\*\*.*\n\* \*\*Capacitor Commands\*\*.*\n",
        f"* **Apps**: The iPhone and Android apps are in {ios} and {android}. They show `client/static`; "
        "a change here reaches them through a pull request there.\n", guide.read_text()))
    edit(guide,
         (" and iOS Capacitor wrapper.", ", also shown by the iPhone and Android apps."),
         ("### Mobile App Build & Sync\nRun from within the `client/` directory:\n"
          "```bash\ncd client\nnpm install\nnpx cap sync ios\n```\n\n", ""),
         ("The Flask server dynamically falls back to serving static files from `../client/static` during local testing.",
          "The Flask server serves the website from `../client/static`, locally and on chessnow.app."))
    edit(tmp / ".gitignore", ("ios/App/App/public/\n", ""))
    edit(tmp / "server/.dockerignore", ("ios/\n", ""))
    edit(tmp / ".github/dependabot.yml",
         ("    groups:\n      # Capacitor updates also need `npx cap sync ios`; a client test fails until then.\n"
          "      capacitor:\n        patterns: [\"@capacitor/*\"]\n", ""))
    note = tmp / "repository_split_analysis.md"
    note.write_text("> **Replaced** by the split into website, iPhone and Android repositories "
                    "(`docs/designs/frontend-repo-split.md`). Kept for reference.\n\n" + note.read_text())

    git("add", "-A", cwd=tmp)
    git("diff", "--cached", "--binary", f"--output={patch}", sha, cwd=tmp)
    # Prove that the patch applies to the source commit, and that the website still tests clean
    git("reset", "-q", "--hard", sha, cwd=tmp)
    git("apply", "--index", patch, cwd=tmp)
    run("npm", "ci", "--no-audit", "--no-fund", cwd=client)
    changed = git("diff", "--stat", cwd=tmp)
    if changed:
        sys.exit(f"npm ci changed committed files:\n{changed}")
    run("npm", "test", cwd=client)
    print(f"wrote {patch}\nit applies, and the web tests pass with it: {git('diff', '--cached', '--shortstat', sha, cwd=tmp)}")
    left = subprocess.run(
        ["git", "grep", "--cached", "-nIE", r"npx cap|capacitor\.config|@capacitor|client/(ios|android)|ios/App", "--", ".",
         ":!.agents", ":!BUGFIX_PLAN.md", ":!repository_split_analysis.md", ":!docs/designs", ":!scripts/split", ":!projects"],
        cwd=tmp, text=True, capture_output=True).stdout.strip()
    print(f"still mentions app files:\n{left}" if left else "no leftover mentions of app files")
    shutil.rmtree(tmp)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = {"build": cmd_build, "compare": cmd_compare, "cleanup": cmd_cleanup}
    parser.add_argument("command", choices=commands)
    parser.add_argument("commit")
    parser.add_argument("out", type=Path)
    parser.add_argument("--only", choices=["ios", "android"])
    parser.add_argument("--source", type=Path, default=HERE, help="repository to read (default: this one)")
    args = parser.parse_args()
    source = run("git", "rev-parse", "--path-format=absolute", "--git-common-dir", cwd=args.source)
    sha = git("rev-parse", "--verify", f"{args.commit}^{{commit}}", cwd=source)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    print(f"source {sha}", flush=True)
    commands[args.command](source, sha, out, [args.only] if args.only else ["ios", "android"])


if __name__ == "__main__":
    main()
