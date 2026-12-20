#!/usr/bin/env python3
"""Create the standalone salahed.com repository from this folder.

    python3 tools/export_repo.py ../salahed.com

Copies only the files listed in ALLOW below into a new, empty directory and runs
`git init -b main` there. Nothing else is copied. Local notes, environment files,
keys, build output and anything a symbolic link points at stay behind. The export
stops with an error if anything in the folder is a symbolic link, or if an allowed path is not a regular file.
It never commits, pushes or contacts anything. That stays with you (HOSTING.md, step 1).

A new kind of file (say, a new asset type) must be added to ALLOW on purpose.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# local-only directories that are never walked (their contents are never exported anyway)
SKIP_DIRS = {"dist", "node_modules", "__pycache__", ".git", ".pytest_cache"}

# Exact paths or single-directory glob patterns, relative to ROOT. "*" never crosses "/".
ALLOW = (
    ".gitignore",
    ".github/workflows/pages.yml",
    "README.md",
    "HOSTING.md",
    "build.py",
    "package.json",
    "content/site.json",
    "content/now.html",
    "content/log.json",
    "content/exhibits.json",
    ".github/workflows/monitor.yml",
    "EMAIL.md",
    "MAINTAINING.md",
    "content/credits.html",
    "content/photos.json",
    "tools/optimize_photos.py",
    # the same public files build.py publishes (PUBLISH_FONTS, PUBLISH_STATIC, site.css), named
    # one by one, so a draft image or note dropped into static/ or assets/ is never exported
    "assets/css/site.css",
    "assets/fonts/*.woff2",
    "assets/fonts/LICENSES.txt",
    "static/favicon.svg",
    "static/apple-touch-icon.png",
    "static/og.png",
    "tests/test_site.py",
    "tests/browser_check.mjs",
    "tools/export_repo.py",
    "tools/og.html",
    "tools/render.mjs",
    "tools/verify_live.py",
)


# Case studies are not matched by a pattern: only content/work/<slug>.html for a slug listed in
# content/site.json's index is exported, so an unpublished draft in content/work/ stays private.
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


def indexed_case_studies(root: Path = ROOT) -> set[str]:
    cfg_path = root / "content" / "site.json"
    if cfg_path.is_symlink() or not cfg_path.is_file():
        raise SystemExit("refusing to export: content/site.json is missing or not a regular file")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    rels = set()
    for item in cfg.get("index", []):
        slug = item.get("slug") if isinstance(item, dict) else None
        if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
            raise SystemExit(f"refusing to export: invalid slug {slug!r} in content/site.json")
        rels.add(f"content/work/{slug}.html")
    return rels


def registered_exhibits(root: Path = ROOT) -> set[str]:
    """static/work/<name>-<w>.webp only for exhibits listed in content/exhibits.json (as build.py publishes them)."""
    path = root / "content" / "exhibits.json"
    if not path.exists():
        return set()
    if path.is_symlink() or not path.is_file():
        raise SystemExit("refusing to export: content/exhibits.json is not a regular file")
    names = json.loads(path.read_text(encoding="utf-8-sig")).get("exhibits", {})
    rels = set()
    for name in names:
        if not SLUG_RE.fullmatch(name):
            raise SystemExit(f"refusing to export: invalid exhibit name {name!r}")
        rels |= {f"static/work/{name}-{w}.webp" for w in (720, 1080, 1440)}
    return rels


def registered_photos(root: Path = ROOT) -> set[str]:
    """photos/<name>.webp and photos/<name>-560.webp only for photographs listed in content/photos.json."""
    path = root / "content" / "photos.json"
    if not path.exists():
        return set()
    if path.is_symlink() or not path.is_file():
        raise SystemExit("refusing to export: content/photos.json is not a regular file")
    rels = set()
    for ph in json.loads(path.read_text(encoding="utf-8-sig")).get("photos", []):
        name = str(ph.get("file", ""))
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}\.webp", name):
            raise SystemExit(f"refusing to export: invalid photo file name {name!r}")
        rels |= {f"photos/{name}", f"photos/{name[:-5]}-560.webp"}
    return rels


def _allowed(rel: str, extra: frozenset[str] | set[str] = frozenset()) -> bool:
    if rel in extra:
        return True
    return any(fnmatch.fnmatchcase(rel, pat) and rel.count("/") == pat.count("/") for pat in ALLOW)


def select(root: Path = ROOT) -> list[str]:
    """Allowed files under root, relative and sorted. Refuses symlinks and special files."""
    case_studies = indexed_case_studies(root) | registered_exhibits(root) | registered_photos(root)
    picked = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [n for n in dirnames if n not in SKIP_DIRS]
        d = Path(dirpath)
        for name in dirnames + filenames:
            p = d / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                # anywhere in the tree, not only on allowed paths: a link is how files from
                # outside the site folder would end up looking like part of it
                raise SystemExit(f"refusing to export: {rel} is a symbolic link")
            if name in filenames and _allowed(rel, case_studies):
                if not p.is_file():
                    raise SystemExit(f"refusing to export non-regular file: {rel}")
                picked.append(rel)
    missing = case_studies - set(picked)
    if missing:
        raise SystemExit(f"refusing to export: indexed case study missing: {', '.join(sorted(missing))}")
    return sorted(picked)


def export(target: Path, root: Path = ROOT) -> list[str]:
    target = target.resolve()
    if target == root or root in target.parents:
        raise SystemExit("export target must be outside the site folder")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} exists and is not empty")
    files = select(root)
    for rel in files:
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, dst, follow_symlinks=False)
    return files


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    target = Path(sys.argv[1])
    files = export(target)
    if shutil.which("git"):
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=target, check=True)
    print(f"exported {len(files)} files to {target.resolve()}:")
    for f in files:
        print(f"  {f}")
    print("next (see HOSTING.md, step 1): read the list above, then")
    print(f"  cd {shlex.quote(str(target))}")
    print("  git add -- " + " ".join(shlex.quote(f) for f in files))
    print("  git status --short      # only the files listed above")


if __name__ == "__main__":
    main()
