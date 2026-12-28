"""Locate figure candidates and render bounded regions in visual PDF coordinates."""

import math
import re

import pymupdf

CAPTION = re.compile(
    r"^\s*((?:fig(?:ure)?\.?|exhibit)\s+(?:[A-Z]\.\d+|\d+)(?:[.\-]\d+)*[a-z]?)"
    r"(?![.\-]\d)(?=$|\s|[:.])", re.IGNORECASE
)


def visual_box(page, box):
    return pymupdf.Rect(box) * page.rotation_matrix & page.rect


def combined(boxes):
    result = pymupdf.Rect()
    for box in boxes:
        result |= box
    return result


def coordinates(box):
    return [round(value, 2) for value in box]


def checked_box(page, values):
    if not isinstance(values, (tuple, list)) or len(values) != 4 or not all(
        type(value) in (int, float) and math.isfinite(value) for value in values
    ):
        raise ValueError("A crop needs four finite PDF coordinates: x0,y0,x1,y1.")
    box = pymupdf.Rect(values)
    if not page.rect.contains(box) or min(box.width, box.height) < 8:
        raise ValueError("The crop must be inside the page and at least 8 × 8 PDF points.")
    if box.get_area() >= .86 * page.rect.get_area() or (
        box.width >= .94 * page.rect.width and box.height >= .91 * page.rect.height
    ):
        raise ValueError("Select just the figure and its labels. Near-full-page crops are disabled.")
    return box


def crop_image(page, values, dpi=190):
    box = checked_box(page, values)
    return page.get_pixmap(clip=box, dpi=dpi, alpha=False, annots=False)


def _caption_and_prose(page, text_dict):
    captions, lines, prose = [], [], []
    for block in text_dict["blocks"]:
        rows = []
        for line in block.get("lines", []):
            content = "".join(span["text"] for span in line["spans"]).strip()
            if content:
                rows.append((visual_box(page, line["bbox"]), content, line["spans"]))
        for index, (box, content, spans) in enumerate(rows):
            match = CAPTION.match(content)
            if match and (
                not content[match.end():].strip()
                or (index == 0 and content[match.end():].lstrip().startswith((":", ". ", "–", "—"))
                    and len(rows) <= 4)
                or (index == 0 and spans[0]["flags"] & pymupdf.TEXT_FONT_BOLD)
            ):
                continuation = [r for r in rows[index + 1:] if not CAPTION.match(r[1])]
                # Hull and similar books emit the number and caption on the same
                # visual line; neighboring lines in that block may wrap it.
                caption = combined([box, *(r[0] for r in continuation)])
                captions.append((caption, match[1]))
                break
        else:
            lines.extend((box, content) for box, content, _ in rows)
            if sum(len(content) >= 55 for _, content, _ in rows) >= 2:
                prose.extend(box for box, _, _ in rows)
    return sorted(captions, key=lambda pair: (pair[0].y0, pair[0].x0)), lines, prose


def _overlap_x(a, b):
    return max(0, min(a.x1, b.x1) - max(a.x0, b.x0))


def _near_caption(page, caption, other_captions, rules, graphics, lines, prose):
    # Compute a corridor on each side of the caption. Publisher rules, adjacent
    # captions and body paragraphs stop the corridor before the next figure.
    borders = rules + prose + other_captions
    center_x = (caption.x0 + caption.x1) / 2
    neighbors = [r for r in other_captions if abs(r.y0 - caption.y0) < 24]
    left = max((r.x1 for r in neighbors if r.x1 < center_x), default=0)
    right = min((r.x0 for r in neighbors if r.x0 > center_x), default=page.rect.width)
    zones = [
        pymupdf.Rect(left, max((r.y1 for r in borders
                             if r.y1 <= caption.y0 and _overlap_x(r, caption) > 8), default=0),
                     right, caption.y0 - .5),
        pymupdf.Rect(left, caption.y1 + .5, right,
                     min((r.y0 for r in borders
                          if r.y0 >= caption.y1 and _overlap_x(r, caption) > 8),
                         default=page.rect.height)),
    ]
    choices = []
    for zone in zones:
        picks = [r for r in graphics if (r & zone).get_area() >= .97 * r.get_area()
                 and (r & pymupdf.Rect(caption.x0 - 50, zone.y0, caption.x1 + 50, zone.y1)).width > 0]
        if not picks:
            continue
        above = zone.y1 <= caption.y1
        gap = caption.y0 - max(r.y1 for r in picks) if above else min(r.y0 for r in picks) - caption.y1
        if gap <= 64:
            choices.append((gap, zone, combined(picks)))
    if not choices:
        return None
    _, zone, art = min(choices, key=lambda choice: choice[0])
    vicinity = pymupdf.Rect(art.x0 - 24, art.y0 - 48, art.x1 + 24, art.y1 + 33) & zone
    labels = [box for box, content in lines if len(content) <= 54
              and (box & vicinity).get_area() >= .55 * box.get_area()]
    return _padded(page, combined([art, *labels]), zone)


def _padded(page, art, fence):
    box = (art + (-6, -5, 6, 5)) & fence & page.rect
    try:
        return coordinates(checked_box(page, coordinates(box)))
    except ValueError:
        return None


def figure_candidates(page, text_dict, raster, drawings):
    rules, content = [], []
    for drawing in drawings:
        rect = visual_box(page, drawing["rect"])
        if rect.width >= .40 * page.rect.width and rect.height <= 4 and drawing.get("fill"):
            rules.append(rect)
        else:
            content.append(drawing)
    vector = [visual_box(page, box + (-1, -1, 1, 1)) for box in page.cluster_drawings(
        drawings=content, x_tolerance=9, y_tolerance=9, final_filter=False
    )] if content else []
    captions, lines, prose = _caption_and_prose(page, text_dict)
    graphics = [r for r in [*vector, *raster]
                if ((r.width >= 12 and r.height >= 16) or r.width >= 60)
                and r.get_area() < .86 * page.rect.get_area()
                and sum((r & line).get_area() > .7 * line.get_area() for line in prose) < 3]
    candidates = []
    for caption, label in captions:
        box = _near_caption(page, caption, [other for other, _ in captions if other != caption],
                            rules, graphics, lines, prose)
        candidates.append({"caption_hint": label, "bbox": box, "method": "caption"})
    for art in sorted(graphics, key=lambda r: (r.y0, r.x0)):
        if any(c["bbox"] and (art & pymupdf.Rect(c["bbox"])).get_area() > .5 * art.get_area()
               for c in candidates):
            continue
        # Standalone vector text ornaments are common. Captionless candidates
        # need real area or a placed raster object; scanned sheets are excluded.
        embedded = art in raster
        if art.get_area() < (.008 if embedded else .025) * page.rect.get_area():
            continue
        vicinity = (art + (-18, -15, 18, 17)) & page.rect
        labels = [box for box, content in lines if len(content) <= 48 and vicinity.contains(box)]
        box = _padded(page, combined([art, *labels]), page.rect)
        if box:
            candidates.append({"caption_hint": "", "bbox": box, "method": "raster" if embedded else "vector"})
    return candidates
