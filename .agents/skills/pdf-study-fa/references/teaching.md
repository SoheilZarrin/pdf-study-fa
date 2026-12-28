# Teaching standard

The guide replaces a lecturer. After a lesson the student can rebuild the argument, say which assumption each step uses, and tell when the result fails. Length follows the difficulty of the argument.

## Plan

- Map every definition, assumption, proposition, derivation, identification step, result, example, footnote with content, figure and limitation of the source.
- Order topics by what a student needs first, even if the source introduces it later. One lesson covers one cluster of ideas.
- Write outcomes that can be observed: "separate the rank condition from exogeneity and show what fails when each is violated".
- Fix notation and terminology for the whole guide before writing. Keep one list and use it in every lesson.

## Teach

Begin each lesson with a question or a concrete case. Introduce variables, units and assumptions before the first formula. After each important step, say what it means and what it is needed for.

| Profile | The technical part teaches |
|---|---|
| `theory` | the environment, domains and definitions, the exact result with its assumptions and direction of implication, a limiting case, and the derivation step by step. Say which assumption or lemma each step uses. If part of a proof is outside the source, mark the gap. |
| `empirical` | question, population, data and design, estimand, identifying assumptions, link to the estimator, effect size with units, uncertainty, robustness, the main threat and a rival interpretation |
| `methods` | problem, notation and inputs, objective, derivation or algorithm, interpretation, numerical requirements, one reproducible example and one failure |

- Show intermediate algebra and why each transformation is allowed.
- Separate necessary conditions, sufficient conditions and design assumptions.
- Test a limitation with a counterexample or one changed assumption.
- Mark what comes from the source, what is your explanation and what is a made-up example. If the source has an error, show the derivation that reveals it, state the corrected form and keep the source's version visible.
- Works that the source only points to go in `literature`, with what the source says about them. Do not add claims about their content from memory.

## Figures and simulations

Before discussing a figure, name its axes and units. Then explain one visible feature with a number, a comparison or a named line. Never add data or precision that the figure does not have.

A useful simulation answers a question that the text raises. It starts from the source's calibration or a stated example, offers scenarios that contrast two mechanisms, and shows computed values the student can compare with the derivation. The activity asks for a prediction, then one change with the rest held fixed. Verify the base case and a boundary case against an independent calculation. Drop a slider that changes nothing informative.

## Exercises

Give the full statement, source number and every subpart. Hints lead: the first says where to look, the next names the method or relation, the last gives the key step. A solution step carries one idea and its reason, because the reader opens steps one at a time. End with an interpretation of the result, not only a formula.

## Persian

Translate from meaning. Then put the English aside and read as a student. If a sentence is clear only to someone who can guess the English, rewrite it.

| Literal | Lesson prose |
|---|---|
| ثابت نگه‌داشتن سایر چیزها، ضریب مشتق‌شده منفی است. | اگر سایر عوامل را ثابت بگیریم، مشتق نسبت به نرخ منفی است. |
| این برآوردگر در حضور ابزارهای ضعیف بد رفتار می‌کند. | وقتی ابزارها ضعیف‌اند، این برآوردگر می‌تواند بی‌ثبات باشد. |
| پرداخت آینده توسط عامل انباشت تقسیم می‌شود. | برای محاسبهٔ ارزش فعلی، مبلغ آینده را بر عامل انباشت تقسیم می‌کنیم. |

- Address the reader with the polite plural: «ببینید»، «حساب کنید». Use it in lessons, hints, simulations and labels.
- Name the agent and the action. Replace an unclear pronoun with the variable, estimator or result. Split a dense comparison into paragraphs.
- Explain shorthand where it appears. Instead of «مدل واقعیت را نمی‌گیرد», say which observed pattern the model cannot reproduce.
- Keep every condition, hedge, number, unit and direction of effect. «ممکن است» and «تحت این فرض» are part of the result.
- No dashes between clauses, no «نه تنها … بلکه», no stock triads. Use Persian digits and punctuation in prose.
- Start each line, heading, label and table cell with a Persian word where you can. Otherwise the direction of the line may flip.
- Use one Persian term for each concept, and give its English in a footnote at first use.

### Names and years

- Give each person's name in Persian script with the verified English in a footnote: `کالوو[[Calvo]]`. A repeated name keeps its number within a lesson.
- When you report a finding, put the year after the authors: `گالی[[Galí]] و گرتلر[[Gertler]] (۱۹۹۹)`. Keep suffixes such as 2002a. A model's common name needs no year each time.
- Check spelling and year against the PDF and its references. Do not guess. Two people with the same surname get different footnotes.
- Names in the `cite` field of `literature` stay in English.

## Before sealing

For each central result ask: which assumption does it need, where does it hold, which page supports it, and what happens if the assumption changes? Record doubtful answers in `english/review.md` and settle them.
