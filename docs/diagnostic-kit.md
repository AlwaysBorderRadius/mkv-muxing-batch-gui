# Diagnostic kit (mux / extraction / fonts / sync)

Reusable kit, like `desuka`'s `.docs/diagnostic-kit.md` (here `docs/`
because this repo uses `docs/`): how to debug
a failure class next time, not a one-off log dump. Each section:
symptom, signatures to grep, minimal repro, what is known vs open,
containment, final state. Retired tripwires go to the bottom so they
do not accumulate in code.

## 1. Open incident: `fast ↔ normal` mode switch needs restart

- **Source:** `TODO.txt:1-2`. Only open bug with known repro.
- Symptom (as reported): muxing in fast or normal mode in one
  session, then switching mode without close + relaunch fails.
- What is NOT known yet: exact failure (buttons, worker reuse,
  `MuxSetting` state?), no log signature captured, no bisect done.
- How to re-arm the kit when tackling it:
  - Fresh launch → mux 1 episode in fast → switch to normal →
    capture full log (`main.py`, `GlobalFiles.py` DEBUG level).
  - Grep for `mode`, `worker`, `mkvmerge`, exceptions in
    `JobQueueTable` / `MuxSetting`.
  - Bisect on a clean tree (`git bisect` or a separate worktree, or a
    temp commit; never `git stash` on a dirty tree: risk of losing
    uncommitted work) on `JobQueueTable` / `MuxSetting` /
    worker changes; test both directions (fast→normal, normal→fast).
  - Expected containment: reproducible recipe here + fix in its own
    build with manual mux test in both modes (see
    `docs/workflow.md` verification).

## 2. `mkvmerge -J` / `mkvextract` failures (missing tools)

- Symptom: job fails at analyse or extraction time, or warning
  about filtering disabled.
- Signatures to grep: exit code of `mkvmerge` / `mkvextract`,
  `WarningDialog` about extraction, fallback "no filtering but
  warning" (see `AGENTS.md`: never silent `except: pass` in
  mux/extraction path).
- Repro: rename `Resources/Tools/<sistema>/mkvmerge*` away and run
  with only PATH / Program Files available; check resolution order
  in `packages/Startup/GlobalFiles.py` (`MKVMERGE_PATH`,
  `MKVPROPEDIT_PATH`, `MKVEXTRACT_PATH`).
- Known: fallback is safe (no filtering) but must warn. Missing
  tool never falls back silently.

## 3. Fonts: wrong filter / subset breaking karaoke

- Symptom: font wrongly marked unused, or trimmed font breaking
  styled subs (karaoke, signs).
- Signatures: file + hash + family in `FontAnalysis.py` logs
  (families by hash, dedupe by PostScript identity,
  `extract_embedded_assets`). Two-pass subtitle tag parsing
  (`bd077c6`, `9ab9326` karaoke keywords from real cases).
- Repro: 1-2 episodes with embedded fonts + ASS with karaoke;
  compare `FontsAnalysisDialog` preview per episode vs queued
  result; keep `(path, mtime, size)` cache keys (never `path` alone).
- Known: `filter_and_trim_attachments` and
  `SingleJobData.attachments_absolute_path` must keep a single
  `Path` vs `str` type end to end. Heavy work (`mkvmerge -J`,
  `mkvextract`, subset) stays off the GUI thread (`QThread` /
  `QThreadPool` with cancel on dialog close).

## 4. Subtitle start-time sync: wrong delay

- Symptom: batch synced to the wrong start time, or override lost.
- Signatures: `get_subtitle_cues` /
  `compute_start_time_sync_delays` in
  `packages/Startup/SubtitleStartTimeSync.py` (SRT/ASS/SSA/VTT/SUB),
  per-file overrides in
  `GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES`, transactional
  review (`4b840d8`, `SubtitleStartReviewDialog.py`),
  `JobQueueTable.apply_subtitle_start_time_sync`.
- Repro: reference batch (correct timing) + shifted batch, 1-2
  episodes; isolate parser (cue list) from delay computation, then
  check overrides map per `tab_index`.
- Known: sync already rounds, `Decimal normal_round` was discarded
  upstream (`upstream-tracking.md`).

## 5. GUI freezes (threading)

- Symptom: UI hangs during analyse / queue setup / mux.
- Checklist: heavy work off GUI thread; no locks held during
  subprocesses; cross-thread signals via mutex/queue, never flat
  shared flag; workers cancellable on dialog close. See `AGENTS.md`
  conventions.

## 6. Retired (diagnostic done or vetoed)

- Nothing retired yet. This kit starts open: sections 1-5 are live
  recipes. Move tripwires here when their incident closes or the
  owner vetoes them, with the commits needed to re-arm them.
