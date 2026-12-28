"""Check the publishing path, the review gates and later corrections in a temporary workspace."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
from study_audit import citations, cited_in, damaged_formula, equation_labels  # noqa: E402
from study_checks import run_check  # noqa: E402
from study_localize import number_differences, pair, read_slots, write_slots  # noqa: E402
from study_refresh import read_guide  # noqa: E402

PDF = HERE / "present-value.pdf"


def run(workspace, script, *args, ok=True):
    result = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, encoding="utf-8",
                            env={**os.environ, "PDF_STUDY_WORKSPACE": str(workspace), "PYTHONIOENCODING": "utf-8"})
    if ok and result.returncode:
        raise AssertionError(result.stderr or result.stdout)
    return result.stdout + result.stderr if not ok else result.stdout


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory(ignore_cleanup_errors=True)
        cls.root = Path(cls.temp.name)
        (cls.root / "input").mkdir()
        cls.study = SCRIPTS / "study.py"
        run(cls.root, HERE / "smoke.py")
        cls.html = next((cls.root / "output").glob("*/*.html"))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def start(self, *args):
        return json.loads(run(self.root, self.study, "start", PDF, *args).splitlines()[-1])

    def test_1_finished_guide_is_found_under_any_name(self):
        renamed = self.html.with_name("my notes.html")
        self.html.rename(renamed)
        try:
            state = self.start()
            self.assertTrue(state["complete"])
            self.assertEqual(Path(state["output"]).name, renamed.name)
        finally:
            renamed.rename(self.html)

    def test_2_guide_has_the_expected_parts(self):
        course, pdf = read_guide(self.html)
        body = json.dumps(course, ensure_ascii=False)
        self.assertEqual(pdf, PDF.read_bytes())
        self.assertTrue(course["audited"])
        self.assertEqual((course["intro"]["lessons"], course["intro"]["exercises"], course["intro"]["simulations"]), (1, 1, 1))
        for part in ("study-hints", "study-solution", "sim-preset", "sim-readouts"):
            self.assertIn(part, body)
        self.assertEqual([page["p"] for page in course["coverage"]], [1, 2, 3, 4])

    def test_3_one_correction_from_the_archive(self):
        state = self.start("--rebuild")
        self.assertTrue(state["restored_from_archive"])
        job = Path(state["job"])
        path = job / "english" / "lessons" / "0001.json"
        lesson = read(path)
        lesson["traps"].append("Do not use 2 rates for one period.")
        write(path, lesson)
        self.assertIn("Error", run(self.root, self.study, "finish", job, ok=False))

        review_path = job / "english" / "independent-review.json"
        review = read(review_path)
        finding = {"lesson": 1, "claim": "c", "problem": "p", "evidence": "PDF page 2", "status": "open", "resolution": ""}
        write(review_path, {**review, "findings": [finding]})
        self.assertIn("still open", run(self.root, self.study, "seal-english", job, ok=False))
        write(review_path, {**review, "findings": [{**finding, "status": "fixed", "resolution": "Corrected."}]})
        run(self.root, self.study, "seal-english", job)

        run(self.root, self.study, "extract-text", job)
        for name, source in (("course", job / "course.json"), ("0001", job / "lessons" / "0001.json")):
            persian = read(source)
            if name == "0001":
                persian["traps"].append("برای یک دوره ۳ نرخ به کار نبرید.")
            import study
            texts = [text for _, text in study.prose_slots(persian, study.PROSE_FIELDS)]
            draft = job / "translation" / "draft" / f"{name}.txt"
            draft.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text("\n@@\n".join(texts), encoding="utf-8")
        run(self.root, self.study, "pair-text", job)
        self.assertIn("CHECK NUMBERS 0001 traps[1]", run(self.root, self.study, "localize", job))
        run(self.root, self.study, "finish", job)
        self.assertIn("برای یک دوره", read_guide(self.html)[0]["units"][0]["traps_html"][1])
        self.assertFalse(job.exists())

    def test_4_refresh_edits_and_extends_a_published_guide(self):
        folder = self.root / "edits"
        run(self.root, self.study, "refresh", self.html, "--export", folder)
        slots = read_slots(folder / "text.txt")
        key = next(k for k, text in slots.items() if text.startswith("فرض کنید دو پیشنهاد دارید"))
        write_slots(folder / "text.txt", [(key, slots[key].replace("دو پیشنهاد دارید", "دو پیشنهاد گرفته‌اید"))])
        write(folder / "additions.json", {"literature": {"1": [{"cite": "Romer (2012)", "note": "مرجع نمونه.", "page": 3}]}})
        target = self.root / "refreshed.html"
        run(self.root, self.study, "refresh", self.html, "--edits", folder, "--output", target)
        course = read_guide(target)[0]
        body = json.dumps(course["units"], ensure_ascii=False)
        self.assertIn("دو پیشنهاد گرفته‌اید", body)
        self.assertIn("Romer (2012)", body)
        self.assertEqual(len(slots), len(set(slots)))


class Checks(unittest.TestCase):
    def test_false_claims_fail(self):
        self.assertTrue(run_check({"kind": "identity", "left": "(a+b)**2", "right": "a**2+2*a*b+b**2"}))
        self.assertFalse(run_check({"kind": "identity", "left": "(a+b)**2", "right": "a**2+b**2"}))
        peak = {"kind": "maximum", "objective": "a*p-p**2/2", "variable": "p", "solution": "a", "ranges": {"a": [1, 2]}}
        self.assertTrue(run_check(peak))
        self.assertFalse(run_check({**peak, "kind": "minimum"}))
        self.assertFalse(run_check({**peak, "solution": "2*a"}))
        simulation = {"axis": {"name": "x", "min": 0, "max": 2, "default": 1}, "controls": [], "series": [{"formula": "x**2"}]}
        self.assertTrue(run_check({"kind": "simulation", "index": 0, "equals": "x*x"}, simulation))
        self.assertFalse(run_check({"kind": "simulation", "index": 0, "equals": "2*x"}, simulation))

    def test_code_is_not_evaluated(self):
        with self.assertRaises(ValueError):
            run_check({"kind": "numeric", "expression": "__import__('os').getcwd()", "expected": 0})

    def test_audit_reads_equations_and_citations(self):
        self.assertEqual(equation_labels("y = x\n(6.12)\ntext"), ["6.12"])
        found = citations("as Barro and Gordon (1983a) showed")
        self.assertTrue(any(year.startswith("1983") for _, year in found))
        self.assertTrue(cited_in("Gordon", "1983", "Barro and Gordon (1983a) argue"))
        self.assertFalse(cited_in("Rogoff", "1985", "Barro and Gordon (1983a) argue"))
        self.assertFalse(damaged_formula("An ordinary sentence about monetary policy and expectations."))

    def test_translation_helpers(self):
        english = {"a": r"Rate \(r=2\) is 5.", "b": "Two rates."}
        self.assertEqual(pair(english, "نرخ \\(r=2\\) برابر ۵ است.\n@@\nدو نرخ.")[1], ("b", "دو نرخ."))
        for draft in ("فقط یکی", "نرخ \\(r=3\\).\n@@\nدو نرخ."):
            with self.assertRaises(ValueError):
                pair(english, draft)
        self.assertEqual(number_differences(english, {"a": "نرخ ۵ است.", "b": "دو نرخ."}), [])
        self.assertEqual(len(number_differences(english, {"a": "نرخ ۶ است.", "b": "دو نرخ."})), 1)


if __name__ == "__main__":
    unittest.main()
