"""Create missing tags and GitHub releases for every version bump on main.

Run by .github/workflows/release.yml. Needs git history (fetch-depth 0) and
the gh CLI with GH_TOKEN set.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

MANIFEST = "custom_components/powerpilot/manifest.json"
NOTES_DIR = Path(".github/release-notes")


def run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def version_at(commit: str) -> str | None:
    try:
        return json.loads(run("git", "show", f"{commit}:{MANIFEST}"))["version"]
    except (subprocess.CalledProcessError, KeyError, json.JSONDecodeError):
        return None


def bumps() -> list[tuple[str, str, str]]:
    """(version, commit, subject) for each commit that changed the version, oldest first."""
    out = []
    seen: set[str] = set()
    log = run("git", "log", "--reverse", "--first-parent", "--format=%H%x09%s", "HEAD", "--", MANIFEST)
    for line in log.splitlines():
        commit, subject = line.split("\t", 1)
        version = version_at(commit)
        if not version or version in seen:
            continue
        if version_at(f"{commit}^") != version:
            out.append((version, commit, subject))
        seen.add(version)
    return out


def release_text(version: str, subject: str) -> tuple[str, str]:
    notes = NOTES_DIR / f"v{version}.md"
    if notes.exists():
        lines = notes.read_text(encoding="utf-8").strip().splitlines()
        return re.sub(r"^#+\s*", "", lines[0]).strip(), "\n".join(lines[1:]).strip()
    changelog = Path("CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(
        rf"^## v{re.escape(version)}\s*\n(.*?)(?=^## v|\Z)", changelog, re.S | re.M
    )
    body = match.group(1).strip() if match else ""
    desc = re.sub(r"\s*\(#\d+\)$", "", subject.split(":", 1)[-1]).strip()
    return f"PowerPilot v{version}: {desc}", body


def main() -> None:
    tags = set(run("git", "tag", "--list").split())
    current = version_at("HEAD")
    created = 0
    for version, commit, subject in bumps():
        tag = f"v{version}"
        if tag in tags:
            continue
        name, body = release_text(version, subject)
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
            fh.write(body + "\n")
        run(
            "gh", "release", "create", tag,
            "--target", commit,
            "--title", name,
            "--notes-file", fh.name,
            "--latest=false",
        )
        print(f"created {tag} at {commit[:7]}: {name}")
        created += 1
    if created and current:
        run("gh", "release", "edit", f"v{current}", "--latest")
        print(f"marked v{current} as latest")
    print(f"{created} release(s) created")


if __name__ == "__main__":
    main()
