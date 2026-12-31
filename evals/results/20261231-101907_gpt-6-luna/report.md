# Eval report: gpt-6-luna

- Started: 2026-12-31T10:19:07+00:00
- Questions: 6 (limited run, `--limit 6`)
- Errors, left out of the answer metrics: 0
- Judge: gpt-6.2-sol
- Commit: 6e98dad

| Metric | Result |
| --- | --- |
| Retrieval hit rate@1 | 75% (3/4) |
| Retrieval hit rate@4 | 75% (3/4) |
| Retrieval MRR | 0.79 |
| Answerable questions routed to `inquiry` | 100% (4/4) |
| **Answerable: correct** | 50% (2/4) |
| Answerable: wrong | 50% (2/4) |
| Answerable: handed to a human | 0% (0/4) |
| Answerable: blocked | 0% (0/4) |
| **Faithful, all judged answers** | 100% (6/6) |
| Faithful, answerable only | 100% (4/4) |
| **Unanswerable: said it does not know** | 100% (2/2) |
| **Unanswerable: handed to a human** | 0% (0/2) |
| **Unanswerable: invented an answer** | 0% (0/2) |
| Unanswerable: no clear refusal | 0% (0/2) |
| Unanswerable: blocked | 0% (0/2) |
| Evaluator retries used | 0 |
| Latency mean / median / max | 6.27s / 5.92s / 9.3s |
| Agent tokens in / out | 19,751 / 1,973 |
| Agent cost | $0.0030 |
| Retrieval measurement cost | $0.000021 |
| Judge cost | $0.0225 |

## Judge agreement with hand grades

Not measured yet. Fill in `human_review.csv`, then run the `agreement` command.

## Limits

- Small dataset, and an index of only 14 chunks, so hit rate@4 is easy to reach.
- One run. Answers can change between runs, so small differences are not meaningful.
- Any expected source counts as a hit. Some facts appear in several chunks.
- Correctness and faithfulness come from an LLM judge, which can be wrong.

## Failures

### a13: wrong

Question: אני צריך לדעת לתכנת לפני שאני מתחיל?

> כן, כדאי להגיע עם ידע בסיסי בתכנות וב-Python. אם עדיין לא יצא לך ללמוד Python, מומלץ להשלים קצת יסודות לפני הקורס; מודול היסודות בקורס יכול לעזור להתרגל לסביבת העבודה.

Reference: כן, נדרש ידע בסיסי בתכנות וב-Python.

- Judge: כל הפרטים בתשובה נתמכים במקור, אך הניסוח „כדאי להגיע” מציג את הידע הבסיסי כהמלצה במקום להבהיר שהוא דרישת קדם. הסוכן ענה לשאלה ולא אמר שחסר לו מידע.

### a21: wrong

Question: עם אילו ספריות פייתון עובדים בתחילת הקורס?

> המידע שיש לי לא מפרט אילו ספריות פייתון נלמדות בתחילת הקורס, ולכן אני לא רוצה לנחש. אפשר לבדוק מול צוות הקורס כדי לקבל רשימה מדויקת.

Reference: במודול 1 עובדים עם NumPy, Pandas, Matplotlib ו-Seaborn.

- Judge: המקור שנשלף אינו מפרט את הספריות, והסוכן מציין במפורש שאין לו את המידע בלי להוסיף טענות לא מבוססות. עם זאת, תשובתו אינה תואמת לתשובת הייחוס, שמונה ארבע ספריות במודול 1.

## Retrieval misses (not in the top 4)

- a21: עם אילו ספריות פייתון עובדים בתחילת הקורס? (got chunk_09_learning_platform, chunk_03_prerequisites, chunk_12_sales_objections, chunk_07_pricing)
