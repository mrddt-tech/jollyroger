# Jolly Roger

Jolly Roger applies exact text replacements to UTF-8 files in place. It needs Python 3.11+ and has no dependencies.

## Run it

Run `jollyroger` from the project you want to patch. To install the command on Unix, run this once from the Jolly Roger checkout (with `~/.local/bin` on your `PATH`):

```sh
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/jollyroger.py" "$HOME/.local/bin/jollyroger"
```

You can also run `python3 /path/to/jollyroger/jollyroger.py` without installing the command. Patch folders live **next to the script**, not the symlink; relative targets refer to the **directory you run it from**. Absolute paths and `~` also work.

Add a `.jol` file anywhere under `shared/` or `private/`. Only those two trees are scanned. Use `shared/` for patches you want to track or share; Git ignores the contents of `private/` by default. Review patches before sharing or running them: a patch can modify any target you can write to. The tool does not create backups, so use version control or keep a copy of important files.

```text
---
target = "src/settings.py"
description = "Turn off verbose logging by default"
---
[find]
VERBOSE = True
[/find]
[replace]
VERBOSE = False
[/replace]
```

The header uses TOML; `target` is required and `description` is optional. Tags can also be inline (`[find]old[/find]`). One newline immediately inside each tag is removed as formatting; add a blank line to include a leading or trailing newline in the patch. Everything else, including indentation, is literal. Use `[replace][/replace]` to delete text. Avoid putting the corresponding closing tag inside a block.

Only the first match is replaced. Matching treats LF, CRLF and CR as equivalent. Inserted text uses the target's first newline style (LF if it has no newlines); untouched text keeps its original bytes. If the replacement already covers the first match, or the find text is gone and the non-empty replacement is present, the patch is reported as already applied. Deletions and patches that overwrite each other's output cannot always be recognized on reruns.

## Atomic groups

Patches normally run independently. Put a `.atomic` file in a patch folder to make a group:

- Empty (or whitespace only): group all `.jol` files directly in that folder.
- Otherwise: group only the `.jol` filenames listed, one per line. An unknown name skips that folder's patches rather than silently dropping the grouping.

The marker never applies to subfolders. Jolly Roger checks the whole group before writing, with later patches seeing earlier changes in memory. If any patch cannot be applied, the group writes nothing. If a write fails, Jolly Roger attempts to restore the original contents and reports any restore failures. This is not crash-safe or isolated from other programs; don't edit targets concurrently.

`shared/` runs before `private/`. Each folder runs before its subfolders, with filenames and subfolders sorted by name. A group runs at its first member's position. Terminal statuses are `✅ patched`, `✓ already patched` and `❌` for skipped or failed work. The exit code is `1` if anything fails, otherwise `0`.

## Test

Run `python -m unittest discover -s tests -v`. Test fixtures are created under `./temp` and cleaned up after each test.

Patch tests live in `tests/` folders next to their patches and use the shared helper at `tests/read-jol.mjs` in the project root. Run them with Node 22.13+ and `python3` on `PATH`:

```sh
node --test shared/pi/tests/test-extension-labels.mjs
node --test private/pi/agent-dir/tests/test-agent-dir-save.mjs
```

The extension-labels tests read the Pi checkout at `~/src/pi-mono`; set `PI_MONO_ROOT` to use another checkout. The agent settings tests skip any missing private patch.
