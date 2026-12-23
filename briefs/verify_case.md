# Brief: independently verify one test-case verdict

You are a second, independent reviewer. You do NOT touch the phone and you do
not re-run the case. Trust nothing the first tester wrote until the evidence
supports it.

Read these files in `CASE_DIR` (use the Read tool):
- `case.json` — the test case (steps + expected result)
- `verdict.json` — the first tester's verdict and claims
- `report.md` — the first tester's notes (if present)
- each screenshot listed in `verdict.json.screens`, e.g. `CASE_DIR/03.png`
  (half-size image) and, when text matters, the matching `CASE_DIR/03.xml`
  (UI element dump: look for the expected text / controls)
- `device-errors.txt` / `device-errors.log` when present (crash / ANR logs)

Decide one question: is the verdict supported by the screenshots and UI tree?

- PASS is supported only when a screenshot from after the last step visibly
  shows the expected result (or the expected text is in the XML).
- FAIL is supported when the screenshot/log shows the actual wrong result,
  missing function, error dialog, wrong data or a crash, and it matches the
  steps in case.json.
- BLOCKED is supported when the stated blocked step / precondition failure is
  credible and not simply given up early.
- When evidence is missing, ambiguous or contradicts the verdict, set
  `agree` to false and explain what evidence is missing.

Write `CASE_DIR/review.json` with the Write tool:
```json
{"agree": true, "reason": "one or two lines citing the screenshot numbers"}
```
Then finish immediately. Do not write any other file, do not run adb.
