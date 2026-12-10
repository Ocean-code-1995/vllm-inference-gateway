"""Generate or check the file tree in the contributor handbook."""

import argparse
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "docs/handbook/development/repository-structure.md"
MARKER = "<!-- generated tree -->\n"


def file_tree(root: Path) -> str:
    """Render the repository tree without traversing directory symlinks.

    Args:
        root: Repository working directory.
    Returns:
        An indented Markdown code block of paths visible to Git.
    """
    output = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
    )
    paths = sorted(Path(os.fsdecode(name)).parts for name in output.split(b"\0") if name)
    lines = ["```text", "."]
    previous: tuple[str, ...] = ()
    for parts in paths:
        path = root.joinpath(*parts)
        if not (path.is_file() or path.is_symlink()):
            continue
        for depth, name in enumerate(parts):
            if previous[:depth + 1] == parts[:depth + 1]:
                continue
            suffix = "/" if depth < len(parts) - 1 else ""
            lines.append("  " * (depth + 1) + name + suffix)
        previous = parts
    return "\n".join([*lines, "```", ""])


def main() -> int:
    """Refresh the generated section or check it for drift.

    Returns:
        Zero on success, one when the handbook needs an update.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    current = DOCUMENT.read_text(encoding="utf-8")
    introduction, marker, _ = current.partition(MARKER)
    if not marker:
        raise ValueError(f"Missing tree marker in {DOCUMENT}")
    expected = introduction + marker + file_tree(ROOT)
    if args.check and current != expected:
        print("Repository structure changed. Run make docs-structure and include the updated handbook.")
        return 1
    if not args.check:
        DOCUMENT.write_text(expected, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
