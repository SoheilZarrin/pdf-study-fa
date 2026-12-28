"""Prepare a PDF and build a source-linked Persian study atlas."""
import argparse
from base64 import b64encode
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import file_digest, sha256
from importlib.metadata import version
from io import BytesIO
import html
import json
import os
from pathlib import Path
from types import SimpleNamespace
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

sys.dont_write_bytecode = True

import pymupdf
from pdf_regions import coordinates, crop_image, figure_candidates, visual_box
from study_simulation import simulation_html
from study_math import INLINE_MATH, inline_math, mathml, prose_segments
from study_audit import cited_in, citations, damaged_formula, equation_labels, unextracted_regions
from study_refresh import (OLD_SIMULATION, Passages, lead, modern_exercises, modern_simulation, page_map,
                           read_guide, stripped, visit)
from study_localize import merge, number_differences, pair, prose_slots, read_slots, write_slots

SKILL = Path(__file__).resolve().parents[1]
ATLAS = SKILL / "vendor" / "atlas"


def workspace():
    """Find the folder holding input/, runs/ and output/, separate from the skill."""
    configured = os.environ.get("PDF_STUDY_WORKSPACE")
    if configured:
        return Path(configured).resolve()
    here = Path.cwd().resolve()
    for folder in (here, *here.parents):
        if (folder / "input").is_dir() and not folder.is_relative_to(SKILL):
            return folder
    return here


ROOT = workspace()
sys.path.insert(0, str(ATLAS / "scripts"))
from build import STANDALONE_META, build as build_atlas  # noqa: E402

PAGE_MARK = re.compile(r"(?m)^\{(\d+)\}[ \t]*(?:\r?\n)?-{48}[ \t]*$")
IMAGE_LINK = re.compile(r"!\[[^\]\n]*\]\([^\n)]*\)")
BIDI = dict.fromkeys(map(ord, "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"))
LAYERS = {"quick": "مرور سریع", "intuition": "شهود و مثال", "technical": "جزئیات فنی"}
ORIGINS = {"source": "از منبع", "explanation": "توضیح آموزشی", "example": "مثال ساختگی"}
EXCLUSIONS = {"duplicate", "front_matter", "out_of_scope", "needs_review", "decorative", "false_detection"}
EXCLUSION_LABELS = {"duplicate": "تکرار متن همان بخش", "front_matter": "سربرگ، شمارهٔ صفحه یا عنوان",
                    "out_of_scope": "خارج از محدودهٔ درس", "decorative": "عنصر تزئینی",
                    "false_detection": "تشخیص نادرست استخراج"}
EXTRACTION_SCHEMA = 3
TEACHING_META = '<meta name="pdf-study-teaching" content="2">'
MATH_META = '<meta name="pdf-study-math" content="inline-v1">'
TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
ENGLISH_TERM = re.compile(r"\[\[([^\[\]\n]+)\]\]")
DOCTORAL_PROFILES = {"theory", "empirical", "methods"}
TECHNICAL_ROLES = {"foundations", "reasoning", "limits"}
EXERCISE_HEADING = re.compile(
    r"^\s*(?:[#*]+\s*)?(?:(?:appendix|chapter|section)\s+[\w.-]+[:.\s]+)?"
    r"(?:exercises?\b|problems?\s+(?:set|and|for)\b|review questions?\b|تمرین(?:‌ها|ات)?(?:\s|$))",
    re.IGNORECASE,
)
PROSE_FIELDS = {
    "title", "summary", "objectives", "fa", "definition", "heading", "text",
    "key_terms", "image_caption", "prompt", "hint", "traps",
    "caption", "label", "activity", "interpretation", "axis_label", "value_label",
    "series_labels", "x_label", "y_label", "headers", "rows",
    "about", "use", "hints", "simulation_note", "note",
}


def write_text(path, body):
    write_bytes(path, body.encode("utf-8"))


def write_bytes(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        draft = Path(temp) / path.name
        draft.write_bytes(body)
        draft.replace(path)


def write_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def file_sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def split_marker(markdown, page_count):
    marks = list(PAGE_MARK.finditer(markdown))
    if not marks or markdown[:marks[0].start()].strip():
        raise ValueError("Expected Marker Markdown produced with --paginate_output.")
    result = {}
    for index, mark in enumerate(marks):
        page = int(mark[1]) + 1
        if page in result or not 1 <= page <= page_count:
            raise ValueError(f"Unexpected or duplicate Marker page {page - 1} (zero-based).")
        end = marks[index + 1].start() if index + 1 < len(marks) else len(markdown)
        result[page] = markdown[mark.end():end].strip()
    return result


def text_blocks(page, text_dict):
    blocks = []
    for block in text_dict["blocks"]:
        spans = [s for line in block.get("lines", []) for s in line["spans"]]
        lines = ["".join(s["text"] for s in line["spans"]) for line in block.get("lines", [])]
        content = unicodedata.normalize("NFC", "\n".join(lines)).translate(BIDI).strip()
        if content:
            blocks.append(("text", content, any(s["flags"] & pymupdf.TEXT_FONT_BOLD for s in spans),
                           coordinates(visual_box(page, block["bbox"]))))
    return blocks


def weak_text(blocks):
    text = "".join(item[1] for item in blocks)
    return sum(character.isalnum() for character in text) < 50 or text.count("�") > max(3, len(text) / 35)


def ocr_data(language):
    if language == "none":
        return None
    if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", language):
        raise ValueError("Use Tesseract language codes such as eng or eng+deu, or none.")
    try:
        folder = Path(pymupdf.get_tessdata())
    except (OSError, RuntimeError):
        return None
    if all((folder / f"{name}.traineddata").is_file() for name in language.split("+")):
        return folder
    return None


def marker_blocks(markdown):
    # Preserve fenced equations, paragraphs and contiguous table rows as evidence.
    parts, buffer, math = [], [], False
    for line in markdown.splitlines():
        if not line.strip() and not math:
            if buffer:
                parts.append("\n".join(buffer))
                buffer = []
        else:
            buffer.append(line)
            if line.strip() == "$$":
                math = not math
    if buffer:
        parts.append("\n".join(buffer))
    blocks = []
    for part in parts:
        content = IMAGE_LINK.sub("", part).strip()
        if content:
            blocks.append(("markdown", content, "**" in content, None))
    return blocks


def prepare(args):
    source, job = args.pdf.resolve(), args.job.resolve()
    if source.is_relative_to(job):
        raise ValueError("Use the original PDF path outside the job as input.")
    digest = file_sha256(source)
    versions = {"pymupdf": version("pymupdf")}
    marker = {}
    language = args.ocr_language
    tessdata = ocr_data(language)
    if tessdata:
        versions["ocr"] = {"language": language, "models": [
            file_sha256(tessdata / f"{name}.traineddata") for name in language.split("+")
        ]}
    with pymupdf.open(source) as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc):
            raise ValueError("A readable, unencrypted PDF is required.")
        if args.marker_md:
            raw = args.marker_md.read_text(encoding="utf-8-sig")
            marker = split_marker(raw, len(doc))
            versions["marker"] = args.marker_version or "imported"
        fingerprint = sha256(json.dumps([EXTRACTION_SCHEMA, digest, versions, marker, args.batch_pages, language], sort_keys=True).encode()).hexdigest()
        manifest_path = job / "manifest.json"
        if manifest_path.exists():
            old = read_json(manifest_path)
            if old["fingerprint"] != fingerprint:
                raise ValueError("Input or extraction changed. Use a new job folder to preserve citations and lessons.")
            print(f"Reusing {job}")
            return
        job.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, job / "source.pdf")
        pages, packet = [], []
        headings = {row[2]: row[1] for row in doc.get_toc() if row[2] >= 1}
        for page in doc:
            number = page.number + 1
            native = page.get_text("dict", flags=TEXT_FLAGS, sort=True)
            raster = [visual_box(page, info["bbox"]) for info in page.get_image_info()]
            drawings = page.get_drawings()
            extractor = "marker" if number in marker else "pymupdf"
            body = marker_blocks(marker[number]) if number in marker else text_blocks(page, native)
            layout = native
            low_text = weak_text(body)
            ocr_note = None
            if low_text and extractor == "pymupdf" and raster and language != "none":
                if tessdata:
                    try:
                        ocr = page.get_textpage_ocr(flags=TEXT_FLAGS, language=language, dpi=260,
                                                    full=True, tessdata=str(tessdata))
                        recovered = page.get_text("dict", textpage=ocr, sort=True)
                        candidate = text_blocks(page, recovered)
                        if sum(len(b[1]) for b in candidate) > sum(len(b[1]) for b in body):
                            body, layout, extractor = candidate, recovered, "tesseract"
                        low_text = weak_text(body)
                        ocr_note = "Verify recognized text, numbers and formulas against the page."
                    except (RuntimeError, ValueError) as exc:
                        ocr_note = f"OCR failed. Inspect the original page: {exc}"
                else:
                    ocr_note = f"No Tesseract data for {language}. Inspect the original page or use Marker."
            elements = []
            rendered_blocks = []
            for index, (kind, content, emphasis, bbox) in enumerate(body, 1):
                key = f"p{number:04}-b{index:03}"
                elements.append({"id": key, "kind": kind, "emphasis_hint": emphasis, "bbox": bbox})
                hint = " · emphasis hint" if emphasis else ""
                if damaged_formula(content):
                    hint += " · formula may be damaged, read the page image"
                rendered_blocks.append(f"### [{key}]{hint}\n\n{content}")
            candidates = figure_candidates(page, layout, raster, drawings)
            for index, candidate in enumerate(candidates, 1):
                key = f"p{number:04}-f{index:02}"
                elements.append({"id": key, "kind": "figure", **candidate})
                label = candidate["caption_hint"] or candidate["method"]
                region = candidate["bbox"] or "locate manually"
                rendered_blocks.append(f"### [{key}]\n\nFigure candidate: {label} · {region}. Verify visually.")
            known = [e["bbox"] for e in elements if e.get("bbox")]
            if extractor == "pymupdf" and not low_text:
                for index, box in enumerate(unextracted_regions(page, known), 1):
                    key = f"p{number:04}-g{index:02}"
                    elements.append({"id": key, "kind": "region", "emphasis_hint": False, "bbox": box})
                    rendered_blocks.append(f"### [{key}]\n\nVisible content without extracted text at {box}. "
                                           "Often an equation stored as a picture. Read it from the page image.")
            if low_text or ocr_note or any(r.get_area() > .75 * page.rect.get_area() for r in raster):
                key = f"p{number:04}-visual"
                elements.append({"id": key, "kind": "visual", "emphasis_hint": False})
                rendered_blocks.append(f"### [{key}]\n\nVisual inspection recommended. "
                                       f"{ocr_note or 'Render the page for review only.'}")
            label = page.get_label() or str(number)
            heading = f"## PDF page {number} · label {label}\n"
            if number in headings:
                heading += f"Bookmark: {headings[number]}\n"
            markdown = heading + "\n" + "\n\n".join(rendered_blocks) + "\n"
            page_path = f"pages/{number:04}.md"
            write_text(job / page_path, markdown)
            packet.append(markdown)
            pages.append({"page": number, "label": label, "file": page_path,
                          "extractor": extractor, "size": [page.rect.width, page.rect.height],
                          "bookmark": headings.get(number), "low_text": low_text,
                          "elements": elements})
            if len(packet) == args.batch_pages or number == len(doc):
                write_text(job / f"packets/{number-len(packet)+1:04}-{number:04}.md", "\n\n".join(packet))
                packet.clear()
        write_json(manifest_path, {"source_name": source.name, "sha256": digest,
                                   "fingerprint": fingerprint, "schema": EXTRACTION_SCHEMA, "versions": versions, "pages": pages})
        print(f"Prepared {len(pages)} pages in {job}")



def write_source_index(job, manifest):
    lines = ["Page | Bookmark or first source line | Exercise cue | Visual review", "--- | --- | --- | ---"]
    for page in manifest["pages"]:
        text = (job / page["file"]).read_text(encoding="utf-8")
        cues = [line.strip() for line in text.splitlines() if EXERCISE_HEADING.match(line)]
        first = next((line.strip() for line in text.splitlines()
                      if line.strip() and not line.startswith(("## ", "### [", "Bookmark:", "Visual inspection"))), "")
        heading = (page.get("bookmark") or first).replace("|", "/")[:110]
        cue = cues[0].replace("|", "/")[:100] if cues else ""
        visual = "yes" if any(e["kind"] in {"figure", "visual", "region"} for e in page["elements"]) else ""
        lines.append(f"{page['page']} | {heading} | {cue} | {visual}")
    write_text(job / "source-index.md", "\n".join(lines) + "\n")



def published(job, *, revised=True):
    """Return the finished guide for this PDF, whatever its file is called."""
    folder = ROOT / "output" / job.name
    if not folder.is_dir():
        return None
    preferred = folder / f"{output_name(job)}.html"
    for final in sorted(folder.glob("*.html"), key=lambda path: (path != preferred, path.name)):
        with final.open("rb") as handle:
            header = handle.read(4096)
        if STANDALONE_META.encode("ascii") in header and (not revised or (
                TEACHING_META.encode("ascii") in header and MATH_META.encode("ascii") in header)):
            return final
    return None


def output_name(job):
    return re.sub(r"-[0-9a-f]{12}(?:-v\d+)?$", "", job.name) or "study"


def study_job(pdf):
    stem = unicodedata.normalize("NFC", pdf.stem)
    slug = re.sub(r"[^\w-]+", "-", stem).strip("-_")[:56] or "study"
    job = ROOT / "runs" / f"{slug}-{file_sha256(pdf)[:12]}"
    manifest = job / "manifest.json"
    if manifest.is_file() and read_json(manifest).get("schema", 1) < EXTRACTION_SCHEMA:
        return job.with_name(job.name + "-v2")
    return job


def prepare_with_marker(pdf, job, pages, language):
    local = ROOT / ".marker"
    executable = next((path for path in (local / "Scripts/marker_single.exe",
                                        local / "bin/marker_single") if path.is_file()), None)
    if executable is None:
        executable = shutil.which("marker_single")
    if executable is None:
        raise ValueError("Marker was requested but marker_single is unavailable.")
    with TemporaryDirectory(prefix="study-marker-") as temp:
        cmd = [str(executable), str(pdf), "--mode", "fast", "--output_format", "markdown",
               "--paginate_output", "--disable_image_extraction", "--output_dir", temp]
        if pages.lower() != "all":
            cmd.extend(("--page_range", pages))
        result = subprocess.run(cmd, check=False)
        if result.returncode:
            raise ValueError(f"Marker failed with exit code {result.returncode}.")
        exports = list(Path(temp).rglob("*.md"))
        if len(exports) != 1:
            raise ValueError("Marker did not produce a single paginated Markdown file.")
        prepare(SimpleNamespace(pdf=pdf, job=job, batch_pages=8,
                                marker_md=exports[0], marker_version="managed", ocr_language=language))

def start(args):
    if args.pdf:
        pdf = args.pdf.resolve()
        if not pdf.is_file() or pdf.suffix.lower() != ".pdf":
            raise ValueError(f"Expected an accessible PDF path: {pdf}")
        job = study_job(pdf)
    else:
        candidates = sorted(path.resolve() for path in (ROOT / "input").iterdir()
                            if path.is_file() and path.suffix.lower() == ".pdf")
        jobs = [(path, study_job(path)) for path in candidates]
        pending = [(path, job) for path, job in jobs
                   if not published(job)]
        selected = pending if pending else jobs
        if len(selected) != 1:
            names = ", ".join(path.name for path, _ in selected)
            raise ValueError(f"Specify the supplied PDF path. Candidates: {names or 'none in input/'}.")
        pdf, job = selected[0]
    final = published(job) or ROOT / "output" / job.name / f"{output_name(job)}.html"
    if not args.rebuild and published(job) and not job.exists():
        print(json.dumps({"job": str(job), "output": str(final), "complete": True}))
        return
    if args.marker_pages:
        if not (job / "manifest.json").is_file():
            prepare_with_marker(pdf, job, args.marker_pages, args.ocr_language)
    elif args.marker_md or not (job / "manifest.json").is_file():
        prepare(SimpleNamespace(pdf=pdf, job=job, batch_pages=8,
                                marker_md=args.marker_md, marker_version=args.marker_version,
                                ocr_language=args.ocr_language))
    restored = args.rebuild and restore_archive(job)
    english = job / "english"
    if not (english / "course.json").exists():
        write_json(english / "course.json", {"title": pdf.stem, "depth": "doctoral"})
    manifest = read_json(job / "manifest.json")
    index = job / "source-index.md"
    if not index.is_file():
        write_source_index(job, manifest)
    print(json.dumps({"job": str(job), "output": str(final),
                      "complete": False, "restored_from_archive": bool(restored),
                      "english_workspace": str(english),
                      "source_index": str(index),
                      "page_count": len(manifest["pages"]),
                      "review_pages": [p["page"] for p in manifest["pages"]
                                       if any(e["kind"] in {"figure", "visual", "region"} for e in p["elements"])]},
                     ensure_ascii=True))

def parse_pages(spec):
    pages = set()
    for item in spec.split(","):
        ends = item.split("-")
        if len(ends) not in (1, 2) or any(not e.isdecimal() for e in ends):
            raise ValueError("Use one-based page numbers such as 3,8-12.")
        first, last = int(ends[0]), int(ends[-1])
        if first < 1 or first > last or last > 100000:
            raise ValueError(f"Invalid page range: {item}")
        pages.update(range(first, last + 1))
    return sorted(pages)


def render(args):
    with pymupdf.open(args.job / "source.pdf") as doc:
        pages = parse_pages(args.pages)
        if max(pages) > len(doc):
            raise ValueError("Page selection exceeds PDF length.")
        out = args.job / "images"
        out.mkdir(exist_ok=True)
        for number in pages:
            doc[number - 1].get_pixmap(dpi=145, alpha=False).save(out / f"{number:04}.png")
    print(f"Rendered {len(pages)} selected pages to {out}")


def preview_figures(args):
    manifest = read_json(args.job / "manifest.json")
    output = args.job / "figure-previews"
    output.mkdir(exist_ok=True)
    with pymupdf.open(args.job / "source.pdf") as doc:
        if args.box:
            if not args.pages:
                raise ValueError("With --box give exactly one PDF page via --pages.")
            selected = parse_pages(args.pages)
            if len(selected) != 1 or selected[0] > len(doc):
                raise ValueError("With --box give exactly one valid PDF page.")
            path = output / f"manual-{selected[0]:04}.png"
            crop_image(doc[selected[0] - 1], args.box).save(path)
            print(path)
            return
        selected = parse_pages(args.pages) if args.pages else []
        if selected and max(selected) > len(doc):
            raise ValueError("Page selection exceeds PDF length.")
        for page in manifest["pages"]:
            if selected and page["page"] not in selected:
                continue
            for item in page["elements"]:
                if item["kind"] != "figure":
                    continue
                if item["bbox"]:
                    path = output / f"{item['id']}.png"
                    crop_image(doc[page["page"] - 1], item["bbox"]).save(path)
                    print(f"{item['id']} {item['caption_hint']} {item['bbox']} {path}")
                else:
                    print(f"{item['id']} {item['caption_hint']} needs a manual box")


def measure(args):
    try:
        import tiktoken
    except ImportError as exc:
        raise ValueError("Install the optional tiktoken dependency first.") from exc
    encoder = tiktoken.get_encoding(args.encoding)
    files = sorted((args.job / "packets").glob("*.md"))
    if not files:
        raise ValueError("No Markdown packets. Run prepare first.")
    sizes = [(path.name, len(encoder.encode_ordinary(path.read_text(encoding="utf8"))))
             for path in files]
    for name, count in sizes:
        print(f"{name}\t{count:,}")
    print(f"TOTAL ({args.encoding}, text only): {sum(size for _, size in sizes):,}")


def required_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text.")
    return value.strip()


def check_list(obj, field):
    items = obj.get(field)
    if not isinstance(items, list) or not items:
        raise ValueError(f"{field} must be a non-empty list.")
    return items



def english_term(value):
    term = required_text(value, "English term")
    return f'<bdi class="study-en" lang="en" dir="ltr">{html.escape(term)}</bdi>'


# Accept both the new Persian[[Term]] syntax and saved Persian ([[Term]]).
ENGLISH_NOTE = re.compile(
    r"[ \t]*[（(]\s*\[\[([^\[\]\n]+)\]\]\s*[)）]|[ \t]*\[\[([^\[\]\n]+)\]\]"
)
PERSIAN_LETTER = re.compile(r"[آ-ی]")


def fa_digits(value):
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def plain_prose(value):
    return ENGLISH_NOTE.sub("", value)


def first_sentence(value):
    """Give the concept map a readable description without raw formula markup."""
    for sentence in re.split(r"(?<=[.؟?!])\s+", plain_prose(value).split("\n\n")[0]):
        if r"\(" not in sentence and len(sentence) <= 260:
            return sentence.strip()
    return ""


def plain_text_html(value):
    # Keep Greek variables, combining accents and subscripts in the same LTR
    # isolate as their comparison signs and Latin notation in Persian prose.
    # Escape fragments separately so source text never becomes trusted markup.
    atom = r"A-Za-z0-9\u0370-\u03ffℓ∑∫√"
    tail = atom + r"\u0300-\u036f\u2070-\u209f_.,/(){}+−=<>≤≥≈∞×∈^%*:+\- "
    # A signed Persian number also needs an isolate, or its sign moves to the wrong side.
    signed = r"(?<![\w۰-۹])[+\-−][۰-۹]+(?:٫[۰-۹]+)?"
    pattern = re.compile(signed + r"|(?:[+\-−]?[" + atom + r"]|\([" + atom + r"])[" + tail + r"]*")
    parts, start = [], 0
    for match in pattern.finditer(value):
        token = match[0].rstrip(" .,")
        if not token:
            continue
        parts.append(html.escape(value[start:match.start()]))
        parts.append('<bdi dir="ltr">' + html.escape(token) + '</bdi>')
        start = match.start() + len(token)
    parts.append(html.escape(value[start:]))
    return ''.join(parts)


def prose_html(value):
    return ''.join(inline_math(text) if is_math else plain_text_html(text)
                   for is_math, text in prose_segments(value))


class ChapterFootnotes:
    def __init__(self, chapter):
        self.prefix = f"term-{chapter}"
        self.entries = {}

    def reference(self, term):
        term = required_text(term, "English footnote")
        key = re.sub(r"[^\w]+", " ", term.casefold()).strip()
        if key not in self.entries:
            self.entries[key] = (term, len(self.entries) + 1, [])
        _, number, refs = self.entries[key]
        target = f"{self.prefix}-{number}"
        anchor = f"{target}-ref-{len(refs) + 1}"
        refs.append(anchor)
        return (f'<sup class="study-note-ref"><a id="{anchor}" href="#{target}" '
                f'aria-label="پاورقی {fa_digits(number)}">{fa_digits(number)}</a></sup>')

    def text(self, value):
        parts, start = [], 0
        for match in ENGLISH_NOTE.finditer(value):
            parts.extend((prose_html(value[start:match.start()]),
                          self.reference(match[1] or match[2])))
            start = match.end()
        parts.append(prose_html(value[start:]))
        return "".join(parts)

    def paragraphs(self, value):
        return "".join(f"<p>{self.text(paragraph).replace(chr(10), '<br>')}</p>"
                       for paragraph in value.split("\n\n") if paragraph.strip())

    def section(self):
        rows = []
        for term, number, refs in self.entries.values():
            target = f"{self.prefix}-{number}"
            backlink = f'<a class="study-note-back" href="#{refs[0]}" aria-label="بازگشت به متن">↩</a>'
            rows.append(f'<li id="{target}" tabindex="-1">{english_term(term)} {backlink}</li>')
        return '<ol class="study-notes">' + "".join(rows) + "</ol>" if rows else ""


def display_math(latex):
    return f'<div dir="ltr" class="study-math">{mathml(required_text(latex, "latex"))}</div>'


def payoff_plot(spec, *, alt="نمودار سود بر حسب قیمت سررسید"):
    """Render a numeric piecewise-linear exercise diagram without external assets."""
    import math
    xmin, xmax = spec["x"]
    ymin, ymax = spec["y"]
    values = [xmin, xmax, ymin, ymax, *[v for line in spec["lines"] for point in line for v in point]]

    if (not all(type(v) in (int, float) and abs(v) <= 1e15 and math.isfinite(v) for v in values)
            or xmax <= xmin or ymax <= ymin or not spec["lines"]):
        raise ValueError("Invalid numeric payoff plot.")
    sx = lambda x: 100 + (x - xmin) * 460 / (xmax - xmin)
    sy = lambda y: 290 - (y - ymin) * 250 / (ymax - ymin)
    rows = [f'<svg viewBox="0 0 620 340" role="img" aria-label="{html.escape(alt)}" '
            'class="study-line-chart" xmlns="http://www.w3.org/2000/svg">']
    for tick_index, x in enumerate(spec.get("xticks", [xmin, xmax])):
        rows.append(f'<line x1="{sx(x):.2f}" x2="{sx(x):.2f}" y1="40" y2="290" stroke="#94a3b8" stroke-opacity=".3"/>')
        rows.append(f'<text x="{sx(x):.2f}" y="{312 + 16 * (tick_index % 2)}" text-anchor="middle" fill="currentColor" font-size="12">{x:g}</text>')
    for y in spec.get("yticks", sorted({ymin, ymax, *([0] if ymin < 0 < ymax else [])})):
        rows.append(f'<line x1="100" x2="560" y1="{sy(y):.2f}" y2="{sy(y):.2f}" stroke="#94a3b8" stroke-opacity=".3"/>')
        rows.append(f'<text x="92" y="{sy(y)+4:.2f}" text-anchor="end" fill="currentColor" font-size="12">{y:.4g}</text>')
    zero = min(max(0, ymin), ymax)
    rows.append(f'<path d="M100 40V290H560 M100 {sy(zero):.2f}H560" fill="none" stroke="currentColor"/>')
    for i, line in enumerate(spec["lines"]):
        points = ' '.join(f'{sx(x):.2f},{sy(y):.2f}' for x, y in line)
        rows.append(f'<polyline points="{points}" class="sim-line sim-series-{i % 4}"/>')
    x_label = html.escape(required_text(spec.get("x_label", "Sₜ"), "x-axis label"))
    y_label = html.escape(required_text(spec.get("y_label", "Π"), "y-axis label"))
    rows.append(f'<text x="330" y="336" text-anchor="middle" fill="currentColor" font-size="14">{x_label}</text>'
                f'<text x="100" y="27" text-anchor="start" fill="currentColor" font-size="14">{y_label}</text></svg>')
    labels = spec.get("series_labels")
    if labels is not None:
        if not isinstance(labels, list) or len(labels) != len(spec["lines"]):
            raise ValueError("A labeled plot needs one label per series.")
        legend = "".join(f'<li class="sim-series sim-series-{i % 4}">{prose_html(required_text(label, "series label"))}</li>'
                         for i, label in enumerate(labels))
        rows.append(f'<ul class="sim-results">{legend}</ul>')
    return ''.join(rows)


def tables_html(obj, notes):
    items = obj.get("tables", [])
    if not isinstance(items, list):
        raise ValueError("tables must be a list.")
    markup = []
    for table in items:
        caption = notes.text(required_text(table.get("caption"), "table caption"))
        columns = check_list(table, "headers")
        rows = check_list(table, "rows")
        head = "".join(f'<th scope="col">{notes.text(required_text(x, "table heading"))}</th>' for x in columns)
        body = []
        for row in rows:
            if not isinstance(row, list) or len(row) != len(columns) or not all(isinstance(cell, str) for cell in row):
                raise ValueError("Each table row needs one text cell per column.")
            body.append("<tr>" + "".join(f"<td>{notes.text(cell)}</td>" for cell in row) + "</tr>")
        markup.append(f'<div class="study-table"><table><caption>{caption}</caption>'
                      f'<thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')
    return "".join(markup)


def literature_section(items, notes):
    """Table of cited works. An optional `page` links a row to the source PDF."""
    rows = []
    for item in items:
        cite = required_text(item.get("cite"), "literature citation")
        note = notes.text(required_text(item.get("note"), "literature note"))
        if item.get("page"):
            note += (f' <a class="ref" href="source.pdf#page={int(item["page"])}" target="_blank" rel="noopener">'
                     f'صفحهٔ {fa_digits(item["page"])}</a>')
        rows.append(f'<tr><td><bdi class="study-en" lang="en" dir="ltr">{html.escape(cite)}</bdi></td><td>{note}</td></tr>')
    return {"h": "راهنمای ادبیات", "kind": "reference",
            "b": '<div class="study-table study-literature"><table><thead><tr><th scope="col">اثر</th>'
                 '<th scope="col">نقش در این درس</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"}


def step_list(obj, field, notes, minimum=1):
    steps = check_list(obj, field)
    if len(steps) < minimum:
        raise ValueError(f"{field} needs at least {minimum} steps.")
    rows = []
    for step in steps:
        text = notes.paragraphs(required_text(step.get("text"), "step text"))
        formula = display_math(step["latex"]) if "latex" in step else ""
        plot = payoff_plot(step["plot"]) if "plot" in step else ""
        rows.append(f"<li>{text}{formula}{plot}</li>")
    return '<ol class="study-steps">' + "".join(rows) + "</ol>"

def build(args, *, english_check=False, standalone=False):
    job = args.job.resolve()
    english = job / "english"
    content = english if english_check else job
    if english.is_dir() and not english_check:
        check_translation(job)
    manifest = read_json(job / "manifest.json")
    meta = read_json(content / "course.json")
    if file_sha256(job / "source.pdf") != manifest["sha256"]:
        raise ValueError("The PDF next to the study files has changed.")
    revised = manifest.get("schema", 1) >= 2
    staged = manifest.get("schema", 1) >= 3
    evidence_pages = {element["id"]: page["page"] for page in manifest["pages"]
                      for element in page["elements"]}
    candidates = {element["id"]: element for page in manifest["pages"] for element in page["elements"]
                  if element["kind"] == "figure"}
    plan_path = english / "teaching-plan.json"
    plan = {}
    topic_evidence = defaultdict(set)
    if revised and english.is_dir():
        plan = read_json(plan_path) if plan_path.is_file() else None
        if not isinstance(plan, dict) or not plan:
            raise ValueError("Write a source-linked topic inventory in english/teaching-plan.json.")
        for key, topic in plan.items():
            required_text(key, "topic ID")
            required_text(topic.get("title"), f"{key} topic title")
            required_text(topic.get("outcome"), f"{key} learning outcome")
            if type(topic.get("lesson")) is not int or topic["lesson"] < 1:
                raise ValueError(f"{key}: specify a positive lesson number.")
            if any(item not in evidence_pages for item in check_list(topic, "evidence")):
                raise ValueError(f"{key}: teaching plan cites an unknown source ID.")
    inventory = {}
    if english.is_dir():
        inventory_path = english / "exercises.json"
        if not inventory_path.is_file():
            raise ValueError("Inventory the original exercises in english/exercises.json. Use {} if none.")
        inventory = read_json(inventory_path)
        if not isinstance(inventory, dict):
            raise ValueError("English exercise inventory must be an object keyed by exercise ID.")
    seen_exercises = set()
    exercise_order = {key: index for index, key in enumerate(inventory)}
    taught = defaultdict(set)
    figures = set()
    units = []
    sheet = []
    sheet_html = []
    source_files = sorted((content / "lessons").glob("*.json"))
    if not source_files:
        raise ValueError("No lesson JSON under lessons/. See references/format.md.")
    title = required_text(meta.get("title"), "course title")
    depth = meta.get("depth", "standard")
    if depth not in {"standard", "doctoral"}:
        raise ValueError("Course depth must be doctoral or standard.")
    doctoral = depth == "doctoral"

    def refs(obj, number, count_coverage):
        identifiers = check_list(obj, "evidence")
        if any(not isinstance(key, str) or key not in evidence_pages for key in identifiers):
            raise ValueError(f"Unit {number}: unknown evidence identifier in {identifiers!r}.")
        if count_coverage:
            for key in identifiers:
                if key not in candidates:
                    taught[key].add(number)
        return sorted({evidence_pages[key] for key in identifiers})

    def links(pages):
        return " ".join(f'<a class="ref" target="_blank" rel="noopener" href="source.pdf#page={p}">صفحهٔ {fa_digits(p)}</a>'
                        for p in pages)

    taught_equations = defaultdict(set)

    def source_equations(obj, where):
        labels = obj.get("equations", [])
        if not isinstance(labels, list) or not all(isinstance(x, str) and x.strip() for x in labels):
            raise ValueError(f"{where}: equations must list source equation numbers as text.")
        for label in labels:
            taught_equations[label].add(where)
        if not labels:
            return ""
        shown = " ".join(f'<bdi dir="ltr">({html.escape(label)})</bdi>' for label in labels)
        return f'رابطهٔ منبع {shown} · '

    def figures_html(obj, pages, notes, number):
        markup = []
        for figure in obj.get("figures", []):
            caption = required_text(figure.get("caption"), "figure caption")
            candidate_id = figure.get("figure_id")
            if candidate_id is not None:
                if candidate_id not in candidates or candidate_id not in obj["evidence"]:
                    raise ValueError("A figure_id must identify a figure in the containing block's evidence.")
            modes = [key for key in ("crop", "plot") if key in figure]
            if len(modes) > 1 or not modes and not candidate_id:
                raise ValueError("Give a source figure_id, one crop, or one plot per figure.")
            if "plot" in figure:
                drawing = payoff_plot(figure["plot"], alt=plain_prose(caption))
                source_label = "بازترسیم آموزشی" if obj.get("origin") == "example" else "بازترسیم"
            else:
                if "crop" in figure:
                    region = figure["crop"]
                    page, bbox = region["page"], region["bbox"]
                else:
                    page, bbox = evidence_pages[candidate_id], candidates[candidate_id]["bbox"]
                if type(page) is not int or page not in pages or (candidate_id and page != evidence_pages[candidate_id]):
                    raise ValueError("The crop page must match cited source evidence.")
                if not bbox:
                    raise ValueError(f"{candidate_id} needs a manually verified crop.")
                key = sha256(json.dumps([page, bbox]).encode()).hexdigest()[:20]
                image = f"images/fig-{key}.png"
                if image not in figures:
                    (job / "images").mkdir(exist_ok=True)
                    with pymupdf.open(job / "source.pdf") as doc:
                        pixmap = crop_image(doc[page - 1], bbox)
                        write_bytes(job / image, pixmap.tobytes("png"))
                figures.add(image)
                alt = html.escape(plain_prose(caption))
                drawing = f'<img class="study-image" loading="lazy" src="{image}" alt="{alt}">'
                source_label = f"برش از صفحهٔ {fa_digits(page)}"
            if candidate_id:
                taught[candidate_id].add(number)
            markup.append(f'<figure>{drawing}<figcaption>{notes.text(caption)} · {source_label}</figcaption></figure>')
        return "".join(markup)

    for number, path in enumerate(source_files, 1):
        lesson = read_json(path)
        if type(lesson.get("number")) is not int or lesson["number"] != number:
            raise ValueError(f"{path.name}: numbers must be consecutive from 1 in filename order.")
        name = required_text(lesson.get("title"), "lesson title")
        summary = required_text(lesson.get("summary"), "lesson summary")
        notes = ChapterFootnotes(number)
        title_html = notes.text(name)
        summary_html = notes.text(summary)
        layers, mindmap, roles = defaultdict(list), [], set()
        if doctoral:
            if lesson.get("profile") not in DOCTORAL_PROFILES:
                raise ValueError(f"{path.name}: doctoral profile must be theory, empirical or methods.")
            objectives = check_list(lesson, "objectives")
            goal_list = "".join(f"<li>{notes.text(required_text(o, 'objective'))}</li>" for o in objectives)

        terms = lesson.get("glossary", [])
        if doctoral:
            terms = check_list(lesson, "glossary")
        blocks = check_list(lesson, "blocks")
        layer_order = {layer: index for index, layer in enumerate(LAYERS)}
        sections = []
        if revised and doctoral:
            sections.append({"h": "هدف‌های یادگیری", "b": f"<ul>{goal_list}</ul>"})
        if not revised:
            blocks = sorted(blocks, key=lambda item: layer_order.get(item.get("layer"), len(LAYERS)))
        for block in blocks:
            heading = required_text(block.get("heading"), "block heading")
            text = required_text(block.get("text"), "block text")
            layer, origin = block.get("layer"), block.get("origin")
            if layer not in LAYERS or origin not in ORIGINS:
                raise ValueError(f"{path.name}: unknown layer or origin.")
            pages = refs(block, number, origin != "example")
            if plan:
                topics = block.get("topics", [])
                if not isinstance(topics, list):
                    raise ValueError(f"{path.name}: topics must be a list of teaching-plan IDs.")
                for topic in topics:
                    if topic not in plan or plan[topic]["lesson"] != number:
                        raise ValueError(f"{path.name}: {topic!r} belongs to a different lesson or is unknown.")
                    if origin != "example" and layer != "quick":
                        topic_evidence[topic].update(block["evidence"])
            heading_html = notes.text(heading)
            body = notes.paragraphs(text)
            role = block.get("technical_role")
            if role is not None:
                if layer != "technical" or role not in TECHNICAL_ROLES:
                    raise ValueError(f"{path.name}: technical_role must be foundations, reasoning or limits in a technical block.")
                if doctoral and origin == "example":
                    raise ValueError(f"{path.name}: a fabricated example cannot substitute for {role}.")
                roles.add(role)
            if "steps" in block or (doctoral and role == "reasoning"):
                body += step_list(block, "steps", notes, minimum=2 if doctoral and role == "reasoning" else 1)
            for item in block.get("key_terms", []):
                term = required_text(item, "key term")
                if english_check or PERSIAN_LETTER.search(plain_prose(term)):
                    body += f"<span class='study-term'><b>{notes.text(term)}</b></span> "
            if "latex" in block:
                body += display_math(block["latex"])
            body += tables_html(block, notes)
            body += figures_html(block, pages, notes, number)
            if "simulation" in block:
                body += simulation_html(block["simulation"], notes)
            if "code" in block:
                code = required_text(block["code"], "reproducible code")
                body += '<pre class="study-code" dir="ltr"><code>' + html.escape(code) + '</code></pre>'
                if "code_reference" in block:
                    reference = required_text(block["code_reference"], "code documentation URL")
                    if not reference.startswith("https://"):
                        raise ValueError("Code documentation must use an HTTPS URL.")
                    body += ('<p class="study-source"><a target="_blank" rel="noopener" href="'
                             + html.escape(reference, quote=True) + '">مستندات رسمی ابزار</a></p>')
            if "image_page" in block:
                if revised:
                    raise ValueError("Replace image_page with a verified figure crop or redraw.")
                page = block["image_page"]
                if type(page) is not int or page not in pages:
                    raise ValueError("An image page must be referenced by the containing block.")
                image = f"images/{page:04}.png"
                if not (job / image).is_file():
                    raise ValueError(f"Run render for image page {page}.")
                figures.add(image)
                caption = required_text(block.get("image_caption"), "image caption")
                alt = html.escape(plain_prose(caption))
                body += f'<figure><img class="study-image" loading="lazy" src="{image}" alt="{alt}"><figcaption>{notes.text(caption)}</figcaption></figure>'
            label = html.escape(ORIGINS[origin])
            entry = f'<h3>{heading_html}</h3>{body}<p class="study-source">{label} · {links(pages)}</p>'
            if revised:
                equation_note = source_equations(block, f"{path.name}: {heading}")
                sections.append({"h": heading_html, "kind": role or layer,
                                 "b": f'{body}<p class="study-source">{label} · {equation_note}{links(pages)}</p>'})
            else:
                layers[layer].append(entry)
            mindmap.append([plain_prose(heading), first_sentence(text), []])
        if not revised and set(layers) != set(LAYERS):
            raise ValueError(f"{path.name}: all three study layers are required.")
        if doctoral and not revised:
            layers["quick"].insert(0, f"<h3>هدف‌های یادگیری</h3><ul>{goal_list}</ul>")
        if staged and doctoral and not any("simulation" in block for block in blocks):
            if "simulation_note" not in lesson:
                raise ValueError(f"{path.name}: add a simulation, or explain in simulation_note why none would teach.")
            required_text(lesson["simulation_note"], "simulation note")
        if doctoral and roles != TECHNICAL_ROLES:
            missing = ", ".join(sorted(TECHNICAL_ROLES - roles))
            raise ValueError(f"{path.name}: doctoral lesson is missing technical roles: {missing}.")
        sheet.append([plain_prose(name), plain_prose(summary)])
        sheet_notes = ChapterFootnotes(f"sheet-{number}")
        sheet_title = sheet_notes.text(name)
        sheet_summary = sheet_notes.text(summary)
        sheet_html.append([sheet_title, sheet_summary, sheet_notes.section()])
        if not revised:
            sections = [{"h": label, "b": "".join(layers[key])} for key, label in LAYERS.items()]
        glossary = []
        for term in terms:
            fa = required_text(term.get("fa"), "Persian term")
            en = required_text(term.get("en"), "English term")
            definition = required_text(term.get("definition"), "term definition")
            glossary.append(f"<dt>{notes.text(fa)}{notes.reference(en)}</dt><dd>{notes.text(definition)}</dd>")
        if glossary:
            sections.append({"h": "واژه‌نامه", "b": '<dl class="study-glossary">' + "".join(glossary) + "</dl>"})
            mindmap.append(["واژه‌نامه", "", [[plain_prose(term["fa"]), term["en"]] for term in terms]])
        literature = lesson.get("literature", [])
        if literature:
            sections.append(literature_section(literature, notes))
        traps = [notes.text(required_text(t, "trap")) for t in lesson.get("traps", [])]
        exercises = lesson.get("exercises", [])
        if not isinstance(exercises, list):
            raise ValueError(f"{path.name}: exercises must be a list.")
        exercises_html = []
        for exercise in exercises:
            exercise_id = exercise.get("id")
            if english.is_dir():
                if not isinstance(exercise_id, str) or exercise_id not in inventory:
                    raise ValueError(f"{path.name}: exercise needs an ID from english/exercises.json.")
                if exercise_id in seen_exercises:
                    raise ValueError(f"{exercise_id}: exercise assigned more than once.")
                item = inventory[exercise_id]
                if type(item["chapter"]) is not int or item["chapter"] != number:
                    raise ValueError(f"{exercise_id}: exercise assigned to the wrong chapter.")
                if item["evidence"] != exercise.get("evidence"):
                    raise ValueError(f"{exercise_id}: evidence must match the inventory.")
                seen_exercises.add(exercise_id)
            pages = refs(exercise, number, True)
            heading = ""
            if english.is_dir():
                label = html.escape(required_text(item["label"], "source exercise label"))
                heading = f"<h3>تمرین {fa_digits(label)}</h3>"
            prompt = notes.paragraphs(required_text(exercise.get("prompt"), "exercise prompt"))
            if "parts" in exercise:
                prompt += step_list(exercise, "parts", notes)
            prompt += tables_html(exercise, notes)
            prompt += figures_html(exercise, pages, notes, number)
            if revised and exercise.get("image_pages"):
                raise ValueError("Replace exercise image_pages with verified figure crops or redraws.")
            for page in exercise.get("image_pages", []):
                if type(page) is not int or page not in pages:
                    raise ValueError(f"{exercise_id}: exercise figure must reference its source page.")
                image = f"images/{page:04}.png"
                if not (job / image).is_file():
                    raise ValueError(f"Run render for image page {page}.")
                figures.add(image)
                prompt += f'<img class="study-image" loading="lazy" src="{image}" alt="صفحهٔ {page} از صورت تمرین">'
            hints = list(exercise.get("hints", []))
            if "hint" in exercise:
                hints.insert(0, exercise["hint"])
            if staged and not 1 <= len(hints) <= 3:
                raise ValueError(f"{path.name}: give {exercise_id} one to three graduated hints before its solution.")
            hint_items = [f"<li>{notes.paragraphs(required_text(item, 'exercise hint'))}</li>" for item in hints]
            answer = step_list(exercise, "solution", notes)
            reveal_hint = f'<ol class="study-hints">{"".join(hint_items)}</ol>' if hint_items else ""
            solution = f'<div class="study-solution">{answer}</div>'
            order = exercise_order[exercise_id] if english.is_dir() else len(exercises_html)
            markup = (f'<article class="study-exercise">{heading}<div class="study-prompt">{prompt}</div>'
                      f'<p class="study-source">{source_equations(exercise, "exercise")}{links(pages)}</p>'
                      f'<div class="study-staged">{reveal_hint}{solution}</div></article>')
            exercises_html.append((order, markup))
        plain_name = plain_prose(name)
        units.append({"n": number, "th": "t1", "title": plain_name, "short": plain_name,
                      "title_html": title_html, "idea_html": summary_html,
                      "idea": plain_prose(summary), "sections": sections, "map": mindmap,
                      "exercise_section": "".join(markup for _, markup in sorted(exercises_html)),
                      "footnotes": notes.section(), "traps_html": traps})
    if plan:
        for key, topic in plan.items():
            linked = topic_evidence[key]
            if any(source_id not in linked or topic["lesson"] not in taught[source_id]
                   for source_id in topic["evidence"]):
                raise ValueError(f"Lesson {topic['lesson']} has not taught all evidence for {key}: {topic['title']}.")
    missing = inventory.keys() - seen_exercises
    if missing:
        raise ValueError("Missing original exercises: " + ", ".join(sorted(missing)))
    notes_path = (english if english.is_dir() else job) / "coverage-notes.json"
    notes = read_json(notes_path) if notes_path.exists() else {}
    for key, note in notes.items():
        if key not in evidence_pages or note.get("status") not in EXCLUSIONS or key in taught:
            raise ValueError(f"Invalid or contradictory coverage decision: {key}")
        required_text(note.get("why"), "coverage reason")
    coverage = []
    incomplete = 0
    for page in manifest["pages"]:
        items = []
        for element in page["elements"]:
            key = element["id"]
            if key in taught:
                outcome = {"status": "covered", "lessons": sorted(taught[key])}
            else:
                outcome = notes.get(key, {"status": "unmapped"})
            incomplete += outcome["status"] in {"unmapped", "needs_review"}
            items.append({**element, **outcome})
        coverage.append({"page": page["page"], "label": page["label"], "elements": items})
    if english_check:
        write_json(english / "coverage.json", {"unresolved": incomplete, "pages": coverage})
        if incomplete:
            raise ValueError(f"{incomplete} unresolved elements. Review english/coverage.json before translating.")
        return
    write_json(job / "coverage.json", {"unresolved": incomplete, "pages": coverage})
    rows = ["# گزارش پوشش", "", "این گزارش تطبیق شناسه‌ها را می‌سنجد. صحت علمی نیازمند بازبینی است.", ""]
    for page in coverage:
        items = " · ".join(f"`{e['id']}` {e['status']}" for e in page["elements"])
        rows.append(f"- [{page['page']}](source.pdf#page={page['page']}) — {items or 'بدون محتوای شناسایی‌شده'}")
    write_text(job / "coverage.md", "\n".join(rows) + "\n")
    if incomplete and not args.draft:
        raise ValueError(f"{incomplete} unresolved elements. Review coverage.json or use build --draft.")
    page_map = []
    for page in coverage:
        lessons = sorted({n for e in page["elements"] for n in e.get("lessons", [])})
        excluded = sorted({EXCLUSION_LABELS[e["status"]] for e in page["elements"]
                           if e["status"] in EXCLUSION_LABELS and not e["id"].endswith("-visual")
                           and not (lessons and e["status"] in {"front_matter", "false_detection"})})
        page_map.append({"p": page["page"], "label": page["label"], "lessons": lessons, "excluded": excluded})
    if args.draft:
        title += " · پیش‌نویس"
    course = {"meta": {"title": title, "appTitle": title, "unitName": "Course",
                       "lang": "fa", "brand": "درس‌نامهٔ فارسی",
                       "storageKey": "pdf-study-" + manifest["fingerprint"][:24]},
              "sources": {str(u["n"]): "source.pdf" for u in units},
              "themes": {"t1": ["درس‌ها", ""]}, "confuse": sheet,
              "confuse_html": sheet_html, "coverage": page_map, "audited": not args.draft,
              "intro": intro_data(meta.get("intro"), units, manifest, required=staged and doctoral)}
    if standalone:
        embedded_images = {
            path: "data:image/png;base64," + b64encode((job / path).read_bytes()).decode("ascii")
            for path in figures
        }
        image_src = re.compile(r'src="(images/(?:[0-9]+|fig-[a-f0-9]+)\.png)"')
        def embed_images(match):
            return f'src="{embedded_images[match[1]]}"'
        for unit in units:
            for section in unit["sections"]:
                section["b"] = image_src.sub(embed_images, section["b"])
            unit["exercise_section"] = image_src.sub(embed_images, unit["exercise_section"])
    with TemporaryDirectory(dir=job) as temp:
        folder = Path(temp)
        write_json(folder / "course.json", course)
        for unit in units:
            write_json(folder / f"units/{unit['n']:04}.json", unit)
        with TemporaryDirectory(dir=job) as html_temp:
            target = Path(html_temp) / "study.html"
            source = job / "source.pdf"
            if not standalone:
                try:
                    (Path(html_temp) / "source.pdf").hardlink_to(source)
                except OSError:
                    shutil.copyfile(source, Path(html_temp) / "source.pdf")
            build_atlas(str(folder), str(target), embedded_pdf=source if standalone else None,
                        teaching_meta=TEACHING_META + MATH_META if revised else "")
            output = job / ("study-draft.html" if args.draft else "study.html")
            target.replace(output)
    print(f"Built {output}")
    return output, figures



def intro_data(spec, units, manifest, *, required):
    """Describe briefly what the guide holds. Counts come from the built content."""
    if spec is None:
        if required:
            raise ValueError("course.json needs a short intro: about, path and use.")
        spec = {}
    notes = ChapterFootnotes("intro")
    path, seen = [], []
    for part in spec.get("path", []):
        lessons = check_list(part, "lessons")
        seen.extend(lessons)
        path.append({"title": notes.text(required_text(part.get("title"), "intro part title")),
                     "text": notes.text(required_text(part.get("text"), "intro part text")), "lessons": lessons})
    if spec and seen != [unit["n"] for unit in units]:
        raise ValueError("The intro path must list every lesson once, in reading order.")
    about = notes.paragraphs(required_text(spec["about"], "intro about")) if spec else ""
    use = notes.paragraphs(required_text(spec["use"], "intro use")) if spec else ""
    everything = [section["b"] for unit in units for section in unit["sections"]]
    return {"about": about, "use": use, "path": path, "footnotes": notes.section(),
            "pages": len(manifest["pages"]), "lessons": len(units),
            "exercises": sum(unit["exercise_section"].count('class="study-exercise"') for unit in units),
            "simulations": sum(body.count('class="study-simulation"') for body in everything),
            "figures": sum(body.count("<figure>") for body in everything)}


def english_revision(job):
    english = job / "english"
    files = [english / "course.json", english / "review.md", english / "exercises.json",
             *sorted((english / "lessons").glob("*.json"))]
    for name in ("coverage-notes.json", "teaching-plan.json", "audit-notes.json",
                 "math-checks.json", "independent-review.json"):
        checkpoint = english / name
        if checkpoint.is_file():
            files.append(checkpoint)
    entries = [[p.relative_to(job).as_posix(), file_sha256(p)] for p in files]
    entries.append(["source", read_json(job / "manifest.json")["fingerprint"]])
    return sha256(json.dumps(entries).encode()).hexdigest()


def lesson_text(lesson):
    return "\n".join(text for _, text in prose_slots(lesson, PROSE_FIELDS)) + "\n" + "\n".join(
        item["cite"] for item in lesson.get("literature", []))


def audit(args):
    """Compare source equations, cited works and page weight with the English lessons."""
    job = args.job.resolve()
    english = job / "english"
    manifest = read_json(job / "manifest.json")
    lessons = [read_json(path) for path in sorted((english / "lessons").glob("*.json"))]
    prose = ENGLISH_TERM.sub(lambda m: m[1], "\n".join(map(lesson_text, lessons)))
    listed = {label for lesson in lessons for obj in [*lesson["blocks"], *lesson.get("exercises", [])]
              for label in obj.get("equations", [])}
    notes_path = english / "audit-notes.json"
    accepted = read_json(notes_path) if notes_path.is_file() else {}
    for key, why in accepted.items():
        required_text(why, f"audit note {key}")
    problems, used, rows = [], set(), []

    def report(key, page, message):
        if key in accepted:
            used.add(key)
        else:
            problems.append(f"page {page}: {message} [{key}]")

    taught = defaultdict(list)
    for lesson in lessons:
        for obj in [*lesson["blocks"], *lesson.get("exercises", [])]:
            size = len(lesson_text(obj).split()) / len(obj["evidence"])
            for key in obj["evidence"]:
                taught[key].append((lesson["number"], size))
    for page in manifest["pages"]:
        source = (job / page["file"]).read_text(encoding="utf-8")
        for label in equation_labels(source):
            if label not in listed:
                report(f"equation {label}", page["page"], f"numbered equation ({label}) is not taught")
        for name, year in sorted(citations(source)):
            if not cited_in(name, year, prose):
                report(f"{name} {year}", page["page"], f"cited work {name} ({year}) is not mentioned")
        words = len(re.findall(r"[A-Za-z]{2,}", source))
        weight = sum(size for e in page["elements"] for _, size in taught[e["id"]])
        where = sorted({n for e in page["elements"] for n, _ in taught[e["id"]]})
        rows.append(f"| {page['page']} | {words} | {round(weight)} | {', '.join(map(str, where)) or '-'} |")
    stale = sorted(accepted.keys() - used)
    if stale:
        problems.append("audit notes that match nothing: " + ", ".join(stale))
    write_text(english / "coverage-audit.md", "\n".join([
        "# Source coverage audit", "", f"Open findings: {len(problems)}", "",
        *[f"- {item}" for item in problems], "", "| PDF page | Source words | Lesson words citing it | Lessons |",
        "|---|---|---|---|", *rows, ""]))
    if problems:
        preview = "\n".join(problems[:60])
        raise ValueError(f"{len(problems)} coverage findings. Teach them or explain each in "
                         f"english/audit-notes.json.\n{preview}")
    print(f"AUDIT: {len(rows)} pages, no open findings, {len(used)} explained")


def check_math(args):
    from study_checks import check_outcome
    job = args.job.resolve()
    english = job / "english"
    spec = read_json(english / "math-checks.json")
    checks, skipped = check_list(spec, "checks"), spec.get("skipped", {})
    lessons = {read_json(path)["number"]: read_json(path) for path in sorted((english / "lessons").glob("*.json"))}
    failures, jobs = [], []
    for check in checks:
        required_text(check.get("claim"), "checked claim")
        jobs.append((check, lessons[check["lesson"]]["blocks"][check["block"]]["simulation"]
                     if check["kind"] == "simulation" else None))
    # Symbolic simplification is slow, so larger sets are shared between a few processes.
    if len(jobs) > 20:
        with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
            outcomes = list(pool.map(check_outcome, jobs, chunksize=4))
    else:
        outcomes = map(check_outcome, jobs)
    for (check, _), outcome in zip(jobs, outcomes):
        if outcome:
            failures.append(f"lesson {check['lesson']}: {check['claim']}: {outcome}")
    covered = {check["lesson"] for check in checks}
    for number in lessons:
        if number not in covered and not str(skipped.get(str(number), "")).strip():
            failures.append(f"lesson {number}: no math check and no reason under skipped")
    simulated = {(check["lesson"], check["block"]) for check in checks if check["kind"] == "simulation"}
    for number, lesson in lessons.items():
        for index, block in enumerate(lesson["blocks"]):
            if "simulation" in block and (number, index) not in simulated:
                failures.append(f"lesson {number}, block {index}: simulation formula has no check")
    if failures:
        raise ValueError(f"{len(failures)} math findings.\n" + "\n".join(failures))
    print(f"MATH: {len(checks)} checks passed")


def check_independent_review(job):
    """Require a reviewer other than the author to have read every lesson."""
    path = job / "english" / "independent-review.json"
    if not path.is_file():
        raise ValueError("Have a fresh reviewer compare the lessons with the PDF and write "
                         "english/independent-review.json. See references/review.md.")
    review = read_json(path)
    required_text(review.get("reviewer"), "reviewer")
    lessons = {read_json(p)["number"] for p in (job / "english" / "lessons").glob("*.json")}
    if set(review.get("lessons_read", [])) != lessons:
        raise ValueError("The independent review must cover every lesson.")
    for index, finding in enumerate(review.get("findings", []), 1):
        for field in ("claim", "problem", "evidence"):
            required_text(finding.get(field), f"finding {index} {field}")
        if finding.get("status") not in {"fixed", "rejected"}:
            raise ValueError(f"Independent review finding {index} is still open.")
        required_text(finding.get("resolution"), f"finding {index} resolution")
    print(f"REVIEW: {len(review.get('findings', []))} findings resolved")


def extract_text(args):
    """Write approved English prose as plain-text slots for translation."""
    job = args.job.resolve()
    english = job / "english"
    for path in [english / "course.json", *sorted((english / "lessons").glob("*.json"))]:
        slots = list(prose_slots(read_json(path), PROSE_FIELDS))
        write_slots(job / "translation" / "en" / f"{path.stem}.txt", slots)
        print(f"{path.stem}: {len(slots)} passages")


def pair_text(args):
    """Turn ordered Persian drafts into keyed passages."""
    folder = args.job.resolve() / "translation"
    drafts = sorted((folder / "draft").glob("*.txt"))
    if not drafts:
        raise ValueError("Write Persian passages in translation/draft/<name>.txt first.")
    for path in drafts:
        try:
            slots = pair(read_slots(folder / "en" / path.name), path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        write_slots(folder / "fa" / path.name, slots)
        print(f"{path.stem}: {len(slots)} passages")


def localize(args):
    """Merge Persian slots with the reviewed structure."""
    job = args.job.resolve()
    english = job / "english"
    revision = read_json(english / "approved.json")
    for path in [english / "course.json", *sorted((english / "lessons").glob("*.json"))]:
        translated = read_slots(job / "translation" / "fa" / f"{path.stem}.txt")
        source = read_json(path)
        slots = dict(prose_slots(source, PROSE_FIELDS))
        extra = translated.keys() - slots.keys()
        if extra:
            raise ValueError(f"{path.stem}: unknown passages {sorted(extra)[:5]}")
        try:
            result = merge(source, translated, PROSE_FIELDS)
        except ValueError as exc:
            raise ValueError(f"{path.stem}: {exc}") from exc
        for item in number_differences(slots, translated):
            print(f"CHECK NUMBERS {path.stem} {item}")
        target = job / path.relative_to(english)
        write_json(target, {**result, **revision} if path.name == "course.json" else result)
    check_translation(job)
    print("LOCALIZED")


ARCHIVED = ("course.json", "manifest.json", "persian-review.md", "coverage.json")


def write_archive(job):
    """Keep reviewed text so one lesson can be corrected without a full rebuild."""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in ARCHIVED:
            if (job / name).is_file():
                bundle.write(job / name, name)
        for folder in ("english", "lessons", "translation"):
            for path in sorted((job / folder).rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(job).as_posix())
    target = ROOT / "archive" / f"{job.name}.zip"
    write_bytes(target, buffer.getvalue())
    return target


def restore_archive(job):
    source = ROOT / "archive" / f"{job.name}.zip"
    if not source.is_file() or (job / "english").exists():
        return False
    with zipfile.ZipFile(source) as bundle:
        archived = json.loads(bundle.read("manifest.json"))
        if archived["fingerprint"] != read_json(job / "manifest.json")["fingerprint"]:
            print("Archive skipped: extraction differs, so its source IDs may not match.", file=sys.stderr)
            return False
        for name in bundle.namelist():
            target = (job / name).resolve()
            if name.endswith("/") or name == "manifest.json" or not target.is_relative_to(job.resolve()):
                continue
            write_bytes(target, bundle.read(name))
    return True


def seal_english(args):
    job = args.job.resolve()
    english = job / "english"
    review = english / "review.md"
    if not review.is_file() or not review.read_text(encoding="utf-8-sig").strip():
        raise ValueError("Write the English scientific review in english/review.md before sealing.")
    build(SimpleNamespace(job=job, draft=False), english_check=True)
    if read_json(job / "manifest.json").get("schema", 1) >= 3:
        audit(SimpleNamespace(job=job))
        check_math(SimpleNamespace(job=job))
        check_independent_review(job)
    revision = english_revision(job)
    write_json(english / "approved.json", {"english_review": revision})
    print(f"ENGLISH_REVIEW: {revision}")


def compare_translation(source, localized, path, prose=False):
    if type(source) is not type(localized):
        raise ValueError(f"{path}: translation changed the value type.")
    if isinstance(source, dict):
        if source.keys() != localized.keys():
            raise ValueError(f"{path}: translation added or removed a field.")
        for field, value in source.items():
            compare_translation(value, localized[field], f"{path}.{field}", field in PROSE_FIELDS)
    elif isinstance(source, list):
        if len(source) != len(localized):
            raise ValueError(f"{path}: translation changed the number of items.")
        for index, (original, translated) in enumerate(zip(source, localized)):
            compare_translation(original, translated, f"{path}[{index}]", prose)
    elif prose and isinstance(source, str):
        field = path.rsplit(".", 1)[-1]
        if field in {"summary", "definition", "text", "prompt", "hint", "image_caption"}:
            words = re.findall(r"[A-Za-z]{2,}", plain_prose(localized))
            if len(words) >= 5 and not PERSIAN_LETTER.search(plain_prose(localized)):
                raise ValueError(f"{path}: learner-facing prose is still in English.")
        reviewed_terms = sorted(ENGLISH_TERM.findall(source))
        if reviewed_terms and reviewed_terms != sorted(ENGLISH_TERM.findall(localized)):
            raise ValueError(f"{path}: translation changed marked English technical terms.")
        # Persian word order may move a formula, but no formula may change, vanish or appear.
        if sorted(INLINE_MATH.findall(source)) != sorted(INLINE_MATH.findall(localized)):
            raise ValueError(f"{path}: translation changed reviewed inline formulas.")
    elif source != localized:
        raise ValueError(f"{path}: translation changed reviewed technical data.")


def check_translation(job):
    english = job / "english"
    approval = english / "approved.json"
    if not approval.is_file():
        raise ValueError("Validate and seal the English draft before building the Persian HTML.")
    revision = read_json(approval)["english_review"]
    if revision != english_revision(job):
        raise ValueError("The English draft changed after review. Review and seal it again.")
    course = read_json(job / "course.json")
    if course.pop("english_review", None) != revision:
        raise ValueError("Persian course.json must reference the current English review.")
    compare_translation(read_json(english / "course.json"), course, "course")
    original = {p.name: p for p in (english / "lessons").glob("*.json")}
    translated = {p.name: p for p in (job / "lessons").glob("*.json")}
    if original.keys() != translated.keys():
        raise ValueError("Persian lesson files must match the reviewed English lesson list.")
    for name in sorted(original):
        original_lesson = read_json(original[name])
        translated_lesson = read_json(translated[name])
        for retired in ("cards", "quiz"):
            original_lesson.pop(retired, None)
            translated_lesson.pop(retired, None)
        compare_translation(original_lesson, translated_lesson, name)


def refresh(args):
    """Export or edit the prose of a published guide and rebuild it with the current reader."""
    source = args.html.resolve()
    course, pdf = read_guide(source)
    if args.export:
        reader = Passages()
        visit(course, reader)
        write_slots(args.export / "text.txt", reader.rows)
        print(f"EXPORTED: {len(reader.rows)} passages to {args.export / 'text.txt'}")
        return
    edits, extra = {}, {}
    if args.edits:
        for path in sorted(args.edits.glob("*.txt")):
            changed = read_slots(path)
            repeated = edits.keys() & changed.keys()
            if repeated:
                raise ValueError(f"{path.name}: passages edited twice: {sorted(repeated)[:5]}")
            edits.update(changed)
        if (args.edits / "additions.json").is_file():
            extra = read_json(args.edits / "additions.json")
    visit(course, Passages(edits, lambda text: plain_text_html(fa_digits_in_prose(text))))
    for unit in course["units"]:
        key, notes = str(unit["n"]), ChapterFootnotes(f"new-{unit['n']}")
        for section in unit["sections"]:
            section["b"] = OLD_SIMULATION.sub(modern_simulation, section["b"])
        for item in extra.get("simulations", []):
            if str(item["lesson"]) == key:
                section = unit["sections"][item["section"]]
                if item.get("replace"):
                    section["b"] = re.sub(r'<figure class="study-simulation".*?</figure>', "", section["b"], flags=re.S)
                body, mark, tail = section["b"].rpartition('<p class="study-source">')
                section["b"] = body + simulation_html(item["spec"], notes) + mark + tail
        if key in extra.get("literature", {}):
            unit["sections"].append(literature_section(extra["literature"][key], notes))
        unit["exercise_section"] = modern_exercises(unit["exercise_section"], extra.get("hints", {}).get(key, {}), notes)
        if notes.entries:
            raise ValueError(f"Lesson {key}: added passages cannot introduce new footnotes.")
        for field in ("title_html", "idea_html", "footnotes", "exercise_section"):
            unit[field] = fa_markup(unit.get(field, ""))
        unit["traps_html"] = [fa_markup(item) for item in unit["traps_html"]]
        for section in unit["sections"]:
            section["h"], section["b"] = fa_markup(section["h"]), fa_markup(section["b"])
        unit["map"] = [[stripped(section["h"]), lead(section["b"]), []] for section in unit["sections"]
                       if stripped(section["h"]) not in {"هدف‌های یادگیری", "واژه‌نامه", "راهنمای ادبیات"}]
        unit["short"] = unit["title"]
    course["confuse"] = [[unit["title"], unit["idea"]] for unit in course["units"]]
    course["confuse_html"] = [[unit["title_html"], unit["idea_html"], ""] for unit in course["units"]]
    course["meta"].update(appTitle=course["meta"]["title"], brand=course["meta"]["title"])
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        write_bytes(folder / "source.pdf", pdf)
        with pymupdf.open(folder / "source.pdf") as doc:
            course["coverage"] = page_map(course, len(doc), extra.get("excluded_pages", {}))
        if "intro" in extra or "intro" not in course:
            course["intro"] = intro_data(extra.get("intro"), course["units"], {"pages": course["coverage"]},
                                         required="intro" not in course)
        units = course.pop("units")
        write_json(folder / "work" / "course.json", course)
        for unit in units:
            write_json(folder / "work" / f"units/{unit['n']:04}.json", unit)
        build_atlas(str(folder / "work"), str(folder / "study.html"), embedded_pdf=folder / "source.pdf",
                    teaching_meta=TEACHING_META + MATH_META)
        target = (args.output or source).resolve()
        write_bytes(target, (folder / "study.html").read_bytes())
    print(f"REFRESHED: {len(edits)} edited passages in {target}")


def fa_digits_in_prose(text):
    """Use Persian digits for numbers that stand alone in Persian text, not inside Latin notation."""
    return re.sub(r"(?<![A-Za-z0-9_.^/+*=-])\d+(?:\.\d+)?(?![A-Za-z0-9_^/*=])",
                  lambda m: fa_digits(m[0]).replace(".", "٫"), text)


def fa_markup(markup):
    """Persian digits in generated labels of older guides."""
    markup = re.sub(r"(صفحهٔ |پاورقی |تمرین )(\d+)", lambda m: m[1] + fa_digits(m[2]), markup)
    markup = re.sub(r"(?<=[آ-ی])[–—](?=[آ-ی])", "\u200c", markup)
    return re.sub(r'(aria-label="پاورقی [^"]*">)(\d+)(</a>)', lambda m: m[1] + fa_digits(m[2]) + m[3], markup)


def finish(args):
    job = args.job.resolve()
    if not job.is_relative_to(ROOT / "runs"):
        raise ValueError(f"Run this from the study workspace. Current workspace: {ROOT}")
    name = job.relative_to(ROOT / "runs")
    if len(name.parts) != 1:
        raise ValueError("Finish expects one direct job folder inside runs/.")
    if (job / "english").is_dir():
        review = job / "persian-review.md"
        if not review.is_file() or not review.read_text(encoding="utf-8-sig").strip():
            raise ValueError("Complete the Persian readability and fidelity review before publishing.")
    built, _ = build(SimpleNamespace(job=job, draft=False), standalone=True)
    output = ROOT / "output" / name
    if output.is_symlink() or output.parent.is_symlink():
        raise ValueError("Use a local output directory owned by the study project.")
    output.mkdir(parents=True, exist_ok=True)
    final = output / f"{output_name(job)}.html"
    sidecars = previous_output_assets(output, job)
    with TemporaryDirectory(dir=output) as temp:
        draft = Path(temp) / final.name
        shutil.copyfile(built, draft)
        draft.replace(final)
    revised = read_json(job / "manifest.json").get("schema", 1) >= 2
    if not published(job, revised=revised):
        raise RuntimeError("Standalone HTML did not pass publication verification.")
    for path in sidecars:
        path.unlink()
    old_images = output / "images"
    if sidecars and old_images.is_dir() and not old_images.is_symlink() and not any(old_images.iterdir()):
        old_images.rmdir()
    archive = write_archive(job)
    shutil.rmtree(job)
    print(f"ARCHIVE: {archive}")
    print(f"RESULT: {final}")


def previous_output_assets(output, job):
    source = output / "source.pdf"
    prior = output / "study.html"
    if not prior.is_file() or prior.is_symlink() or not source.is_file() or source.is_symlink():
        return []
    if file_sha256(source) != file_sha256(job / "source.pdf"):
        return []
    prior_html = prior.read_text(encoding="utf-8")
    if "<script>const COURSE=" not in prior_html or STANDALONE_META in prior_html:
        return []
    image_dir = output / "images"
    images = []
    if not image_dir.is_symlink():
        image_names = set(re.findall(r'images/([0-9]+\.png)', prior_html))
        images = [image_dir / name for name in image_names
                  if (image_dir / name).is_file() and not (image_dir / name).is_symlink()]
    return [source, *images]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    step = actions.add_parser("start")
    step.add_argument("pdf", type=Path, nargs="?")
    mode = step.add_mutually_exclusive_group()
    mode.add_argument("--marker-md", type=Path)
    mode.add_argument("--marker-pages")
    step.add_argument("--marker-version")
    step.add_argument("--ocr-language", default="eng")
    step.add_argument("--rebuild", action="store_true")
    step.set_defaults(run=start)
    step = actions.add_parser("seal-english")
    step.add_argument("job", type=Path)
    step.set_defaults(run=seal_english)
    step = actions.add_parser("finish")
    step.add_argument("job", type=Path)
    step.set_defaults(run=finish)
    for name, action in (("audit", audit), ("check-math", check_math),
                         ("extract-text", extract_text), ("pair-text", pair_text), ("localize", localize)):
        step = actions.add_parser(name)
        step.add_argument("job", type=Path)
        step.set_defaults(run=action)
    step = actions.add_parser("refresh")
    step.add_argument("html", type=Path)
    step.add_argument("--export", type=Path)
    step.add_argument("--edits", type=Path)
    step.add_argument("--output", type=Path)
    step.set_defaults(run=lambda args: refresh(args))
    step = actions.add_parser("prepare")
    step.add_argument("pdf", type=Path)
    step.add_argument("job", type=Path)
    step.add_argument("--marker-md", type=Path)
    step.add_argument("--marker-version")
    step.add_argument("--ocr-language", default="eng")
    step.add_argument("--batch-pages", type=int, choices=range(1, 51), default=8)
    step.set_defaults(run=prepare)
    step = actions.add_parser("render")
    step.add_argument("job", type=Path)
    step.add_argument("pages")
    step.set_defaults(run=render)
    step = actions.add_parser("figures")
    step.add_argument("job", type=Path)
    step.add_argument("--pages")
    step.add_argument("--box", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"))
    step.set_defaults(run=preview_figures)
    step = actions.add_parser("measure")
    step.add_argument("job", type=Path)
    step.add_argument("--encoding", default="o200k_base")
    step.set_defaults(run=measure)
    step = actions.add_parser("build")
    step.add_argument("job", type=Path)
    step.add_argument("--draft", action="store_true")
    step.set_defaults(run=build)
    args = parser.parse_args()
    try:
        args.run(args)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError, ET.ParseError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
