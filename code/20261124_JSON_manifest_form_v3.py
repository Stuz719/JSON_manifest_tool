#!/usr/bin/env python3
"""A small desktop form for creating JSON manifests for files in a folder."""

import importlib
import json
import os
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk


AUTO_FIELDS = ("Filename", "Format", "Created", "Modified", "Captured")
VIDEO_FIELDS = ("Start timestamp", "End timestamp")
FIELD_ORDER = (
	"Filename", "Format", "Start timestamp", "End timestamp", "Title", "Created",
	"Modified", "Captured", "Source", "Class", "Short description",
	"Long description", "Provenance", "Confidence", "Verified", "Verified by",
	"Date verified",
)
IMAGE_EXTENSIONS = {".bmp", ".gif", ".ico", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
VIDEO_EXTENSIONS = {".3gp", ".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".webm", ".wmv"}
TEXT_EXTENSIONS = {
	".cfg", ".conf", ".csv", ".html", ".ini", ".json", ".log", ".md",
	".rst", ".text", ".toml", ".tsv", ".txt", ".xml", ".yaml", ".yml",
}
PDF_EXTENSIONS = {".pdf"}
PREVIEW_SIZE = (640, 420)


def manifest_path(source: Path) -> Path:
	return source.with_name(f"{source.stem}_manifest.json")


def file_list(folder: Path) -> list[Path]:
	return sorted(
		(
			path for path in folder.iterdir()
			if path.is_file()
			and not path.stem.casefold().endswith("_manifest")
		),
		key=lambda path: path.name.casefold(),
	)


def datetime_text(timestamp: float) -> str:
	return datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds")


def metadata_for(path: Path) -> dict:
	stat = path.stat()
	created_timestamp = getattr(stat, "st_birthtime", None)
	if created_timestamp is None and os.name == "nt":
		created_timestamp = stat.st_ctime
	return {
		"filename": path.name,
		"filepath": str(path.resolve()),
		"file_type": path.suffix,
		"size_bytes": stat.st_size,
		"created": datetime_text(created_timestamp) if created_timestamp is not None else None,
		"modified": datetime_text(stat.st_mtime),
	}


def load_values(path: Path) -> dict[str, object]:
	metadata = metadata_for(path)
	values: dict[str, object] = {
		"Filename": metadata["filename"],
		"Format": path.suffix.lstrip(".").upper(),
		"Created": metadata["created"],
		"Modified": metadata["modified"],
		"Captured": datetime.now().astimezone().isoformat(timespec="seconds"),
		"Title": "",
		"Source": "",
		"Class": "",
		"Short description": "",
		"Long description": "",
		"Provenance": "",
		"Confidence": 0,
		"Verified": False,
		"Verified by": "",
		"Date verified": "",
		"Start timestamp": "",
		"End timestamp": "",
	}
	is_video = path.suffix.casefold() in VIDEO_EXTENSIONS
	values = {
		name: values[name]
		for name in FIELD_ORDER
		if name not in VIDEO_FIELDS or is_video
	}
	try:
		data = json.loads(manifest_path(path).read_text(encoding="utf-8"))
		saved = data.get("fields", {})
		if isinstance(saved, dict):
			for name in values:
				if name not in {"Filename", "Format", "Created", "Modified"} and name in saved:
					values[name] = saved[name]
	except (OSError, json.JSONDecodeError, AttributeError):
		pass
	return values


def save_current(path: Path, values: dict[str, object]) -> None:
	data = {"source": metadata_for(path), "fields": values}
	manifest_path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class ManifestForm:
	def __init__(self, root: tk.Tk, folder: Path, files: list[Path]) -> None:
		self.root = root
		self.folder = folder
		self.files = files
		self.current_path: Path | None = None
		self.preview_image = None
		self.field_vars = {
			name: tk.StringVar()
			for name in FIELD_ORDER
			if name not in {"Verified", "Short description", "Long description"}
		}
		self.verified_var = tk.BooleanVar(value=False)
		self.text_widgets: dict[str, tk.Text] = {}
		self.video_field_widgets: list[tuple[ttk.Label, tk.Widget]] = []
		self.current_values: dict[str, object] = {}

		root.title("JSON Manifest Form")
		root.geometry("1100x900")
		root.minsize(800, 650)
		self._build_widgets()
		for index, path in enumerate(files):
			has_manifest = manifest_path(path).is_file()
			self.file_tree.insert(
				"",
				tk.END,
				iid=str(index),
				values=("✓" if has_manifest else "", path.name),
				tags=("manifest_exists",) if has_manifest else (),
			)
		if files:
			self.file_tree.selection_set("0")
			self.file_tree.focus("0")
			self._select_file()
		else:
			self._show_message("No files found in this folder.")
		self._update_navigation_buttons(0)

	def _build_widgets(self) -> None:
		self.root.columnconfigure(1, weight=1)
		self.root.rowconfigure(0, weight=1)

		sidebar = ttk.Frame(self.root, padding=8)
		sidebar.grid(row=0, column=0, sticky="nsew")
		sidebar.columnconfigure(0, weight=1)
		sidebar.rowconfigure(1, weight=1)
		ttk.Label(sidebar, text="Files in folder", font=("", 11, "bold")).grid(row=0, column=0, sticky="w")
		self.file_tree = ttk.Treeview(sidebar, columns=("manifest", "filename"), show="headings", selectmode="browse")
		self.file_tree.heading("manifest", text="Manifest")
		self.file_tree.heading("filename", text="Filename")
		self.file_tree.column("manifest", width=58, minwidth=58, stretch=False, anchor="center")
		self.file_tree.column("filename", width=230, minwidth=120, anchor="w")
		self.file_tree.tag_configure("manifest_exists", foreground="#168000")
		self.file_tree.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
		self.file_tree.bind("<<TreeviewSelect>>", self._select_file)
		self.file_tree.bind("<Double-1>", self._on_file_double_click)
		scrollbar = ttk.Scrollbar(sidebar, orient="vertical", command=self.file_tree.yview)
		scrollbar.grid(row=1, column=1, sticky="ns", pady=(6, 0))
		self.file_tree.configure(yscrollcommand=scrollbar.set)
		navigation = ttk.Frame(sidebar)
		navigation.grid(row=2, column=0, sticky="ew", pady=(8, 0))
		navigation.columnconfigure(0, weight=1)
		navigation.columnconfigure(1, weight=1)
		self.previous_button = ttk.Button(navigation, text="Previous", command=lambda: self._move_selection(-1))
		self.previous_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
		self.next_button = ttk.Button(navigation, text="Next", command=lambda: self._move_selection(1))
		self.next_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
		ttk.Label(sidebar, text=str(self.folder), wraplength=250).grid(row=3, column=0, sticky="w", pady=(8, 0))

		content = ttk.Frame(self.root, padding=10)
		content.grid(row=0, column=1, sticky="nsew")
		content.columnconfigure(0, weight=1)
		content.rowconfigure(1, weight=1)

		self.file_title = ttk.Label(content, text="Select a file", font=("", 13, "bold"))
		self.file_title.grid(row=0, column=0, sticky="w", pady=(0, 8))
		self.preview_frame = ttk.LabelFrame(content, text="Preview", padding=8)
		self.preview_frame.grid(row=1, column=0, sticky="nsew", pady=(0, 8))
		self.preview_frame.rowconfigure(0, weight=1)
		self.preview_frame.columnconfigure(0, weight=1)
		self.preview_label = ttk.Label(self.preview_frame, anchor="center", justify="center")
		self.preview_label.grid(row=0, column=0, sticky="nsew")

		self.metadata_label = ttk.Label(content, text="", justify="left")
		self.metadata_label.grid(row=2, column=0, sticky="ew", pady=(0, 8))

		fields = ttk.LabelFrame(content, text="Manifest fields", padding=8)
		fields.grid(row=3, column=0, sticky="nsew")
		fields.columnconfigure(0, weight=1)
		fields.rowconfigure(0, weight=1)
		self.fields_canvas = tk.Canvas(fields, height=360, highlightthickness=0)
		self.fields_canvas.grid(row=0, column=0, sticky="nsew")
		fields_scrollbar = ttk.Scrollbar(fields, orient="vertical", command=self.fields_canvas.yview)
		fields_scrollbar.grid(row=0, column=1, sticky="ns")
		self.fields_canvas.configure(yscrollcommand=fields_scrollbar.set)
		self.field_inner = ttk.Frame(self.fields_canvas)
		self.field_window = self.fields_canvas.create_window((0, 0), window=self.field_inner, anchor="nw")
		self.field_inner.bind("<Configure>", self._update_scrollregion)
		self.fields_canvas.bind("<Configure>", self._resize_field_window)
		self.field_inner.columnconfigure(1, weight=1)

		for row, name in enumerate(FIELD_ORDER):
			label = ttk.Label(self.field_inner, text=f"{name}:")
			label.grid(row=row, column=0, sticky="nw", padx=(0, 8), pady=3)
			if name in AUTO_FIELDS:
				widget = ttk.Entry(self.field_inner, textvariable=self.field_vars[name], state="readonly")
			elif name == "Verified":
				widget = ttk.Checkbutton(self.field_inner, variable=self.verified_var)
			elif name in {"Short description", "Long description"}:
				widget = tk.Text(self.field_inner, height=2 if name == "Short description" else 4, wrap="word")
				self.text_widgets[name] = widget
			else:
				widget = ttk.Entry(self.field_inner, textvariable=self.field_vars[name])
			widget.grid(row=row, column=1, sticky="ew", pady=3)
			if name in VIDEO_FIELDS:
				self.video_field_widgets.append((label, widget))
				label.grid_remove()
				widget.grid_remove()

		actions = ttk.Frame(content)
		actions.grid(row=4, column=0, sticky="ew", pady=(8, 0))
		self.status = ttk.Label(actions, text="", wraplength=650)
		self.status.pack(side="left", fill="x", expand=True)
		ttk.Button(actions, text="Save manifest", command=self._save).pack(side="right")

	def _update_scrollregion(self, event: tk.Event) -> None:
		if event.widget is self.field_inner:
			self.fields_canvas.configure(scrollregion=self.fields_canvas.bbox("all"))

	def _resize_field_window(self, event: tk.Event) -> None:
		if event.widget is self.fields_canvas:
			self.fields_canvas.itemconfigure(self.field_window, width=event.width)

	def _select_file(self, event: tk.Event | None = None) -> None:
		if event is not None and event.widget != self.file_tree:
			return
		selection = self.file_tree.selection()
		if not selection:
			return
		index = int(selection[0])
		self.current_path = self.files[index]
		self.file_title.configure(text=self.current_path.name)
		self.current_values = load_values(self.current_path)
		for name, variable in self.field_vars.items():
			value = self.current_values.get(name, "")
			variable.set("Unavailable" if name == "Created" and value is None else str(value))
		for name, widget in self.text_widgets.items():
			widget.delete("1.0", tk.END)
			widget.insert("1.0", str(self.current_values.get(name, "")))
		verified = self.current_values.get("Verified", False)
		self.verified_var.set(
			verified if isinstance(verified, bool) else str(verified).strip().casefold() == "true"
		)
		for label, widget in self.video_field_widgets:
			if self.current_path.suffix.casefold() in VIDEO_EXTENSIONS:
				label.grid()
				widget.grid()
			else:
				label.grid_remove()
				widget.grid_remove()
		self._update_navigation_buttons(index)
		self._show_metadata(self.current_path)
		self._show_preview(self.current_path)
		self.status.configure(text="")

	def _on_file_double_click(self, event: tk.Event) -> None:
		item = self.file_tree.identify_row(event.y)
		if item:
			self.file_tree.selection_set(item)
			self.file_tree.focus(item)
			self._select_file()

	def _move_selection(self, offset: int) -> None:
		selection = self.file_tree.selection()
		if not selection:
			return
		index = max(0, min(len(self.files) - 1, int(selection[0]) + offset))
		item = str(index)
		self.file_tree.selection_set(item)
		self.file_tree.focus(item)
		self.file_tree.see(item)
		self._select_file()

	def _update_navigation_buttons(self, index: int) -> None:
		self.previous_button.configure(state="normal" if index > 0 else "disabled")
		self.next_button.configure(state="normal" if index < len(self.files) - 1 else "disabled")

	def _show_metadata(self, path: Path) -> None:
		try:
			metadata = metadata_for(path)
		except OSError as exc:
			self.metadata_label.configure(text=f"Unable to read file metadata: {exc}")
			return
		self.metadata_label.configure(
			text=(
				f"Size: {metadata['size_bytes']:,} bytes\nPath: {metadata['filepath']}"
			)
		)

	def _clear_preview(self) -> None:
		for child in self.preview_frame.winfo_children():
			child.destroy()
		self.preview_image = None

	def _show_message(self, message: str) -> None:
		self._clear_preview()
		ttk.Label(self.preview_frame, text=message, wraplength=580, justify="center").grid(
			row=0, column=0, sticky="nsew"
		)

	def _show_image(self, image) -> None:
		try:
			from PIL import ImageOps, ImageTk
		except ImportError:
			self._show_message("Image thumbnails require Pillow. Install it with: pip install Pillow")
			return

		thumbnail = ImageOps.contain(image, PREVIEW_SIZE)
		self.preview_image = ImageTk.PhotoImage(thumbnail)
		self._clear_preview()
		self.preview_label = ttk.Label(self.preview_frame, image=self.preview_image, anchor="center")
		self.preview_label.grid(row=0, column=0, sticky="nsew")

	def _show_preview(self, path: Path) -> None:
		suffix = path.suffix.casefold()
		if suffix in IMAGE_EXTENSIONS:
			self._show_image_preview(path)
		elif suffix in VIDEO_EXTENSIONS:
			self._show_video_preview(path)
		elif suffix in PDF_EXTENSIONS:
			self._show_pdf_preview(path)
		elif suffix in TEXT_EXTENSIONS:
			self._show_text_preview(path)
		else:
			self._show_message("Preview is not available for this file type.")

	def _show_image_preview(self, path: Path) -> None:
		try:
			from PIL import Image

			with Image.open(path) as image:
				image.load()
				self._show_image(image.copy())
		except ImportError:
			self._show_message("Image thumbnails require Pillow. Install it with: pip install Pillow")
		except (OSError, ValueError) as exc:
			self._show_message(f"Unable to preview this image: {exc}")

	def _show_video_preview(self, path: Path) -> None:
		try:
			cv2 = importlib.import_module("cv2")
		except ImportError:
			self._show_message("Video thumbnails require OpenCV. Install it with: pip install opencv-python")
			return
		capture = cv2.VideoCapture(str(path))
		try:
			if not capture.isOpened():
				self._show_message("Unable to open this video.")
				return
			success, frame = capture.read()
		finally:
			capture.release()
		if not success:
			self._show_message("Unable to read a thumbnail frame from this video.")
			return
		try:
			from PIL import Image
		except ImportError:
			self._show_message("Video thumbnails require Pillow. Install it with: pip install Pillow")
			return

		self._show_image(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))

	def _show_pdf_preview(self, path: Path) -> None:
		try:
			fitz = importlib.import_module("fitz")
		except ImportError:
			self._show_message("PDF thumbnails require PyMuPDF. Install it with: pip install PyMuPDF")
			return
		try:
			with fitz.open(path) as document:
				if not document.page_count:
					self._show_message("This PDF has no pages to preview.")
					return
				page = document.load_page(0)
				if page.rect.width <= 0 or page.rect.height <= 0:
					self._show_message("The first PDF page has no previewable area.")
					return
				scale = min(PREVIEW_SIZE[0] / page.rect.width, PREVIEW_SIZE[1] / page.rect.height, 1.5)
				pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
			try:
				from PIL import Image
			except ImportError:
				self._show_message("PDF thumbnails require Pillow. Install it with: pip install Pillow")
				return

			self._show_image(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
		except (OSError, RuntimeError, ValueError) as exc:
			self._show_message(f"Unable to preview this PDF: {exc}")

	def _show_text_preview(self, path: Path) -> None:
		try:
			content = path.read_text(encoding="utf-8", errors="replace")[:8000]
		except OSError as exc:
			self._show_message(f"Unable to preview this document: {exc}")
			return
		self._clear_preview()
		text = scrolledtext.ScrolledText(self.preview_frame, wrap="word", height=12)
		text.grid(row=0, column=0, sticky="nsew")
		text.insert("1.0", content)
		text.configure(state="disabled")

	def _save(self) -> None:
		if self.current_path is None:
			return
		values = dict(self.current_values)
		for name, variable in self.field_vars.items():
			if name not in AUTO_FIELDS:
				values[name] = variable.get()
		for name, widget in self.text_widgets.items():
			values[name] = widget.get("1.0", "end-1c")
		try:
			values["Confidence"] = int(str(values["Confidence"]).strip())
		except (KeyError, ValueError):
			messagebox.showerror("Invalid confidence", "Confidence must be an integer.", parent=self.root)
			return
		values["Verified"] = self.verified_var.get()
		verified_date = str(values.get("Date verified", "")).strip()
		if verified_date:
			try:
				datetime.fromisoformat(verified_date)
			except ValueError:
				messagebox.showerror(
					"Invalid date verified",
					"Enter Date verified as an ISO 8601 date/time, for example 2026-11-24T16:30:00+00:00.",
					parent=self.root,
				)
				return
			values["Date verified"] = verified_date
		try:
			save_current(self.current_path, values)
		except (OSError, TypeError, ValueError) as exc:
			messagebox.showerror("Save failed", str(exc), parent=self.root)
			return
		index = self.files.index(self.current_path)
		self.file_tree.item(
			str(index),
			values=("✓", self.current_path.name),
			tags=("manifest_exists",),
		)
		self.status.configure(text=f"Saved {manifest_path(self.current_path).name}")


def main() -> None:
	root = tk.Tk()
	root.withdraw()
	folder_name = filedialog.askdirectory(title="Choose a folder to describe")
	if not folder_name:
		root.destroy()
		return
	folder = Path(folder_name)
	try:
		files = file_list(folder)
	except OSError as exc:
		messagebox.showerror("Unable to read folder", str(exc), parent=root)
		root.destroy()
		return
	root.deiconify()
	ManifestForm(root, folder, files)
	root.mainloop()


if __name__ == "__main__":
	main()
