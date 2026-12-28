"""Find source content that extraction or teaching could silently miss."""
import re

import numpy
import pymupdf

EQUATION_LABEL = re.compile(r"^\(([A-Z]?\d{0,2}\.\d{1,3}[a-z]?)\)$")
CITATION = re.compile(
    r"([A-Z][A-Za-zÀ-ÿ'’\-]+)(?:,?\s+(?:Jr\.|et al\.),?)?,?\s*\(?\s*((?:19|20)\d\s?\d)\s?[a-z]?\b")
MONTHS = {"January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December", "In", "By", "Since", "During",
          "Between", "After", "Before", "Until", "From", "The", "Act", "Early", "Late",
          "Chapter", "Section", "Page", "Post"}


def unextracted_regions(page, boxes, *, cell=6):
    """Return boxes of visible ink outside every extracted text or figure box.

    Equations placed as pictures leave no text block. Comparing rendered ink with
    the extracted boxes is what reveals them.
    """
    pixmap = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY, alpha=False, annots=False)
    ink = numpy.frombuffer(pixmap.samples, dtype=numpy.uint8).reshape(pixmap.height, pixmap.stride)
    ink = (ink[:, :pixmap.width] < 150).copy()
    for x0, y0, x1, y1 in boxes:
        ink[max(0, int(y0) - 3):int(y1) + 4, max(0, int(x0) - 3):int(x1) + 4] = False
    rows, columns = pixmap.height // cell + 1, pixmap.width // cell + 1
    counts = numpy.zeros((rows, columns), dtype=int)
    ys, xs = numpy.nonzero(ink)
    numpy.add.at(counts, (ys // cell, xs // cell), 1)
    waiting = {(int(r), int(c)) for r, c in zip(*numpy.nonzero(counts))}
    regions = []
    while waiting:
        stack, group = [waiting.pop()], []
        while stack:
            r, c = stack.pop()
            group.append((r, c))
            for near in ((r + dr, c + dc) for dr in (-1, 0, 1) for dc in (-3, -2, -1, 0, 1, 2, 3)):
                if near in waiting:
                    waiting.remove(near)
                    stack.append(near)
        r0, r1 = min(r for r, _ in group), max(r for r, _ in group)
        c0, c1 = min(c for _, c in group), max(c for _, c in group)
        box = [c0 * cell, r0 * cell, min((c1 + 1) * cell, pixmap.width), min((r1 + 1) * cell, pixmap.height)]
        amount = int(sum(counts[r, c] for r, c in group))
        at_edge = box[0] < 8 or box[1] < 8 or box[2] > pixmap.width - 8 or box[3] > pixmap.height - 8
        if not at_edge and amount >= 36 and box[2] - box[0] >= 18 and box[3] - box[1] >= 6:
            regions.append([float(v) for v in box])
    return sorted(regions, key=lambda b: (b[1], b[0]))


def damaged_formula(text):
    """Flag text blocks whose tokens look like a broken two-dimensional formula."""
    tokens = text.split()
    if len(tokens) < 5:
        return False
    short = sum(len(token) <= 2 for token in tokens) / len(tokens)
    return short > .5 and bool(re.search(r"[=+<>\[\]{}]", text))


def equation_labels(text):
    return [match[1] for line in text.splitlines() if (match := EQUATION_LABEL.match(line.strip()))]


def citations(text):
    text = re.sub(r"[\u00ad]\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    found = set()
    for match in CITATION.finditer(text):
        name, year = match[1], match[2].replace(" ", "")
        if name not in MONTHS and len(name) > 2:
            found.add((name, year))
    return found


def cited_in(name, year, taught):
    return re.search(re.escape(name) + r"[^.;]{0,90}?" + year, taught) is not None
