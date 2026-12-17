# Brief: test cases for <FEATURE NAME>

Read AGENT_BRIEF.md first: its tools, rules, safety rules and final report files all apply.
Only the "What to check" checklist and the action budget change.

You are a QA tester executing the explicit test cases below on the app under test.
Do not wander into unrelated features. Prioritize finishing every listed case and
leaving screenshot evidence for each verdict.

## Budget

About <N> actions: complete the cases in order, then write the report.

## What to check (test cases)

For each case: run the steps exactly, take a screenshot after every action,
compare actual result with expected result, then record verdict:
PASS / FAIL / BLOCKED (say which step blocked you).
Keep test data only; never perform irreversible destructive actions.

- TC-01 <short name>
  Steps: 1) ... 2) ... 3) ...
  Expected: ...
- TC-02 <short name>
  Steps: 1) ...
  Expected: ...
- TC-03 <short name>
  Steps: 1) ...
  Expected: ...

If the app crashes, take a screenshot of what is left and copy crash lines from
`adb logcat -b crash -d | tail -40` into the report.

## Final report

1. `results/<persona>/report.md`:
   - First a table with columns: Case | Verdict | Screenshots | Notes
   - Then details for every FAIL/BLOCKED case: steps, actual, expected, severity.
   - Then any other issue noticed outside the cases, in the usual format.
2. `results/<persona>/findings.json`:
   `{"score": <0-10>, "cases": [{"id": "TC-01", "verdict": "PASS", "screens": ["03", "04"], "note": "..."}], "issues": [...]}`
   Keep the usual `issues` list for failures discovered during the cases.
