"""Upgrade a published guide: export its Persian prose, apply edits, rebuild with the current reader."""
from base64 import b64decode
import html
import json
import re

BLOCKS = "p|h1|h2|h3|h4|ol|ul|li|div|table|thead|tbody|tr|td|th|caption|details|summary|figure|figcaption|dl|dt|dd|svg|article|section|pre|label"
LEAF = re.compile(rf"<(p|h3|li|td|th|caption|summary|figcaption|dt|dd)\b([^>]*)>((?:(?!<(?:{BLOCKS})\b).)*?)</\1>", re.S)
LABEL = re.compile(r"(<label><span>)(.*?)(</span><output)", re.S)
SERIES = re.compile(r'(<span class="sim-series sim-series-\d">)(.*?)(</span><output)', re.S)
ATOM = re.compile(r'<span class="study-inline-math".*?</math></span>|<span class="study-(?:person|citation)".*?</span>(?!<sup)'
                  r'|<sup\b.*?</sup>|<a\b.*?</a>|<output\b.*?</output>|<bdi\b[^>]*>(?P<ltr>[^<]*)</bdi>|<[^>]+>', re.S)
TOKEN = re.compile(r"\{(\d+)(?::[^{}]*)?\}")


def read_guide(path):
    """Return the course data and the embedded PDF of a published guide."""
    page = path.read_text(encoding="utf-8")
    course, _ = json.JSONDecoder().raw_decode(page[page.index("const COURSE=") + len("const COURSE="):])
    source = re.search(r'<script id="embedded-source"[^>]*>(.*?)</script>', page, re.S)
    if not source:
        raise ValueError("This HTML has no embedded PDF, so it is not a published guide.")
    return course, b"".join(b64decode(line) for line in source[1].split())


def to_text(markup):
    """Turn inline HTML into editable text. Formulas, names and links become numbered tokens."""
    tokens = []

    def token(match):
        if match["ltr"] is not None:
            return match["ltr"]
        tokens.append(match[0])
        shown = re.search(r'data-latex="([^"]*)"', match[0])
        shown = shown[1] if shown else re.sub(r"<sup\b.*?</sup>|<[^>]+>", "", match[0], flags=re.S)
        shown = re.sub(r"[{}]", "", html.unescape(shown)).strip()
        return "{%d%s}" % (len(tokens), ":" + shown if shown else "")

    return html.unescape(ATOM.sub(token, markup)), tokens


def from_text(text, tokens, render, where):
    used = [int(number) for number in TOKEN.findall(text)]
    if sorted(used) != list(range(1, len(tokens) + 1)):
        raise ValueError(f"{where}: keep every numbered token exactly once.")
    parts, start = [], 0
    for match in TOKEN.finditer(text):
        parts += [render(text[start:match.start()]), tokens[int(match[1]) - 1]]
        start = match.end()
    return "".join(parts) + render(text[start:])


class Passages:
    """Visit every learner-facing passage in a stable order, reading or replacing it."""

    def __init__(self, edits=None, render=html.escape):
        self.edits, self.render, self.rows, self.used = edits or {}, render, [], set()

    def inline(self, key, markup):
        text, tokens = to_text(markup)
        if not re.search(r"[آ-ی]", text):
            return markup
        self.rows.append((key, text))
        if key not in self.edits or self.edits[key] == text:
            self.used.add(key)
            return markup
        self.used.add(key)
        return from_text(self.edits[key], tokens, self.render, key)

    def plain(self, key, text):
        self.rows.append((key, text))
        self.used.add(key)
        return self.edits.get(key, text)

    def markup(self, key, value):
        counter = iter(range(1, 1_000_000))

        def leaf(match):
            if "study-source" in match[2] or "sim-series" in match[3] or not match[3].strip():
                return match[0]
            return f"<{match[1]}{match[2]}>{self.inline(f'{key}.{next(counter)}', match[3])}</{match[1]}>"

        def wrapped(match):
            return match[1] + self.inline(f"{key}.{next(counter)}", match[2]) + match[3]

        value = LEAF.sub(leaf, value)
        return SERIES.sub(wrapped, LABEL.sub(wrapped, value))


def visit(course, passages):
    """Pass all prose through `passages` and keep the derived copies consistent."""
    course["meta"]["title"] = passages.plain("title", course["meta"]["title"])
    for unit in course["units"]:
        key = str(unit["n"])
        unit["title_html"] = passages.inline(f"{key}.title", unit.get("title_html") or html.escape(unit["title"]))
        unit["idea_html"] = passages.inline(f"{key}.idea", unit.get("idea_html") or html.escape(unit["idea"]))
        unit["title"], unit["idea"] = stripped(unit["title_html"]), stripped(unit["idea_html"])
        for index, section in enumerate(unit["sections"]):
            section["h"] = passages.inline(f"{key}.s{index}", section["h"])
            section["b"] = passages.markup(f"{key}.s{index}", section["b"])
        unit["traps_html"] = [passages.inline(f"{key}.t{index}", item) for index, item in enumerate(unit.get("traps_html", []))]
        unit["exercise_section"] = passages.markup(f"{key}.x", unit.get("exercise_section", ""))
    unknown = passages.edits.keys() - passages.used
    if unknown:
        raise ValueError(f"Edits for unknown passages: {sorted(unknown)[:5]}")


def stripped(markup):
    markup = re.sub(r"<sup\b.*?</sup>", "", markup, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", markup))).strip()


def lead(markup):
    """First formula-free sentence, used as a description in the concept map."""
    paragraph = re.search(r"<p>(.*?)</p>", markup, re.S)
    if not paragraph:
        return ""
    for sentence in re.split(r"(?<=[.؟!])\s+", paragraph[1]):
        if "study-inline-math" not in sentence and "math>" not in sentence and len(stripped(sentence)) <= 260:
            return stripped(sentence)
    return ""


OLD_SIMULATION = re.compile(
    r'(<figure class="study-simulation"[^>]*>)(<figcaption>.*?</figcaption>)(.*?)(<div class="sim-sliders">.*?</div>)'
    r'<div class="sim-axis-labels">(.*?)</div>(<svg class="sim-chart".*?</svg>)(<ul class="sim-results".*?</ul>)'
    r'<button[^>]*sim-reset[^>]*>.*?</button>(.*?)</figure>', re.S)


def modern_simulation(match):
    head, title, task, sliders, labels, chart, results, explanation = match.groups()
    y_label, _, x_label = labels.rpartition(" · ")
    return (f'{head}{title}<div class="sim-task">{task}</div><div class="sim-presets">'
            '<button type="button" class="btn sim-reset">بازنشانی</button></div>'
            f'<div class="sim-bench"><div class="sim-stage"><div class="sim-y-label">{y_label or x_label}</div>{chart}'
            f'<div class="sim-x-label">{x_label if y_label else ""}</div></div>{sliders}</div>{results}'
            '<details class="sim-explain"><summary>پس از پیش‌بینی، توضیح نتیجه را ببینید</summary>'
            f'{explanation}</details></figure>')


def modern_exercises(markup, hints, notes):
    """Move a solution out of its single fold, so that the reader can open it step by step."""
    articles = re.split(r'(?=<article class="study-exercise">)', markup)
    done, index = [], 0
    for article in articles:
        if not article.startswith("<article"):
            done.append(article)
            continue
        extra = "".join(f"<li>{notes.paragraphs(hint)}</li>" for hint in hints.get(str(index), []))
        block = f'<ol class="study-hints">{extra}</ol>' if extra else ""
        article = re.sub(r'<details><summary>[^<]*</summary>(<ol class="study-steps">.*?</ol>)</details>(?=</article>)',
                         lambda m: f'<div class="study-staged">{block}<div class="study-solution">{m[1]}</div></div>', article, flags=re.S)
        if 'class="study-staged"' not in article:
            raise ValueError("An exercise solution could not be converted to steps.")
        done.append(article)
        index += 1
    return "".join(done)


def page_map(course, page_count, reasons):
    """Rebuild the coverage view from the page links under each passage."""
    seen = {page: set() for page in range(1, page_count + 1)}
    for unit in course["units"]:
        # A citation is a pointer, not teaching, so the literature table does not count.
        taught = dict(unit, sections=[x for x in unit["sections"] if "study-literature" not in x["b"]])
        for page in re.findall(r"source\.pdf#page=(\d+)", json.dumps(taught, ensure_ascii=False)):
            if int(page) in seen:
                seen[int(page)].add(unit["n"])
    return [{"p": page, "label": str(page), "lessons": sorted(lessons),
             "excluded": [reasons[str(page)]] if str(page) in reasons else []} for page, lessons in seen.items()]
