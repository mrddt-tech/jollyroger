#!/usr/bin/env python3
"""Apply local .jol patches to UTF-8 text files."""

from __future__ import annotations

import re
import stat
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


NEWLINE = re.compile(r"\r\n|\r|\n")
# A literal newline matches one complete line ending, never half of CRLF.
ANY_NEWLINE = r"(?:\r\n|\r(?!\n)|(?<!\r)\n)"
DOCUMENT = re.compile(
    r"---\n(.*?)\n---\n\s*\[find\](.*?)\[/find\]\s*"
    r"\[replace\](.*?)\[/replace\]\s*",
    re.DOTALL,
)


@dataclass(frozen=True)
class Patch:
    target: Path
    find: str
    replace: str


def load_patch(path: Path, project: Path) -> Patch:
    text = path.read_text(encoding="utf-8-sig")
    match = DOCUMENT.fullmatch(text)
    if match is None:
        raise ValueError("expected TOML front matter, [find], then [replace]")
    header, find, replace = match.groups()
    metadata = tomllib.loads(header)
    target = metadata.get("target")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("target must be a non-empty path")
    if "description" in metadata and not isinstance(metadata["description"], str):
        raise ValueError("description must be text")

    def body(block: str) -> str:
        return block.removeprefix("\n").removesuffix("\n")

    if not (find := body(find)):
        raise ValueError("[find] must not be empty")
    return Patch((project / Path(target).expanduser()).resolve(), find, body(replace))


def literal_match(needle: str, text: str) -> re.Match[str] | None:
    pattern = ANY_NEWLINE.join(map(re.escape, needle.split("\n")))
    return re.search(pattern, text)


def apply_patch(text: str, patch: Patch) -> tuple[str, bool]:
    """Replace the first exact match; leave other text and line endings alone."""
    old = literal_match(patch.find, text)
    new = literal_match(patch.replace, text) if patch.replace else None
    if new and (not old or (new.start() <= old.start() and old.end() <= new.end())):
        return text, False
    if old is None:
        raise ValueError("text not found in the target file")
    newline = NEWLINE.search(text)
    replacement = patch.replace.replace("\n", newline[0] if newline else "\n")
    return text[:old.start()] + replacement + text[old.end():], True


def patch_folders(root: Path) -> Iterator[tuple[Path, list[Path], OSError | None]]:
    """Visit folders in sorted depth-first order without following symlinks."""
    pending = [root] if root.exists() and not root.is_symlink() else []
    while pending:
        folder = pending.pop()
        try:
            entries = sorted(folder.iterdir())
        except OSError as exc:
            yield folder, [], exc
            continue
        files = [
            p for p in entries if p.suffix == ".jol" and not p.is_symlink() and p.is_file()
        ]
        marker = folder / ".atomic"
        if files or marker.is_symlink() or marker.exists():
            yield folder, files, None
        pending.extend(p for p in reversed(entries) if not p.is_symlink() and p.is_dir())


def atomic_members(folder: Path, files: list[Path]) -> set[str]:
    marker = folder / ".atomic"
    if marker.is_symlink():
        raise ValueError(".atomic must not be a symlink")
    if not marker.exists():
        return set()
    if not marker.is_file():
        raise ValueError(".atomic must be a regular file")
    names = {line.strip() for line in marker.read_text(encoding="utf-8-sig").splitlines() if line.strip()}
    available = {path.name for path in files}
    if unknown := names - available:
        raise ValueError(f".atomic entries must name local .jol files: {', '.join(sorted(unknown))}")
    return names or available


def report(base: Path, path: Path, icon: str, message: str) -> None:
    print(f"{icon} {path.relative_to(base).as_posix()}: {message}")


def apply_group(base: Path, project: Path, files: list[Path], *, atomic: bool) -> bool:
    targets: dict[tuple[int, int] | Path, Path] = {}
    originals: dict[Path, bytes] = {}
    staged: dict[Path, str] = {}
    results: list[tuple[Path, bool]] = []
    errors: list[tuple[Path, str]] = []

    for path in files:
        try:
            patch = load_patch(path, project)
            info = patch.target.stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"target is not a regular file: {patch.target}")
            identity = (info.st_dev, info.st_ino) if info.st_ino else patch.target
            target = targets.setdefault(identity, patch.target)
            if target not in staged:
                original = target.read_bytes()
                staged[target] = original.decode("utf-8")
                originals[target] = original
            staged[target], changed = apply_patch(staged[target], patch)
            results.append((path, changed))
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append((path, str(exc)))

    subject = files[0].parent / ".atomic" if atomic else files[0]
    if errors:
        for path, error in errors:
            report(base, path, "❌", f"{error} - skipped")
        if atomic:
            report(base, subject, "❌", "group skipped; no files written")
        return False

    attempted: list[Path] = []
    try:
        for target, text in staged.items():
            data = text.encode("utf-8")
            if data != originals[target]:
                attempted.append(target)
                target.write_bytes(data)
    except OSError as exc:
        # Include the failed write: it may have truncated or partly written the file.
        for target in reversed(attempted):
            try:
                if target.read_bytes() != originals[target]:
                    target.write_bytes(originals[target])
            except OSError as restore_error:
                report(base, subject, "❌", f"could not restore {target}: {restore_error}")
        report(base, subject, "❌", f"write failed: {exc}")
        return False

    for path, changed in results:
        report(base, path, "✅" if changed else "✓", "patched" if changed else "already patched")
    return True


def run(base: Path, project: Path) -> int:
    failed = False
    for name in ("shared", "private"):
        for folder, files, error in patch_folders(base / name):
            try:
                if error is not None:
                    raise error
                members = atomic_members(folder, files)
            except (OSError, ValueError) as exc:
                report(base, folder, "❌", f"{exc} - folder skipped")
                failed = True
                continue

            group = [path for path in files if path.name in members]
            for path in files:
                atomic = path.name in members
                if atomic and path != group[0]:
                    continue
                if not apply_group(base, project, group if atomic else [path], atomic=atomic):
                    failed = True
    return int(failed)


def main() -> int:
    return run(Path(__file__).resolve().parent, Path.cwd())


if __name__ == "__main__":
    raise SystemExit(main())
