#!/usr/bin/env python3
# Copyright (C) 2026 Re1mon
#
# This file is part of HOS_PDFArtworkExtractor.
# HOS_PDFArtworkExtractor is free software: you can redistribute it and/or modify it under
# the terms of the GNU Affero General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.
#
# HOS_PDFArtworkExtractor is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU Affero General Public License for
# more details.

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = SCRIPT_DIR / "config.txt"
HEADER_PATH = SCRIPT_DIR / "header.txt"
VENDOR_DIR = SCRIPT_DIR / "vendor"
if VENDOR_DIR.is_dir():
    sys.path.insert(0, str(VENDOR_DIR))

from pypdf import PdfReader
from PIL import Image


DEFAULTS = {
    "input_folder": "input",
    "output_folder": "output",
    "ghostscript_path": "ghostscript/bin/gswin64c.exe",
    "dpi": "150",
    "recursive": "false",
    "include_patterns": "*.pdf",
    "exclude_patterns": "",
    "skip_existing": "true",
    "overwrite_existing": "false",
    "detect_incomplete": "true",
    "force_rerender": "false",
    "workers": "2",
    "keep_only_pages_with_images": "true",
    "minimum_image_bytes": "1024",
    "detection_mode": "visual",
    "detection_preset": "photos",
    "preview_dpi": "36",
    "visual_min_ink_ratio": "0.10",
    "visual_min_color_ratio": "0.015",
    "visual_min_artwork_tiles": "2",
    "short_output_names": "true",
    "max_output_name_length": "64",
}


@dataclass
class Settings:
    input_folder: Path
    output_folder: Path
    ghostscript_path: Path
    dpi: int
    recursive: bool
    include_patterns: list[str]
    exclude_patterns: list[str]
    skip_existing: bool
    overwrite_existing: bool
    detect_incomplete: bool
    force_rerender: bool
    workers: int
    keep_only_pages_with_images: bool
    minimum_image_bytes: int
    detection_mode: str
    detection_preset: str
    preview_dpi: int
    visual_min_ink_ratio: float
    visual_min_color_ratio: float
    visual_min_artwork_tiles: int
    short_output_names: bool
    max_output_name_length: int


def parse_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def split_patterns(value: str) -> list[str]:
    return [p.strip().lower() for p in value.replace(";", ",").split(",") if p.strip()]


def read_config() -> dict[str, str]:
    values = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        for line_number, raw_line in enumerate(CONFIG_PATH.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().lower()
            if key in values:
                values[key] = value.strip()
            else:
                print(f"Warning: unknown config key on line {line_number}: {key}")
    return values


def make_settings(values: dict[str, str]) -> Settings:
    ghostscript_value = Path(values["ghostscript_path"]).expanduser()
    if not ghostscript_value.is_absolute():
        ghostscript_value = (SCRIPT_DIR / ghostscript_value).resolve()
    return Settings(
        input_folder=(SCRIPT_DIR / values["input_folder"]).resolve()
        if not Path(values["input_folder"]).is_absolute()
        else Path(values["input_folder"]).resolve(),
        output_folder=(SCRIPT_DIR / values["output_folder"]).resolve()
        if not Path(values["output_folder"]).is_absolute()
        else Path(values["output_folder"]).resolve(),
        ghostscript_path=ghostscript_value,
        dpi=int(values["dpi"]),
        recursive=parse_bool(values["recursive"]),
        include_patterns=split_patterns(values["include_patterns"]),
        exclude_patterns=split_patterns(values["exclude_patterns"]),
        skip_existing=parse_bool(values["skip_existing"]),
        overwrite_existing=parse_bool(values["overwrite_existing"]),
        detect_incomplete=parse_bool(values["detect_incomplete"]),
        force_rerender=parse_bool(values["force_rerender"]),
        workers=int(values["workers"]),
        keep_only_pages_with_images=parse_bool(values["keep_only_pages_with_images"]),
        minimum_image_bytes=int(values["minimum_image_bytes"]),
        detection_mode=values["detection_mode"].strip().lower(),
        detection_preset=values["detection_preset"].strip().lower(),
        preview_dpi=int(values["preview_dpi"]),
        visual_min_ink_ratio=float(values["visual_min_ink_ratio"]),
        visual_min_color_ratio=float(values["visual_min_color_ratio"]),
        visual_min_artwork_tiles=int(values["visual_min_artwork_tiles"]),
        short_output_names=parse_bool(values["short_output_names"]),
        max_output_name_length=int(values["max_output_name_length"]),
    )


PRESETS = {
    "photos": {
        "detection_mode": "visual",
        "preview_dpi": 36,
        "visual_min_ink_ratio": 0.18,
        "visual_min_color_ratio": 0.010,
        "visual_min_artwork_tiles": 2,
    },
    "paintings": {
        "detection_mode": "visual",
        "preview_dpi": 36,
        "visual_min_ink_ratio": 0.12,
        "visual_min_color_ratio": 0.008,
        "visual_min_artwork_tiles": 2,
    },
    "pencil_charcoal": {
        "detection_mode": "visual",
        "preview_dpi": 48,
        "visual_min_ink_ratio": 0.07,
        "visual_min_color_ratio": 0.001,
        "visual_min_artwork_tiles": 2,
    },
    "sketches": {
        "detection_mode": "visual",
        "preview_dpi": 48,
        "visual_min_ink_ratio": 0.04,
        "visual_min_color_ratio": 0.001,
        "visual_min_artwork_tiles": 1,
    },
    "all": {
        "detection_mode": "all",
    },
    "embedded": {
        "detection_mode": "embedded",
    },
}


def apply_preset(settings: Settings, preset_name: str) -> Settings:
    preset_name = preset_name.strip().lower()
    if preset_name not in PRESETS:
        choices = ", ".join(sorted(PRESETS))
        raise RuntimeError(f"Unknown preset '{preset_name}'. Choose: {choices}")
    return replace(settings, detection_preset=preset_name, **PRESETS[preset_name])


def postscript_path(path: Path) -> str:
    value = path.as_posix()
    return value.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def output_folder_name(pdf_path: Path, settings: Settings) -> str:
    name = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", pdf_path.stem).strip(" .")
    if not name:
        name = "PDF"
    if not settings.short_output_names:
        return name
    limit = max(settings.max_output_name_length, 16)
    if len(name) <= limit:
        return name
    digest = hashlib.sha1(pdf_path.as_posix().encode("utf-8")).hexdigest()[:8]
    return f"{name[:limit - 9].rstrip(' ._-')}_{digest}"


def get_page_count(settings: Settings, pdf_path: Path) -> int:
    expression = f"({postscript_path(pdf_path)}) (r) file runpdfbegin pdfpagecount = quit"
    result = subprocess.run(
        [
            str(settings.ghostscript_path),
            "-q",
            "-dNOSAFER",
            "-dNODISPLAY",
            "-c",
            expression,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Ghostscript page-count failed for {pdf_path.name}\n{result.stdout}{result.stderr}")
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError(f"Ghostscript returned no page count for {pdf_path}")
    page_count = int(lines[-1])
    if page_count < 1:
        raise RuntimeError(f"Invalid page count for {pdf_path}: {page_count}")
    return page_count


def raw_image_stream_size(image_object) -> int:
    if "/Length" not in image_object or image_object.get("/Length") is None:
        # Some compressed streams, including JBIG2 images, do not expose a
        # usable decoded length here. The object itself is still evidence of
        # an embedded image, so treat it as meeting the threshold without
        # decoding it.
        return 2**63 - 1
    try:
        return int(image_object.get("/Length"))
    except (TypeError, ValueError):
        return 0


def resources_contain_image(resources, minimum_bytes: int, visited: set[int] | None = None) -> bool:
    if resources is None:
        return False
    if visited is None:
        visited = set()

    resources = resources.get_object()
    marker = id(resources)
    if marker in visited:
        return False
    visited.add(marker)

    xobjects = resources.get("/XObject")
    if not xobjects:
        return False

    for reference in xobjects.values():
        xobject = reference.get_object()
        subtype = xobject.get("/Subtype")

        if subtype == "/Image":
            if raw_image_stream_size(xobject) >= minimum_bytes:
                return True
            continue

        if subtype == "/Form" and resources_contain_image(
            xobject.get("/Resources"),
            minimum_bytes,
            visited,
        ):
            return True

    return False


def inspect_pdf_images(settings: Settings, pdf_path: Path) -> tuple[int, list[int]]:
    reader = PdfReader(str(pdf_path), strict=False)
    page_count = len(reader.pages)
    selected_pages = []

    for source_page, page in enumerate(reader.pages, start=1):
        if not settings.keep_only_pages_with_images:
            selected_pages.append(source_page)
            continue

        has_usable_image = resources_contain_image(
            page.get("/Resources"),
            settings.minimum_image_bytes,
        )
        if has_usable_image:
            selected_pages.append(source_page)

    return page_count, selected_pages


def discover_pdfs(settings: Settings, sources: list[Path]) -> list[Path]:
    roots = sources or [settings.input_folder]
    result = []
    for root in roots:
        root = root.expanduser().resolve()
        if not root.exists():
            raise RuntimeError(f"Drag-and-drop source does not exist: {root}")
        if root.is_file():
            candidates = [root]
            base = root.parent
        else:
            iterator = root.rglob("*") if settings.recursive else root.glob("*")
            candidates = iterator
            base = root
        for path in candidates:
            if not path.is_file() or path.suffix.lower() != ".pdf":
                continue
            relative_name = path.relative_to(base).as_posix().lower()
            filename = path.name.lower()
            if settings.include_patterns and not any(
                fnmatch.fnmatch(filename, pattern) or fnmatch.fnmatch(relative_name, pattern)
                for pattern in settings.include_patterns
            ):
                continue
            if any(
                fnmatch.fnmatch(filename, pattern) or fnmatch.fnmatch(relative_name, pattern)
                for pattern in settings.exclude_patterns
            ):
                continue
            result.append(path)

    unique = {}
    for path in sorted(set(result)):
        key = path.stem.casefold()
        if key in unique and unique[key] != path:
            raise RuntimeError(
                "Duplicate PDF names would share one output folder:\n"
                f"  {unique[key]}\n  {path}\n"
                "Rename one file or process them separately."
            )
        unique[key] = path
    return list(unique.values())


def render_page(
    settings: Settings,
    pdf_path: Path,
    output_path: Path,
    source_page: int,
    dpi: int | None = None,
) -> None:
    render_dpi = dpi if dpi is not None else settings.dpi
    with tempfile.NamedTemporaryFile(
        prefix="hos_pdf_render_",
        suffix=".png",
        delete=False,
    ) as temporary_file:
        temporary_output = Path(temporary_file.name)
    temporary_output.unlink(missing_ok=True)

    result = subprocess.run(
        [
            str(settings.ghostscript_path),
            "-q",
            "-dNOSAFER",
            "-dBATCH",
            "-dNOPAUSE",
            "-sDEVICE=png16m",
            f"-r{render_dpi}",
            f"-dFirstPage={source_page}",
            f"-dLastPage={source_page}",
            f"-sOutputFile={temporary_output.as_posix()}",
            pdf_path.as_posix(),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Render failed for page {source_page} of {pdf_path.name}\n{result.stdout}{result.stderr}")
    if not temporary_output.is_file() or temporary_output.stat().st_size == 0:
        raise RuntimeError(
            f"PNG was not created or is empty for source page {source_page}"
        )

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(temporary_output, output_path)
    finally:
        temporary_output.unlink(missing_ok=True)

    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"Final PNG was not created: {output_path.name}")


def visual_page_has_artwork(settings: Settings, preview_path: Path) -> bool:
    with Image.open(preview_path) as source:
        image = source.convert("RGB")
        image.thumbnail((512, 512))
        width, height = image.size
        pixels = list(image.getdata())

        non_white = 0
        colorful = 0
        for red, green, blue in pixels:
            if min(red, green, blue) < 245:
                non_white += 1
            if max(red, green, blue) - min(red, green, blue) >= 18:
                colorful += 1

        total = max(len(pixels), 1)
        page_ink_ratio = non_white / total
        page_color_ratio = colorful / total

        # A page with a meaningful amount of color is a strong artwork signal.
        if page_color_ratio >= settings.visual_min_color_ratio:
            return True

        # For grayscale drawings, look for several tiles with substantial,
        # non-white coverage rather than isolated text strokes.
        tile_width = max(width // 4, 1)
        tile_height = max(height // 4, 1)
        artwork_tiles = 0
        for tile_y in range(4):
            for tile_x in range(4):
                left = tile_x * tile_width
                top = tile_y * tile_height
                right = width if tile_x == 3 else min((tile_x + 1) * tile_width, width)
                bottom = height if tile_y == 3 else min((tile_y + 1) * tile_height, height)
                tile = image.crop((left, top, right, bottom))
                tile_pixels = list(tile.getdata())
                tile_ink = sum(
                    1 for red, green, blue in tile_pixels
                    if min(red, green, blue) < 220
                ) / max(len(tile_pixels), 1)
                if tile_ink >= settings.visual_min_ink_ratio:
                    artwork_tiles += 1

        return (
            page_ink_ratio >= settings.visual_min_ink_ratio
            and artwork_tiles >= settings.visual_min_artwork_tiles
        )


def select_source_pages(settings: Settings, pdf_path: Path, notify=None) -> tuple[int, list[int]]:
    reader = PdfReader(str(pdf_path), strict=False)
    page_count = len(reader.pages)

    if settings.detection_mode == "all":
        return page_count, list(range(1, page_count + 1))

    if settings.detection_mode == "embedded":
        return inspect_pdf_images(settings, pdf_path)

    if settings.detection_mode != "visual":
        raise RuntimeError(
            "detection_mode must be all, embedded, or visual"
        )

    selected_pages = []
    with tempfile.TemporaryDirectory(prefix="hos_pdf_artwork_preview_") as preview_dir:
        preview_root = Path(preview_dir)
        for source_page in range(1, page_count + 1):
            preview_path = preview_root / f"page_{source_page:06d}.png"
            render_page(
                settings,
                pdf_path,
                preview_path,
                source_page,
                dpi=settings.preview_dpi,
            )
            keep_page = visual_page_has_artwork(settings, preview_path)
            if notify is not None:
                notify("scan", (source_page, page_count, keep_page))
            if keep_page:
                selected_pages.append(source_page)

    return page_count, selected_pages


def process(settings: Settings, notify, sources: list[Path]) -> None:
    if not sources and not settings.input_folder.is_dir():
        raise RuntimeError(f"Input folder does not exist: {settings.input_folder}")
    if not settings.ghostscript_path.is_file():
        raise RuntimeError(f"Ghostscript executable does not exist: {settings.ghostscript_path}")
    if settings.dpi < 1:
        raise RuntimeError("DPI must be greater than zero")
    if settings.workers < 1:
        raise RuntimeError("workers must be at least 1")
    if settings.minimum_image_bytes < 0:
        raise RuntimeError("minimum_image_bytes cannot be negative")
    if settings.max_output_name_length < 16:
        raise RuntimeError("max_output_name_length must be at least 16")
    if settings.preview_dpi < 1:
        raise RuntimeError("preview_dpi must be greater than zero")
    if settings.visual_min_artwork_tiles < 1:
        raise RuntimeError("visual_min_artwork_tiles must be at least 1")

    settings.output_folder.mkdir(parents=True, exist_ok=True)
    pdfs = discover_pdfs(settings, sources)
    if not pdfs:
        location = ", ".join(str(path) for path in sources) if sources else str(settings.input_folder)
        raise RuntimeError(f"No matching PDFs found in {location}")

    notify("log", f"Found {len(pdfs)} PDF file(s).")
    total_pages = 0
    completed_pages = 0

    for pdf_path in pdfs:
        notify("pdf", pdf_path.name)
        source_page_count, selected_source_pages = select_source_pages(
            settings,
            pdf_path,
            notify,
        )
        output_page_count = len(selected_source_pages)
        total_pages += output_page_count
        folder_name = output_folder_name(pdf_path, settings)
        output_dir = settings.output_folder / folder_name
        output_dir.mkdir(parents=True, exist_ok=True)
        output_prefix = pdf_path.stem if not settings.short_output_names else "page"
        output_paths = [
            output_dir / (
                f"{output_prefix}_page_{page:04d}.png"
                if not settings.short_output_names
                else f"page_{page:04d}.png"
            )
            for page in range(1, output_page_count + 1)
        ]
        manifest_path = output_dir / "manifest.json"
        existing = [path for path in output_paths if path.is_file() and path.stat().st_size > 0]
        complete = len(existing) == output_page_count

        if settings.force_rerender or settings.overwrite_existing:
            pages_to_render = list(range(1, output_page_count + 1))
        elif settings.skip_existing:
            pages_to_render = [page for page, path in enumerate(output_paths, 1) if not path.is_file() or path.stat().st_size == 0]
        elif settings.detect_incomplete and complete:
            pages_to_render = []
        else:
            pages_to_render = list(range(1, output_page_count + 1))

        if settings.detect_incomplete and not complete:
            notify("log", f"{pdf_path.name}: incomplete output detected; rendering missing pages.")

        if pages_to_render:
            with ThreadPoolExecutor(max_workers=settings.workers) as executor:
                futures = {
                    executor.submit(
                        render_page,
                        settings,
                        pdf_path,
                        output_paths[page_number - 1],
                        selected_source_pages[page_number - 1],
                    ): page_number
                    for page_number in pages_to_render
                }
                for future in as_completed(futures):
                    output_page = futures[future]
                    future.result()
                    completed_pages += 1
                    notify(
                        "page",
                        (
                            completed_pages,
                            total_pages,
                            output_page,
                            selected_source_pages[output_page - 1],
                            output_page_count,
                            pdf_path.name,
                        ),
                    )

        skipped = output_page_count - len(pages_to_render)
        if skipped:
            notify("log", f"{pdf_path.name}: skipped {skipped} existing output page(s).")
            completed_pages += skipped

        try:
            source_relative = str(pdf_path.relative_to(settings.input_folder))
        except ValueError:
            source_relative = str(pdf_path)

        manifest = {
            "source_pdf": str(pdf_path),
            "source_pdf_relative": source_relative,
            "source_page_count": source_page_count,
            "output_page_count": output_page_count,
            "output_folder": folder_name,
            "dpi": settings.dpi,
            "kept_only_pages_with_images": settings.keep_only_pages_with_images,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "pages": [
                {
                    "output_page": output_page,
                    "source_page": source_page,
                    "output": str(output_paths[output_page - 1]),
                }
                for output_page, source_page in enumerate(selected_source_pages, start=1)
            ],
        }
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        notify(
            "log",
            f"Completed {pdf_path.name}: {output_page_count} output page(s) "
            f"from {source_page_count} source page(s).",
        )

    notify("done", f"Finished {len(pdfs)} PDF file(s), {total_pages} page(s).")


def console_header() -> None:
    enable_ansi_colors()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    print("\033[96m", end="")
    if HEADER_PATH.exists():
        print(HEADER_PATH.read_text(encoding="utf-8").rstrip())
    else:
        print("HOS_PDFArtworkExtractor")
    print("\033[0m")


def enable_ansi_colors() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        # Color is cosmetic; the tool remains usable if the console rejects it.
        pass


def console_notify(kind, value) -> None:
    if kind == "log":
        print(f"\033[90m[info] {value}\033[0m")
    elif kind == "pdf":
        print(f"\n\033[95m[PDF] {value}\033[0m")
    elif kind == "page":
        done, total, output_page, source_page, output_count, name = value
        bar_width = 28
        filled = int(bar_width * output_page / max(output_count, 1))
        bar = "#" * filled + "." * (bar_width - filled)
        print(
            f"\033[96m  [{bar}] output {output_page:04d}/{output_count:04d} "
            f"(source {source_page:04d})\033[0m"
        )
    elif kind == "scan":
        page, page_count, keep_page = value
        bar_width = 28
        filled = int(bar_width * page / max(page_count, 1))
        bar = "#" * filled + "." * (bar_width - filled)
        if keep_page:
            status = "\033[92mPASS\033[0m"
        else:
            status = "\033[91mREJECTED\033[0m"
        print(
            f"  [{bar}] scanning {page:04d}/{page_count:04d}  {status}"
        )
    elif kind == "done":
        print("\n\033[92m╔══════════════════════════════════════════╗")
        print("║       DONE // DONE // DONE               ║")
        print("║       EXTRACTION COMPLETE                ║")
        print("╚══════════════════════════════════════════╝\033[0m")
        print(f"\033[92m[done] {value}\033[0m")


def main() -> int:
    global CONFIG_PATH
    parser = argparse.ArgumentParser(description="Rasterize PDF pages to PNG using Ghostscript.")
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        help="One-run detection preset override.",
    )
    parser.add_argument(
        "sources",
        nargs="*",
        help="Optional dropped PDF files or folders. Without these, config input_folder is used.",
    )
    args = parser.parse_args()
    CONFIG_PATH = Path(args.config).resolve()
    settings = make_settings(read_config())
    settings = apply_preset(settings, args.preset or settings.detection_preset)
    console_header()
    print(f"\033[90m[preset] {settings.detection_preset}\033[0m")
    print(f"\033[90m[dpi   ] {settings.dpi}\033[0m")
    print(f"\033[90m[workers] {settings.workers}\033[0m\n")
    try:
        process(settings, console_notify, [Path(source) for source in args.sources])
        return 0
    except Exception as error:
        print(f"\033[91m[error] {error}\033[0m")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
