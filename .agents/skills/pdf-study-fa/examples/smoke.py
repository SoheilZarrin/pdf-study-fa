"""Exercise the reviewed-English to Persian HTML publishing path."""
import json
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
script = here.parent / "scripts" / "study.py"


def run(*args):
    result = subprocess.run([sys.executable, str(script), *map(str, args)],
                            check=True, capture_output=True, encoding="utf-8")
    print(result.stdout, end="")
    return result.stdout


def place(data, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.read_bytes() != data:
        sys.exit(f"Demo file differs from template: {destination}")
    destination.write_bytes(data)


def write_json(obj, path):
    place((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), path)


state = json.loads(run("start", here / "present-value.pdf").splitlines()[-1])
if state["complete"]:
    print(f"RESULT: {state['output']}")
    sys.exit(0)
job = Path(state["job"])
english = Path(state["english_workspace"])
(english / "course.json").unlink()
place((here / "course-en.json").read_bytes(), english / "course.json")
place((here / "math-checks.json").read_bytes(), english / "math-checks.json")
# A fixture for the demo. A real run needs a reviewer who has not seen the author's notes.
write_json({"reviewer": "fixture for the bundled example", "lessons_read": [1], "findings": []},
           english / "independent-review.json")
place((here / "lesson-en.json").read_bytes(), english / "lessons" / "0001.json")
place(b"Reviewed page references and compounding assumptions. Verified the derivation and both exercise calculations.\n",
      english / "review.md")
write_json({"ex-1": {"label": "1", "chapter": 1, "evidence": ["p0003-b002"]}},
           english / "exercises.json")
write_json({
    "equivalence": {"lesson": 1, "title": "A common valuation date",
                    "outcome": "Explain how payments at different dates become comparable.",
                    "evidence": ["p0001-b001"]},
    "discounting": {"lesson": 1, "title": "The constant-rate discounting equation",
                    "outcome": "Derive present value and identify the domain of the accumulation factor.",
                    "evidence": ["p0002-b001"]},
    "sensitivity": {"lesson": 1, "title": "How rate and horizon affect value",
                    "outcome": "Explain the curves and compare the rates at a chosen horizon.",
                    "evidence": ["p0004-b002", "p0004-b014", "p0004-f01"]},
}, english / "teaching-plan.json")
write_json({"p0003-b001": {"status": "front_matter", "why": "Heading for the source exercise set."},
            "p0004-b001": {"status": "duplicate", "why": "Heading labels the sensitivity analysis."}},
           english / "coverage-notes.json")
run("seal-english", job)
revision = json.loads((english / "approved.json").read_text(encoding="utf-8"))
localized = json.loads((here / "course.json").read_text(encoding="utf-8"))
write_json({**localized, **revision}, job / "course.json")
place((here / "lesson.json").read_bytes(), job / "lessons" / "0001.json")
place(b"Read the Persian prose independently and checked the science, conditions, and exercise against the approved English text.\n",
      job / "persian-review.md")
run("finish", job)
