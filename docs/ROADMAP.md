# Roadmap MKV Muxing Batch GUI (fork)

Scratchpad, like `desuka`'s ROADMAP: nothing here is guaranteed,
they are just ideas. What enters a build leaves here to a commit
in `dev`. Discarded things go to `docs/backlog.md`, not here.

Sources: `TODO.txt` (bug + metadata tab), `docs/upstream-tracking.md`
(pending upstream range), `docs/backlog.md` (parked, not active plan).

## Mux engine (real debt)

### Fix `fast ↔ normal` switch without restart

- **Source:** `TODO.txt:1-2` (`Known BUG to be fix`).
- Repro: mux in fast (or normal) mode in one session, then switch
  mode without closing and relaunching.
- Expected in the fix build: repro with 1-2 episodes, captured log,
  root cause in `JobQueueTable` / `MuxSetting` / worker reuse, manual
  mux test in both modes. Recipe goes to `docs/diagnostic-kit.md`.

### Metadata tab (remove title, etc.)

- **Source:** `TODO.txt:4-5` (`New Feature 1. Metadata tab
  for remove title and etc.`).
- Only explicit new feature requested that does not exist yet.
- Open design: via `mkvpropedit` fast-path or re-mux, per-file
  vs batch. Own build with manual tests, not mixed with anything else.

## Pending upstream (single upstream, no inline markers)

### `72335d9` + `f9d677b`: startup reliability, MKVToolNix next to exe

- **Source:** `docs/upstream-tracking.md` row `Pendiente`.
- Compare against current `packages/Startup/GlobalFiles.py`
  (`MKVMERGE_PATH` / `MKVPROPEDIT_PATH` / `MKVEXTRACT_PATH`
  order PATH → Program Files → `Resources/Tools/<sistema>/`).
- Port adapted, never cherry-pick (history purged, no merge-base;
  `JobQueueTable` / `GetJsonForMkvmergeJob` diverged). Row goes to
  the decisions table in the same commit, tag
  `upstream-last-reviewed` moves forward.
- No PRs or merges against `origin` ever (`origin` = Khaoklong51
  read-only, `fork` = work). See `docs/workflow.md` + `docs/upstream-tracking.md`.

### `has_video` / jobs without video: NOT roadmap, stays parked

- Tracked in `docs/backlog.md` (`has_video`, partial backport of
  `d857ea2` in `e4433ac`). Promote to roadmap only when activated,
  in its own build with manual tests.

## Infra / releases (hygiene from the `desuka` comparison)

- Single version source: `packages/Startup/Version.py:VERSION`
  mandates, `pyproject.toml:version` mirrors it. Tags always `vN`
  (`1.0.4` without `v` is legacy, do not repeat). Audit in step 0
  of `/release`.
- Packaging: `setup.py` (cx-Freeze) stays; final zips go to `.dist/`
  (gitignored), `build/` stays as local cx-Freeze scratch
  (gitignored). `Prepare Exe.rar` is legacy to remove once its
  unique content is migrated.
- Bilingual docs: `README.es.md` = source, `README.md` = EN mirror
  via `/translate`. Flow `/changelog-preview` (ES in `dev`) →
  README ES → `/translate` → merge `[vN]` + tag lockstep →
  `/release` (only `--draft`, manual publish). See
  `docs/workflow.md`.
- Keep `docs/diagnostic-kit.md` alive (recipes, not log dumps).

## Inferred by AI (not requested, droppable without breakage)

Ideas below were NOT asked in `TODO.txt`, `backlog.md` or
`upstream-tracking.md`. They are gaps I inferred from code/history:

### Attachment: before/after saving preview (trim/filter)

- Done already: total recompute without accumulating per-row toggles
  (`46c93da`), used-unique stats (`6fd2b4f`), `MuxSetting.file_size`
  (+10 MB approx), `VideoTable` Size column.
- Missing (inferred): preview of how much filtering/trimming saves
  per row and in total before queueing. Drop if not interesting.

### Subtitle review: batch-apply + visible diff

- Done already: transactional per-tab review dialog
  (`SubtitleStartReviewDialog.py`,
  `GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES`, `4b840d8`).
- Missing (inferred): apply overrides to N files at once and show
  the delay diff before queueing (`JobQueueTable.apply_subtitle_start_time_sync`).
  Drop if the current per-file flow is enough.

