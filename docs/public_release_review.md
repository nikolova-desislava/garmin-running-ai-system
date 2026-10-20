# Public-release review — 2026-10-14

This is a non-destructive working-tree/path-history inspection, not a comprehensive
secret scanner or an authorization to publish. No personal file was removed, no
history was rewritten, and no tag or remote release was created.

## Findings requiring an owner decision

Five tracked files contain personal-context material and need review before a public
release:

- `knowledge/current_week/weekly_inputs.md`
- `knowledge/personal_profile/constraints.md`
- `knowledge/personal_profile/exercise_preferences.yaml`
- `knowledge/personal_profile/goals.md`
- `knowledge/personal_profile/preferences.md`

Two notebooks retain output cells: `02_cleaning_and_analysis.ipynb` (one cell) and
`04_continuous_run_improvement_model.ipynb` (seven cells). Output cells and notebook
source text need review for personal observations, identifiers and file paths.

Git path history includes six paths under the inspected personal-context locations.
Changing the current files would not remove their historical versions. The owner
must choose between a reviewed sanitized publication copy and explicitly approved
history cleanup. Keep the private working copy intact in either case. Nothing in
this pass has attempted either operation.

## Checks completed

- `.env` is not tracked. No current tracked files under `data/` or `artifacts/`.
- A narrow scan of tracked text found no OpenAI-key-shaped strings. This does **not**
  prove absence of credentials, identifiers or sensitive historical content.
- The new `.env.example` contains a clearly labelled local placeholder password and
  an empty API-key field.
- The new demo, screenshots and evaluation snapshots use explicitly synthetic
  athlete data. The paid evaluator never opens the application database.

## Release gates

- [ ] Approve a publication/privacy approach after reviewing the paths above.
- [ ] Choose the repository license; no license was assigned on the owner's behalf.
- [ ] Complete independent usability/answer review of the October 19 batch and corrective retest; retain earlier failures in the published evaluation history.
- [x] Verify a fresh dependency installation, core suite, offline evaluation and
  synthetic browser demo from a private-file-free publication-style copy.
- [ ] Verify the workflow on hosted GitHub Actions from the approved publication tree.
- [ ] Review README, evaluation limitations and synthetic demo media.
- [ ] Approve the final commit/release tag and publishing action.

The app has no authentication or multi-user separation. A public repository/demo
video is appropriate; an internet-exposed personal application is outside this release
preparation and requires a separate deployment/security decision.
