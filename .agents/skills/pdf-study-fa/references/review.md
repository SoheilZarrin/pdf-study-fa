# Independent scientific review

The author of a lesson tends to read what was meant. This review is therefore done by a reviewer who has not seen the author's notes, plan or reasoning.

## Who reviews

Start a fresh agent with no conversation history. Give it only the paths of the source PDF, the page images or text in `pages/`, and `english/lessons/`. Do not summarize the lessons for it, and do not tell it what you expect it to find. If the host cannot start another agent, write `"reviewer": "separate pass by the author"` in the report, read the PDF page before the lesson each time, and tell the user that the review was not independent.

## What the reviewer checks

1. For each lesson, read the cited PDF pages first, using page images where formulas matter. Then read the lesson.
2. Compare every equation, sign, subscript, assumption, timing statement and numerical claim with the source.
3. Derive each step again. Do not accept a step because the next one follows from it.
4. Solve every exercise independently before reading its solution, then compare.
5. For each simulation, check that the formula represents the stated model, that the axis and control labels are right, and that the interpretation agrees with the numbers.
6. Check that a claim marked `source` is really in the source. An added derivation or example must be marked `explanation` or `example`.
7. Look for overstatement: a hedge that was dropped, a finding reported as proof, a result stated without its condition.
8. Look for source content that a cited passage contains and the lesson leaves out.
9. Confirm claims about errors in the source.

Report only problems that can be shown with a page, a derivation or a number. Style preferences do not belong in the report.

## Report

Write `english/independent-review.json`:

```json
{
  "reviewer": "fresh agent without the author's notes",
  "lessons_read": [1, 2, 3],
  "findings": [
    {
      "lesson": 2,
      "claim": "quoted sentence or formula",
      "problem": "what is wrong",
      "evidence": "PDF page 7, or the derivation that shows it",
      "status": "open",
      "resolution": ""
    }
  ]
}
```

The author then checks each finding against the source. Set `status` to `fixed` and say what changed, or to `rejected` and give the evidence. `seal-english` refuses to run while a finding is open or a lesson has not been read. After a substantial correction, run `audit` and `check-math` again.
