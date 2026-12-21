#!/usr/bin/env python3
"""A small terminal form for creating JSON manifests for files in a folder."""

import curses
import json
import os
import sys
from datetime import datetime
from pathlib import Path


USER_FIELDS = ("Title", "Description", "Creator", "Tags")
ASCII_RAMP = " .:-=+*#%@"


def manifest_path(source: Path) -> Path:
	return source.with_name(f"{source.stem}_manifest.json")


def file_list(folder: Path) -> list[Path]:
	try:
		return sorted(
			(p for p in folder.iterdir() if p.is_file() and not p.stem.endswith("_manifest")),
			key=lambda p: p.name.casefold(),
		)
	except OSError:
		return []


def metadata_for(path: Path) -> dict:
	stat = path.stat()
	return {
		"filename": path.name,
		"filepath": str(path.resolve()),
		"file_type": path.suffix,
		"size_bytes": stat.st_size,
		"modified": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
	}


def load_values(path: Path) -> dict:
	values = {name: "" for name in USER_FIELDS}
	sidecar = manifest_path(path)
	try:
		data = json.loads(sidecar.read_text(encoding="utf-8"))
		saved = data.get("fields", {})
		if isinstance(saved, dict):
			for name in USER_FIELDS:
				value = saved.get(name, "")
				values[name] = value if isinstance(value, str) else str(value)
	except (OSError, json.JSONDecodeError, AttributeError):
		pass
	return values


def draw_text(window, y: int, x: int, text: str, width: int, attr=0) -> None:
	height, screen_width = window.getmaxyx()
	if 0 <= y < height and x < screen_width and width > 0:
		try:
			window.addnstr(y, max(0, x), str(text).replace("\n", " "), min(width, screen_width - max(0, x)), attr)
		except curses.error:
			pass


def edit_text(window, label: str, original: str) -> str | None:
	"""Edit one field; Escape cancels and Enter accepts."""
	value = list(original)
	while True:
		window.erase()
		height, width = window.getmaxyx()
		draw_text(window, max(0, height // 2 - 1), 2, f"{label} (Enter saves, Esc cancels):", width - 4, curses.A_BOLD)
		start = max(0, len(value) - max(1, width - 5))
		shown = "".join(value[start:])
		draw_text(window, height // 2, 2, "> " + shown, width - 4, curses.A_REVERSE)
		window.move(height // 2, min(width - 1, 4 + len(shown)))
		window.refresh()
		key = window.get_wch()
		if key in ("\n", "\r", curses.KEY_ENTER):
			return "".join(value)
		if key == "\x1b":
			return None
		if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
			if value:
				value.pop()
		elif key == "\x15":  # Ctrl-U
			value.clear()
		elif isinstance(key, str) and key.isprintable():
			value.append(key)


def choose_folder(window) -> Path | None:
	current = str(Path.cwd())
	while True:
		window.erase()
		height, width = window.getmaxyx()
		draw_text(window, 1, 2, "JSON Manifest Form", width - 4, curses.A_BOLD)
		draw_text(window, 3, 2, "Enter the folder containing the files to describe.", width - 4)
		draw_text(window, 5, 2, "Folder path (Enter to open, Esc to quit):", width - 4)
		draw_text(window, 6, 2, current, width - 4, curses.A_REVERSE)
		window.move(6, min(width - 1, 2 + len(current)))
		window.refresh()
		key = window.get_wch()
		if key in ("\n", "\r", curses.KEY_ENTER):
			folder = Path(os.path.expanduser(current)).resolve()
			if folder.is_dir():
				return folder
			current = str(folder)
			draw_text(window, min(height - 2, 8), 2, "That folder does not exist. Try another path.", width - 4, curses.A_BOLD)
			window.refresh()
			curses.napms(1000)
		elif key == "\x1b":
			return None
		elif key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
			current = current[:-1]
		elif key == "\x15":
			current = ""
		elif isinstance(key, str) and key.isprintable():
			current += key


def thumbnail_lines(path: Path, max_width: int = 30, max_height: int = 12) -> list[str]:
	"""Return a compact grayscale ASCII preview when Pillow can read the file."""
	try:
		from PIL import Image  # Optional dependency; text-only mode still works without it.

		with Image.open(path) as image:
			image.thumbnail((max_width, max_height * 2))
			image = image.convert("L")
			pixels = image.load()
			ramp_max = len(ASCII_RAMP) - 1
			return [
				"".join(ASCII_RAMP[pixels[x, y] * ramp_max // 255] for x in range(image.width))
				for y in range(image.height)
			]
	except Exception:
		return ["(No image preview available)"]


def render(window, folder: Path, files: list[Path], index: int, values: dict, selected: int, notice: str) -> None:
	window.erase()
	height, width = window.getmaxyx()
	draw_text(window, 0, 0, f"JSON Manifest Form  |  {folder}", width, curses.A_BOLD)
	if not files:
		draw_text(window, 3, 2, "No files found in this folder.", width - 4)
		draw_text(window, height - 2, 0, "[Esc] Exit", width)
		window.refresh()
		return

	path = files[index]
	try:
		metadata = metadata_for(path)
	except OSError as exc:
		metadata = {"filename": path.name, "filepath": str(path), "file_type": path.suffix,
					"size_bytes": "Unavailable", "modified": str(exc)}
	split = max(28, width * 2 // 3)
	draw_text(window, 1, 0, f"File {index + 1} of {len(files)}: {path.name}", width, curses.A_BOLD)
	draw_text(window, 3, 1, "File information (automatic)", split - 2, curses.A_UNDERLINE)
	row = 4
	for label, key in (("Filename", "filename"), ("Path", "filepath"), ("Type", "file_type"),
					   ("Size", "size_bytes"), ("Modified", "modified")):
		draw_text(window, row, 1, f"{label}: {metadata[key]}", split - 3)
		row += 1

	draw_text(window, 10, 1, "Manifest fields (select and Enter to edit)", split - 2, curses.A_UNDERLINE)
	for field_index, name in enumerate(USER_FIELDS):
		y = 11 + field_index * 2
		if y >= height - 5:
			break
		attr = curses.A_REVERSE if selected == field_index else 0
		draw_text(window, y, 1, f"{name}:", 14, attr)
		value = values.get(name, "") or "(empty)"
		draw_text(window, y, 16, value, max(1, split - 18), attr)
	draw_text(window, split, 3, "Thumbnail", width - split - 1, curses.A_UNDERLINE)
	for offset, line in enumerate(thumbnail_lines(path, max(10, width - split - 3))):
		if 4 + offset >= height - 5:
			break
		draw_text(window, 4 + offset, split, line, width - split - 1)

	draw_text(window, height - 3, 0, "[←/P] Previous   [→/N] Next   [Enter] Edit   [S] Save   [Q] Exit", width)
	if notice:
		draw_text(window, height - 2, 0, notice, width, curses.A_BOLD)
	window.refresh()


def save_current(path: Path, values: dict) -> None:
	data = {"source": metadata_for(path), "fields": values}
	destination = manifest_path(path)
	destination.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(window) -> None:
	curses.curs_set(1)
	folder = choose_folder(window)
	if folder is None:
		return
	files = file_list(folder)
	if not files:
		render(window, folder, files, 0, {}, 0, "")
		window.get_wch()
		return

	index = 0
	values = load_values(files[index])
	saved_values = values.copy()
	selected = 0
	notice = ""
	while True:
		render(window, folder, files, index, values, selected, notice)
		key = window.get_wch()
		notice = ""
		if key in (curses.KEY_UP, "k"):
			selected = (selected - 1) % len(USER_FIELDS)
		elif key in (curses.KEY_DOWN, "j"):
			selected = (selected + 1) % len(USER_FIELDS)
		elif key in ("\n", "\r", curses.KEY_ENTER, "e"):
			edited = edit_text(window, USER_FIELDS[selected], values[USER_FIELDS[selected]])
			if edited is not None:
				values[USER_FIELDS[selected]] = edited
		elif key in ("s", "S"):
			try:
				save_current(files[index], values)
				saved_values = values.copy()
				notice = f"Saved {manifest_path(files[index]).name}"
			except (OSError, TypeError, ValueError) as exc:
				notice = f"Save failed: {exc}"
		elif key in (curses.KEY_RIGHT, "n", "N", "p", "P", curses.KEY_LEFT):
			direction = 1 if key in (curses.KEY_RIGHT, "n", "N") else -1
			if values != saved_values:
				answer = edit_text(window, "Unsaved changes: type y to discard, anything else to cancel", "")
				if answer is None or answer.strip().lower() != "y":
					continue
			index = (index + direction) % len(files)
			values = load_values(files[index])
			saved_values = values.copy()
		elif key in ("q", "Q", "\x1b"):
			if values != saved_values:
				answer = edit_text(window, "Unsaved changes: type y to exit, anything else to cancel", "")
				if answer is None or answer.strip().lower() != "y":
					continue
			return


def main() -> None:
	try:
		curses.wrapper(run)
	except KeyboardInterrupt:
		pass
	except curses.error as exc:
		print(f"Unable to start the terminal interface: {exc}", file=sys.stderr)


if __name__ == "__main__":
	main()
