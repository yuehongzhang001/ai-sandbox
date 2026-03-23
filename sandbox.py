#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import typer

app = typer.Typer(no_args_is_help=True)

META_DIR = ".meta"
INDEX_FILE = "index.json"
CONFIG_FILE = "config.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return f"sha256:{h.hexdigest()}"


def _read_json(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=True)
        f.write("\n")


def _find_sandbox_root(start: Path) -> Path:
    cur = start.resolve()
    while True:
        if (cur / META_DIR / INDEX_FILE).exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    raise typer.Exit(f"Sandbox not initialized. Run `sandbox init` first.")


def _load_index(root: Path) -> Dict[str, Any]:
    return _read_json(root / META_DIR / INDEX_FILE, {"entries": []})


def _save_index(root: Path, index: Dict[str, Any]) -> None:
    _write_json(root / META_DIR / INDEX_FILE, index)


def _load_config(root: Path) -> Dict[str, Any]:
    default = {"default_mode": "ask", "auto_watch_default": True}
    return _read_json(root / META_DIR / CONFIG_FILE, default)


def _save_config(root: Path, config: Dict[str, Any]) -> None:
    _write_json(root / META_DIR / CONFIG_FILE, config)


def _select_mode(config: Dict[str, Any]) -> str:
    default_mode = config.get("default_mode", "ask")
    if default_mode in ("link", "copy"):
        return default_mode
    while True:
        mode = typer.prompt("Select mode (link/copy)", default="copy").strip().lower()
        if mode in ("link", "copy"):
            return mode
        typer.echo("Invalid mode. Choose 'link' or 'copy'.")


def _validate_dest(dest: Optional[str]) -> Path:
    if dest is None or dest == "":
        return Path()
    p = Path(dest)
    if p.is_absolute():
        raise typer.Exit("Destination must be a relative path inside the sandbox root.")
    return p


def _sandbox_rel_path(path: str) -> Path:
    p = Path(path)
    if p.is_absolute():
        raise typer.Exit("Sandbox path must be relative to the sandbox root.")
    return p


def _add_entry(
    index: Dict[str, Any],
    entry: Dict[str, Any],
) -> None:
    entries: List[Dict[str, Any]] = index.get("entries", [])
    entries.append(entry)
    index["entries"] = entries


def _remove_existing_entry(index: Dict[str, Any], sandbox_path: Path) -> None:
    entries = index.get("entries", [])
    index["entries"] = [e for e in entries if e.get("sandbox_path") != str(sandbox_path)]


def _add_single_file(
    root: Path,
    index: Dict[str, Any],
    source: Path,
    sandbox_path: Path,
    final_mode: str,
) -> None:
    full_sandbox_path = root / sandbox_path
    full_sandbox_path.parent.mkdir(parents=True, exist_ok=True)

    if full_sandbox_path.exists():
        typer.confirm(f"Destination exists: {full_sandbox_path}. Overwrite?", abort=True)
        if full_sandbox_path.is_dir() and not full_sandbox_path.is_symlink():
            shutil.rmtree(full_sandbox_path)
        else:
            full_sandbox_path.unlink()
        _remove_existing_entry(index, sandbox_path)

    if final_mode == "link":
        try:
            os.symlink(source, full_sandbox_path)
        except OSError:
            try:
                os.link(source, full_sandbox_path)
            except OSError as exc:
                raise typer.Exit(f"Failed to link file: {exc}") from exc
        entry = {
            "sandbox_path": str(sandbox_path),
            "source_path": str(source.resolve()),
            "mode": "link",
            "hash": None,
            "last_sync_at": None,
            "status": "linked",
            "auto_watch": None,
        }
    else:
        shutil.copy2(source, full_sandbox_path)
        auto_watch = typer.confirm(
            f"Disable auto watch for this file? [{source.name}]",
            default=False,
        )
        entry = {
            "sandbox_path": str(sandbox_path),
            "source_path": str(source.resolve()),
            "mode": "copy",
            "hash": _sha256(full_sandbox_path),
            "last_sync_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "status": "clean",
            "auto_watch": not auto_watch,
        }

    _add_entry(index, entry)
    typer.echo(f"Added {source} -> {sandbox_path} ({final_mode})")


def _match_entry(entries: List[Dict[str, Any]], path: str) -> Dict[str, Any]:
    sandbox_rel = _sandbox_rel_path(path)
    sandbox_path = str(sandbox_rel)

    exact_matches = [e for e in entries if e.get("sandbox_path") == sandbox_path]
    if len(exact_matches) == 1:
        return exact_matches[0]
    if len(exact_matches) > 1:
        raise typer.Exit(f"Multiple entries found for: {sandbox_path}")

    if len(sandbox_rel.parts) == 1:
        name_matches = [
            e
            for e in entries
            if Path(str(e.get("sandbox_path", ""))).name == sandbox_rel.name
        ]
        if len(name_matches) == 1:
            return name_matches[0]
        if len(name_matches) > 1:
            matches = ", ".join(str(e["sandbox_path"]) for e in name_matches)
            raise typer.Exit(
                f"Multiple entries match filename {sandbox_rel.name}: {matches}"
            )

    raise typer.Exit(f"Entry not found: {sandbox_path}")


@app.command()
def init(
    path: Optional[Path] = typer.Option(
        None, "--path", help="Directory to initialize as sandbox."
    ),
    default_mode: Optional[str] = typer.Option(
        None, "--default-mode", help="Default mode: link, copy, or ask."
    ),
) -> None:
    root = (path or Path.cwd()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / META_DIR).mkdir(parents=True, exist_ok=True)

    if default_mode is None:
        mode = typer.prompt("Default mode (link/copy/ask)", default="ask").strip().lower()
    else:
        mode = default_mode.strip().lower()
    if mode not in ("link", "copy", "ask"):
        raise typer.Exit("Invalid default mode. Use link, copy, or ask.")

    _save_index(root, {"entries": []})
    _save_config(root, {"default_mode": mode, "auto_watch_default": True})
    typer.echo(f"Initialized sandbox at {root}")


@app.command()
def add(
    source: List[Path] = typer.Argument(..., exists=True, dir_okay=False),
    dest: Optional[str] = typer.Option(None, "--dest", help="Destination path under sandbox root."),
    mode: Optional[str] = typer.Option(None, "--mode", help="Mode: link or copy."),
) -> None:
    root = _find_sandbox_root(Path.cwd())
    config = _load_config(root)
    index = _load_index(root)

    final_mode = mode.strip().lower() if mode else _select_mode(config)
    if final_mode not in ("link", "copy"):
        raise typer.Exit("Invalid mode. Use link or copy.")

    dest_rel = _validate_dest(dest)
    dest_is_dir = bool(dest) and (
        dest.endswith("/") or dest.endswith(os.sep) or (root / dest_rel).is_dir()
    )
    sources = [s.resolve() for s in source]
    if not sources:
        raise typer.Exit("Provide at least one source file.")

    if len(sources) > 1 and dest_rel != Path() and not dest_is_dir:
        raise typer.Exit(
            "When adding multiple files, --dest must be a directory path. "
            "Use a trailing slash if the directory does not exist yet."
        )

    for src in sources:
        if dest_rel == Path():
            sandbox_path = Path(src.name)
        elif len(sources) == 1:
            sandbox_path = dest_rel
        else:
            sandbox_path = dest_rel / src.name
        _add_single_file(root, index, src, sandbox_path, final_mode)

    _save_index(root, index)


@app.command()
def link(
    source: List[Path] = typer.Argument(..., exists=True, dir_okay=False),
    dest: Optional[str] = typer.Option(None, "--dest", help="Destination path under sandbox root."),
) -> None:
    add(source=source, dest=dest, mode="link")


@app.command()
def copy(
    source: List[Path] = typer.Argument(..., exists=True, dir_okay=False),
    dest: Optional[str] = typer.Option(None, "--dest", help="Destination path under sandbox root."),
) -> None:
    add(source=source, dest=dest, mode="copy")


@app.command()
def list() -> None:
    root = _find_sandbox_root(Path.cwd())
    index = _load_index(root)
    entries: List[Dict[str, Any]] = index.get("entries", [])
    if not entries:
        typer.echo("No entries.")
        return
    for e in entries:
        mode = e.get("mode")
        status = e.get("status")
        sp = e.get("sandbox_path")
        src = e.get("source_path")
        typer.echo(f"{mode}\t{status}\t{sp}\t->\t{src}")


@app.command()
def sync(
    to_source: bool = typer.Option(False, "--to-source", help="Sync sandbox copy to source."),
    from_source: bool = typer.Option(False, "--from-source", help="Sync source to sandbox copy."),
    path: Optional[str] = typer.Option(
        None, "--path", help="Sandbox path under sandbox root to sync."
    ),
) -> None:
    if to_source == from_source:
        raise typer.Exit("Choose exactly one of --to-source or --from-source.")

    root = _find_sandbox_root(Path.cwd())
    index = _load_index(root)
    entries: List[Dict[str, Any]] = index.get("entries", [])

    target: Optional[str] = None
    if path:
        p = Path(path)
        if p.is_absolute():
            raise typer.Exit("Path must be relative to the sandbox root.")
        target = str(p)

    changed = 0
    for e in entries:
        if e.get("mode") != "copy":
            continue
        if target and e.get("sandbox_path") != target:
            continue

        sp = root / e["sandbox_path"]
        src = Path(e["source_path"])
        if to_source:
            if not sp.exists():
                typer.echo(f"Missing sandbox file: {sp}")
                continue
            shutil.copy2(sp, src)
            e["hash"] = _sha256(sp)
        else:
            if not src.exists():
                typer.echo(f"Missing source file: {src}")
                continue
            sp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, sp)
            e["hash"] = _sha256(sp)

        e["last_sync_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        e["status"] = "clean"
        changed += 1

    _save_index(root, index)
    typer.echo(f"Synced {changed} file(s).")


@app.command()
def move(
    from_sandbox: str = typer.Option(
        ..., "--from-sandbox", help="Path under sandbox root to adopt."
    ),
    mode: str = typer.Option(..., "--mode", help="Mode after move: link or copy."),
    to: Path = typer.Option(..., "--to", help="Target path in source project."),
) -> None:
    root = _find_sandbox_root(Path.cwd())
    index = _load_index(root)
    mode = mode.strip().lower()
    if mode not in ("link", "copy"):
        raise typer.Exit("Invalid mode. Use link or copy.")

    sandbox_rel = _sandbox_rel_path(from_sandbox)
    sandbox_abs = root / sandbox_rel
    if not sandbox_abs.exists():
        raise typer.Exit(f"Sandbox file not found: {sandbox_abs}")

    to = to.resolve()
    to.parent.mkdir(parents=True, exist_ok=True)

    if to.exists():
        raise typer.Exit(f"Target already exists: {to}")

    shutil.move(str(sandbox_abs), str(to))

    if mode == "link":
        try:
            os.symlink(to, sandbox_abs)
        except OSError:
            try:
                os.link(to, sandbox_abs)
            except OSError as exc:
                raise typer.Exit(f"Failed to link file: {exc}") from exc
        entry = {
            "sandbox_path": str(sandbox_rel),
            "source_path": str(to),
            "mode": "link",
            "hash": None,
            "last_sync_at": None,
            "status": "linked",
            "auto_watch": None,
        }
    else:
        shutil.copy2(to, sandbox_abs)
        entry = {
            "sandbox_path": str(sandbox_rel),
            "source_path": str(to),
            "mode": "copy",
            "hash": _sha256(sandbox_abs),
            "last_sync_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "status": "clean",
            "auto_watch": True,
        }

    _add_entry(index, entry)
    _save_index(root, index)
    typer.echo(f"Moved {sandbox_rel} -> {to} ({mode})")


@app.command()
def remove(
    paths: List[str] = typer.Argument(..., help="One or more paths under sandbox root to remove."),
) -> None:
    root = _find_sandbox_root(Path.cwd())
    index = _load_index(root)
    entries: List[Dict[str, Any]] = index.get("entries", [])
    entries_to_remove: List[Dict[str, Any]] = []
    sandbox_paths: List[str] = []

    for path in paths:
        matched = _match_entry(entries, path)
        entries_to_remove.append(matched)
        sandbox_paths.append(str(matched["sandbox_path"]))

    for sandbox_path in sandbox_paths:
        sandbox_abs = root / sandbox_path
        if sandbox_abs.exists():
            sandbox_abs.unlink()
        else:
            typer.echo(f"Missing sandbox file: {sandbox_abs}")

    index["entries"] = [e for e in entries if e not in entries_to_remove]
    _save_index(root, index)

    for sandbox_path in sandbox_paths:
        typer.echo(f"Removed {sandbox_path}")


if __name__ == "__main__":
    app()
