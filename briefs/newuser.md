# Brief: test the app as a brand-new user who knows NOTHING about it

Read AGENT_BRIEF.md first: its tools, safety rules, screenshot rules and final
report files all apply. There is no prepared goal for this app: you are meeting
it for the first time, just like a real new user. Discover it only by looking
at the screens.

You are given only `APP_ID` and `APP_NAME`. Do not look for test cases, docs
or source code; there are none for you to follow. Find problems anywhere in
the app, not only on a happy path.

## Mission: staged exploration with a coverage checklist

The app was installed fresh and its data was cleared before you started.
Work in these stages, in this order, and keep a list of what you visited.

1. **First launch** (`first_launch`): splash, permission dialogs (try DENY
   once on a non-critical permission, then allow if the app needs it to go on;
   a dead end after deny is a finding), onboarding/tutorial, login/sign-up
   wall (do not create a real account; if the app cannot be used without one,
   record it as BLOCKED for those areas and explain what you could still test).
2. **Map the entry points** (`navigation`): try the bottom tabs, top tabs,
   side drawer, overflow menu, settings/gear, profile, search, and every
   visible entry on the main screen. Enter each one, look, and go back. List
   every screen/area you saw in `coverage.areas`.
3. **Core actions** (`core_actions`): for each main feature you can reach,
   try the normal path, then: empty input, wrong/very long input, cancel,
   Back, submit twice quickly, leave and come back (does the app keep state?).
4. **Error and empty states** (`error_states`): empty lists, no results, no
   network answer (turn on airplane mode if available), invalid input; look
   for missing feedback, endless spinners, raw errors.
5. **Background / relaunch** (`background_relaunch`): while in the middle of
   a flow press Home, reopen the app; force-stop and relaunch; check whether
   saved state and login survive.
6. **Accessibility & layout** (`accessibility`): use the `accessibility check`
   lines printed by screen.py, and report cut text, off-screen buttons,
   controls covered by the keyboard, dark-mode contrast, large-font clipping.

Budget: about 40 actions; stop earlier only if the app crashes twice or after
4 different attempts on the same blocked step. Prefer covering more areas
over polishing one area. Every FAIL/BLOCKED area still counts as visited.

## Coverage record (required, checked by script after the run)

In `findings.json` add a top-level `coverage` object. Every category below
must be present; write `"done"` when you attempted it, or
`"skipped: <reason>"` (a real reason, e.g. "skipped: requires account login
that cannot be created with test data"). Never leave it empty.

```json
"coverage": {
  "areas": [
    {"name": "Home / Discover", "visited": true, "note": "list + search"},
    {"name": "Settings", "visited": true, "note": "opened, toggled one switch"},
    {"name": "Login", "visited": false, "note": "skipped: needs phone verification"}
  ],
  "categories": {
    "first_launch": "done or skipped: reason",
    "navigation": "done or skipped: reason",
    "core_actions": "done or skipped: reason",
    "error_states": "done or skipped: reason",
    "background_relaunch": "done or skipped: reason",
    "accessibility": "done or skipped: reason"
  }
}
```

## Final report

Write both files under `results/<persona>/` with the Write tool:

1. `report.md`
   - 5-line summary with the device and app name/version.
   - Issues, most severe first. For each: screenshot number(s), steps to
     reproduce, actual result, expected result, severity
     (blocker / major / minor / cosmetic).
   - Device-specific layout problems (same format, shorter).
   - What you could not test and why (matches `coverage.categories`).
   - A new user's opinion in their own words: would they keep the app? score /10.
2. `findings.json`
   `{"score": 7, "issues": [{"title": "...", "severity": "major", "screen": "Sign-up", "screens": ["05", "06"]}], "coverage": {...}}`
   Every issue must cite at least one real screenshot number taken during
   this run.
