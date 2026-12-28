# Data format of a run

Page numbers are physical PDF pages counted from 1. All files are UTF-8 JSON unless noted. Working examples are in `examples/`.

## Files

| Path in the job folder | Written by | Holds |
|---|---|---|
| `manifest.json`, `source.pdf` | `start` | extraction data with a stable ID for each text block, figure, visual and region |
| `pages/*.md`, `packets/*.md`, `source-index.md` | `start` | readable source text with element IDs |
| `english/course.json` | author | title, `"depth": "doctoral"`, `intro` |
| `english/teaching-plan.json` | author | topics, each with lesson, outcome and evidence |
| `english/lessons/NNNN.json` | author | lessons, numbered from 1 without gaps |
| `english/exercises.json` | author | inventory of source exercises, `{}` if there are none |
| `english/coverage-notes.json` | author | decisions about elements that are not taught |
| `english/audit-notes.json` | author | explanations for audit findings |
| `english/math-checks.json` | author | claims verified with SymPy |
| `english/review.md` | author | scientific review |
| `english/independent-review.json` | reviewer | see `review.md` in this folder |
| `english/approved.json` | `seal-english` | approved revision |
| `translation/en`, `translation/fa` | `extract-text`, author | prose passages as plain text |
| `course.json`, `lessons/` | `localize` | Persian version with the same structure |
| `persian-review.md` | author | Persian edit and meaning check |

## Course and introduction

```json
{"title": "Discounting", "depth": "doctoral",
 "intro": {
   "about": "What the source covers and what question it answers.",
   "use": "How to read the lessons, simulations and exercises.",
   "path": [{"title": "Foundations", "text": "What this part teaches.", "lessons": [1, 2]}]}}
```

`path` lists every lesson once in reading order. Counts of pages, lessons, exercises, simulations and figures are added by the builder. Keep `about` and `use` to one short paragraph each.

## Teaching plan

```json
{"constant-rate": {"lesson": 1, "title": "Constant-rate discounting",
  "outcome": "Derive the discounting equation from the growth equation.", "evidence": ["p0002-b001"]}}
```

Every topic ID appears in the `topics` of a block in its lesson, and those blocks cite all of its evidence. A `quick` or `example` block does not count as teaching a topic.

## Lesson

| Field | Content |
|---|---|
| `number`, `title`, `summary` | the summary is the main result in one or two sentences and appears on the review sheet |
| `profile` | `theory`, `empirical` or `methods` |
| `objectives` | observable outcomes |
| `blocks` | teaching blocks in reading order |
| `glossary` | `{"fa": "...", "en": "English term", "definition": "..."}`. In the English draft `fa` holds the English display name |
| `literature` | `{"cite": "Yun (1996)", "note": "role of the work here", "page": 1}`, `page` optional. Use it for works the source only points to |
| `traps` | common mistakes and why they are wrong |
| `exercises` | solved source exercises |
| `simulation_note` | required when no block has a simulation. Internal, it is not shown |

### Block

| Field | Content |
|---|---|
| `heading`, `text` | `\n\n` starts a paragraph |
| `layer` | `quick`, `intuition` or `technical`. It names the kind of block and does not reorder it |
| `origin` | `source`, `explanation` or `example` (fabricated numbers) |
| `evidence` | IDs of the source elements it teaches |
| `topics` | IDs from the teaching plan |
| `equations` | source equation numbers taught here as text, for example `["6.12"]` |
| `technical_role` | in `technical` blocks: `foundations`, `reasoning` or `limits`. Each lesson needs all three |
| `steps` | `{"text": "...", "latex": "optional"}`. A `reasoning` block needs at least two |
| `latex` | one display equation |
| `tables` | `{"caption", "headers", "rows"}` with one text cell per column |
| `figures`, `simulation`, `key_terms`, `code`, `code_reference` | optional |

### Exercise

Inventory entry, in source order:

```json
{"ex-7-2": {"label": "7.2", "chapter": 3, "evidence": ["p0048-b002"]}}
```

`chapter` is the lesson number. The lesson's exercise has the same `id` and `evidence`, plus:

- `prompt`: the full statement. Subparts go in `parts` as step objects. `tables`, `figures` and `equations` work as in a block.
- `hints`: one to three texts that go from orientation to the key step. None gives the final answer.
- `solution`: step objects. The reader reveals one at a time, so each step says what it does and why.

## Text conventions

- Write formulas in prose as `\( ... \)` and long ones in `latex`. In JSON, double each backslash. Plain-text passage files use single backslashes. Raw `w_t^c` is an unfinished formula.
- `Persian term[[English Term]]` shows a footnote number in the text and the English at the end of the lesson. The marker content stays the same in both languages. In headings, use a marker or ordinary parentheses.
- Formulas, IDs, evidence, numeric models, coordinates and the `cite` field are identical in both languages. The builder compares them.

## Figures

```json
"figures": [
  {"figure_id": "p0004-f01", "caption": "..."},
  {"figure_id": "p0011-f02", "caption": "...", "crop": {"page": 11, "bbox": [64, 170, 535, 402]}},
  {"caption": "...", "plot": {"x": [0, 2], "y": [0, 4], "lines": [[[0, 0], [2, 4]]],
    "x_label": "Period", "y_label": "Value", "series_labels": ["Model"]}}
]
```

A `figure_id` must also be in the block's evidence, and a crop must lie on a cited page. `bbox` is left, top, right, bottom in PDF points from the top left of the displayed page. Preview with `figures <job> --pages 4,11`, or with `--pages 11 --box 64 170 535 402`. Citing a figure is not the same as showing it.

## Simulation

| Field | Content |
|---|---|
| `title`, `activity`, `interpretation` | the activity asks for a prediction and a concrete change. The interpretation stays closed until the student opens it |
| `axis`, `axis_label`, `value_label` | horizontal variable `{"name","min","max","step","default"}` and labels with units |
| `controls` | 1 to 6 variables of the same shape plus `label` |
| `series` | 1 to 4 curves `{"label","formula"}` |
| `readouts` | up to 6 computed values `{"label","formula"}` |
| `markers` | up to 3 vertical lines `{"label","formula"}` that do not depend on the axis variable |
| `presets` | up to 5 scenarios `{"label","values": {"r": 0.05}}` on reachable slider positions |
| `y_range` | optional fixed `[low, high]`, useful when a changing scale would hide the effect |
| `discrete` | `true` for periods, up to 121 points |

Formulas use declared names, numbers, `+ - * / **`, parentheses, `abs`, `sqrt`, `log`, `exp`, `min(a,b)`, `max(a,b)` and `step(x)`, which is 1 for x ≥ 0 and 0 otherwise. Defaults and limits must fall on slider steps.

## Math checks

```json
{"checks": [
  {"lesson": 1, "claim": "best response", "kind": "maximum", "objective": "a*p-p**2/2",
   "variable": "p", "solution": "a", "ranges": {"a": [0.2, 2]}},
  {"lesson": 1, "block": 4, "claim": "plotted curve", "kind": "simulation",
   "group": "series", "index": 0, "equals": "100/(1+r)**n"}],
 "skipped": {"2": "Lesson 2 compares institutions and has no algebra."}}
```

| `kind` | Fields |
|---|---|
| `identity` | `left`, `right`, optional `positive` list of names |
| `minimum`, `maximum` | `objective`, `variable`, `solution`, `ranges` |
| `numeric` | `expression`, `values`, `expected`, `tolerance` |
| `inequality` | `left` < `right` over `ranges` |
| `simulation` | `block` (counted from 0), `group` (`series`, `readouts` or `markers`), `index`, `equals` |

Every simulation block and every lesson needs a check, or a reason under `skipped` for a lesson. Derive the expression in `equals` from the model again. Copying the formula from the simulation proves nothing.

## Coverage decisions

```json
{"p0001-b001": {"status": "front_matter", "why": "Running header."}}
```

`status` is `duplicate`, `front_matter`, `out_of_scope`, `decorative`, `false_detection` or `needs_review`. The last one blocks publication. An ID ending in `-gNN` marks ink on the page that extraction missed: look at the page and teach it or explain it.

`audit-notes.json` maps the key shown in brackets by `audit` to an explanation: `{"Bemanke 1998": "Scanning error for Bernanke et al. (1998)."}`.

## Additions to a published guide

`refresh` reads `additions.json` from the edits folder. Every key is optional. Lesson numbers are text keys.

```json
{"intro": {"about": "...", "use": "...", "path": []},
 "simulations": [{"lesson": 2, "section": 4, "replace": false, "spec": {}}],
 "hints": {"3": {"0": ["first hint", "second hint"]}},
 "literature": {"3": [{"cite": "Romer (2012)", "note": "...", "page": 9}]},
 "excluded_pages": {"42": "References"}}
```

`section` counts the sections of the lesson from 0. Inside `hints`, the inner key is the position of the exercise in its lesson, from 0. These texts are final Persian and cannot add footnotes. The coverage view of a refreshed older guide states only that pages are linked to lessons, because no content audit was run.

## Optional extractors

Native text extraction with PyMuPDF is the default. Pages with little text use local Tesseract when it is installed (`--ocr-language eng+deu`, or `none`). For complex columns, formulas or scans, install [Marker](https://github.com/datalab-to/marker) in a separate `.marker` environment and compare a few pages with the original first:

```
py -3.12 -m venv .marker
.marker/Scripts/python -m pip install marker-pdf==2.2.0
python scripts/study.py start input/lecture.pdf --marker-pages "0,5-10"
```

Marker counts pages from 0. Pages it does not return keep their native text. Check its code and model licences before public or commercial use.
