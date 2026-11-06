"""Create the project's GitHub labels and issues from docs/issues.json.

Prerequisites: install the GitHub CLI (https://cli.github.com), run `gh auth login`,
and run this from inside your cloned repo. ONE teammate runs it, ONCE.

    python scripts/create_issues.py --dry-run   # preview
    python scripts/create_issues.py             # create them
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
dry = "--dry-run" in sys.argv


def run(cmd: list[str]) -> None:
    if dry:
        print("DRY RUN:", " ".join(repr(c) if " " in c else c for c in cmd[:6]), "...")
        return
    subprocess.run(cmd, check=True)


def main() -> None:
    if not dry and not shutil.which("gh"):
        sys.exit("GitHub CLI (gh) not found. Install it from https://cli.github.com or create issues by hand from docs/TASKS.md")
    data = json.loads((ROOT / "docs" / "issues.json").read_text())
    for name, color in data["labels"].items():
        run(["gh", "label", "create", name, "--color", color, "--force"])
    for issue in data["issues"]:
        cmd = ["gh", "issue", "create", "--title", issue["title"], "--body", issue["body"]]
        for label in issue["labels"]:
            cmd += ["--label", label]
        run(cmd)
    print("Done." if not dry else "Dry run complete; nothing was created.")


if __name__ == "__main__":
    main()
