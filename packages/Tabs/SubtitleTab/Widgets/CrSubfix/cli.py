"""cr-subfix CLI: correct Crunchyroll ES-ES tracks using EN/LAT witnesses.

Examples:
  python cli.py fix episode.mkv --es 3 --lat 4 --en 10 --out out_dir --mux
  python cli.py fix episodes_dir --es 3 --lat 4 --en 10 --dry-run
  python cli.py fix source.ass --en en.ass --lat lat.ass --out out_dir
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_COMPARE_ENGINE = _HERE.parent / "Compare" / "engine"
for _path in (str(_COMPARE_ENGINE), str(_HERE / "engine"), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

if not os.environ.get("MKVTOOLNIX_PATH"):
    _repo_root = _HERE.parents[4]
    if sys.platform == "win32":
        _tools_system = "Windows64" if sys.maxsize > 2**32 else "Windows32"
    elif sys.platform.startswith("linux"):
        _tools_system = "Linux"
    else:
        _tools_system = "Other Systems"
    _portable_tools = _repo_root / "Resources" / "Tools" / _tools_system
    if _portable_tools.is_dir():
        os.environ["MKVTOOLNIX_PATH"] = str(_portable_tools)

from core.cache import CorrectionCache
from core.correct import correct_cues
from core.document import build_subtitle, load_document
from core.extract import (
    cleanup_extract_cache,
    detect_tracks,
    find_track,
    list_tracks,
    load_track_cues,
    source_key_for,
)
from core.mux import default_output_path, mux_corrected_track
from core.provider import (
    OpenCodeProvider,
    ProviderCancelled,
    ProviderError,
    resolve_provider_config,
)
from core.report import (
    build_report,
    evaluate_reference,
    write_report_files,
)
from subs import parse_sub_file


def _log(message: str) -> None:
    print(message, flush=True)


def _episode_name(path: str) -> str:
    return Path(path).name


def _collect_inputs(source: str) -> list[Path]:
    root = Path(source)
    if root.is_dir():
        return sorted(
            (p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".mkv"),
            key=lambda p: p.name.lower(),
        )
    return [root]


def _resolve_local_track(value: str, base_dir: Path, base_stem: str) -> str | None:
    path = Path(value)
    direct = [path] if path.is_absolute() else [base_dir / path, path]
    for candidate in direct:
        if candidate.is_file():
            return str(candidate)
    stem = (
        path.stem
        if path.suffix.lower() in (".ass", ".ssa", ".srt")
        else str(value)
    )
    for suffix in (".ass", ".ssa", ".srt"):
        for candidate in (
            base_dir / f"{value}{suffix}",
            base_dir / f"{base_stem}_{stem}{suffix}",
            base_dir / f"{base_stem}.{stem}{suffix}",
            base_dir / f"{base_stem} {stem}{suffix}",
        ):
            if candidate.is_file():
                return str(candidate)
    return None


def _prepare_mkv_tracks(
    video: Path,
    args: argparse.Namespace,
) -> tuple[dict[str, dict], dict[str, str], str | None]:
    tracks, error = list_tracks(str(video))
    if error:
        return {}, {}, error
    if not tracks:
        return {}, {}, "The MKV has no subtitle tracks"
    detected = detect_tracks(tracks)
    tids = {
        "es": args.es or detected.get("es", ""),
        "en": args.en or detected.get("en", ""),
        "lat": args.lat or detected.get("lat", ""),
    }
    if not tids["es"]:
        return {}, {}, "No ES-ES track detected; pass --es TID"
    selected: dict[str, dict] = {}
    for lane, tid in tids.items():
        if not tid:
            selected[lane] = None  # type: ignore[assignment]
            continue
        track = find_track(tracks, tid)
        if track is None:
            return {}, {}, f"TID {tid} ({lane}) not found in {video.name}"
        if not track.get("is_text", True):
            return {}, {}, f"TID {tid} ({lane}) is image-based, not text"
        selected[lane] = track
    if selected.get("en") is None and selected.get("lat") is None:
        return {}, {}, "At least one witness track is required (--en or --lat)"
    return selected, tids, None


def _prepare_local_tracks(
    es_path: Path,
    args: argparse.Namespace,
) -> tuple[dict[str, dict], dict[str, str], str | None]:
    base_dir = es_path.parent if str(es_path.parent) else Path(".")
    base_stem = es_path.stem
    selected: dict[str, dict] = {}
    paths: dict[str, str] = {}
    for lane in ("es", "en", "lat"):
        raw = getattr(args, lane)
        if lane == "es":
            selected["es"] = {"path": str(es_path)}
            paths["es"] = str(es_path)
            continue
        if not raw:
            selected[lane] = None  # type: ignore[assignment]
            continue
        resolved = _resolve_local_track(raw, base_dir, base_stem)
        if not resolved:
            return {}, {}, f"{lane.upper()} subtitle not found: {raw}"
        selected[lane] = {"path": resolved}
        paths[lane] = resolved
    if selected.get("en") is None and selected.get("lat") is None:
        return {}, {}, "At least one witness subtitle is required (--en or --lat)"
    return selected, paths, None


def _run_one(
    source: Path,
    args: argparse.Namespace,
    provider: OpenCodeProvider | None,
    cache: CorrectionCache,
    out_dir: Path,
    model_name: str,
) -> int:
    is_mkv = source.suffix.lower() == ".mkv"
    labels: dict[str, str] = {}
    if is_mkv:
        if not source.is_file():
            _log(f"ERROR: video not found: {source}")
            return 1
        selected, tids, error = _prepare_mkv_tracks(source, args)
        if error:
            _log(f"ERROR: {error}")
            return 1
        labels = dict(tids)
        _log(
            f"== {source.name}: ES={labels.get('es')} EN={labels.get('en') or '-'} "
            f"LAT={labels.get('lat') or '-'}"
        )
        t0 = time.time()
        cues_by_lane: dict[str, list] = {"es": [], "en": [], "lat": []}
        paths: dict[str, str] = {}
        for lane in ("es", "en", "lat"):
            track = selected.get(lane)
            if not track:
                continue

            def on_pct(pct: int, _lane: str = lane) -> None:
                if pct in (0, 100) or pct % 25 == 0:
                    _log(f"  extract {_lane.upper()}: {pct}%")

            cues, dest, load_error, warning = load_track_cues(
                str(source),
                track,
                fast=not args.no_fast,
                on_pct=on_pct,
            )
            if warning:
                _log(f"  WARN: {warning}")
            if load_error:
                _log(f"ERROR ({lane}): {load_error}")
                return 1
            cues_by_lane[lane] = cues or []
            paths[lane] = dest or ""
        source_key = source_key_for(str(source), selected)
        elapsed_extract = time.time() - t0
        _log(
            f"  extracted cues: ES={len(cues_by_lane['es'])} EN={len(cues_by_lane['en'])} "
            f"LAT={len(cues_by_lane['lat'])} ({elapsed_extract:.1f}s)"
        )
    else:
        if not source.is_file():
            _log(f"ERROR: subtitle not found: {source}")
            return 1
        selected, paths, error = _prepare_local_tracks(source, args)
        if error:
            _log(f"ERROR: {error}")
            return 1
        labels = {"es": str(source)}
        if selected.get("en"):
            labels["en"] = str(paths.get("en"))
        if selected.get("lat"):
            labels["lat"] = str(paths.get("lat"))
        _log(f"== {source.name}: ES={source.name}")
        cues_by_lane = {"es": [], "en": [], "lat": []}
        for lane in ("es", "en", "lat"):
            if paths.get(lane):
                try:
                    cues_by_lane[lane] = parse_sub_file(paths[lane])
                except Exception as exc:  # noqa: BLE001 - surface parse error
                    _log(f"ERROR reading {lane} subtitles: {exc}")
                    return 1
        source_key = "|".join(
            f"{lane}:{os.path.abspath(paths[lane])}" for lane in ("es", "en", "lat") if paths.get(lane)
        )

    es_path = paths.get("es") or ""
    try:
        document = load_document(es_path)
    except (OSError, ValueError) as exc:
        _log(f"ERROR reading ES document: {exc}")
        return 1
    del document

    def on_progress(pct: int, message: str) -> None:
        if message or pct in (0, 100) or pct % 10 == 0:
            detail = f" ({message})" if message else ""
            _log(f"  correct: {pct}%{detail}")

    try:
        correction = correct_cues(
            cues_by_lane,
            provider,
            source_key=source_key,
            core_size=args.core_size,
            context=args.context,
            dry_run=bool(args.dry_run),
            cache=cache,
            episode_label=_episode_name(str(source)),
            on_progress=None if args.quiet else on_progress,
            model=(provider.primary_model if provider is not None else model_name),
        )
    except ProviderCancelled:
        _log("Cancelled.")
        return 130
    except ProviderError as exc:
        _log(f"ERROR: {exc}")
        return 2
    except KeyboardInterrupt:
        _log("Cancelled.")
        return 130

    if args.dry_run:
        estimate = correction.get("estimate") or {}
        _log(
            f"  DRY RUN: {correction.get('items_total', 0)} ES cues, "
            f"{correction.get('blocks_total', 0)} blocks, est. "
            f"{estimate.get('prompt_tokens', 0)} prompt + "
            f"{estimate.get('completion_tokens', 0)} completion tokens, "
            f"model {estimate.get('model', '')}, est. ${float(estimate.get('cost_usd') or 0.0):.4f}"
        )
        return 0

    changes: dict[int, dict] = correction.get("changes") or {}
    replacements = {cue_id: change["es"] for cue_id, change in changes.items()}
    stem = source.stem
    fixed_ext = es_path and os.path.splitext(es_path)[1].lower() or ".ass"
    fixed_name = f"{stem} [ES-ES Fixed]{fixed_ext}"
    fixed_path = out_dir / fixed_name
    try:
        build_subtitle(es_path, replacements, str(fixed_path))
    except (OSError, ValueError, IndexError) as exc:
        _log(f"ERROR building fixed subtitle: {exc}")
        return 1

    reference = None
    if args.reference:
        if args.reference.lower() == "auto" and is_mkv:
            # Look for "<stem>.ass/.ssa/.srt" next to the source (hand-fixed copy).
            for candidate in (
                source.with_suffix(".ass"),
                source.with_suffix(".ssa"),
                source.with_suffix(".srt"),
            ):
                if candidate.is_file():
                    reference = str(candidate)
                    break
        elif args.reference.lower() != "auto":
            reference = args.reference
    reference_stats = None
    if reference and os.path.isfile(reference):
        try:
            reference_stats = evaluate_reference(
                cues_by_lane["es"], changes, parse_sub_file(reference)
            )
        except Exception as exc:  # noqa: BLE001 - report reference errors
            _log(f"  WARN: could not evaluate reference: {exc}")

    report = build_report(
        episode_label=_episode_name(str(source)),
        video_path=str(source) if is_mkv else "",
        tracks=labels,
        changes=changes,
        correction=correction,
        total_es_cues=len(cues_by_lane["es"]),
        reference=reference_stats,
    )
    report_json, report_md = write_report_files(report, str(out_dir), fixed_name[:-len(fixed_ext)])
    usage = report["usage"]
    stats = report["stats"]
    reasons = ", ".join(f"{k}={v}" for k, v in (stats.get("reasons") or {}).items())
    _log(
        f"  OK: {stats['changes']}/{stats['es_cues']} ES cues changed "
        f"({stats['intact_pct']}% intact) | reasons: {reasons or '-'} | "
        f"model: {', '.join(usage['models']) or '-'} | "
        f"cost est. ${usage['cost_usd']:.4f} | {usage['calls']} calls, "
        f"{stats['cached_blocks']} cached blocks"
    )
    if reference_stats:
        _log(
            f"  REF: matched={reference_stats['matched']} both={reference_stats['both_changed']} "
            f"exact={reference_stats['exact_match']} "
            f"ours_only={reference_stats['our_only_changed']} "
            f"ref_only={reference_stats['reference_only_changed']} "
            f"intact={reference_stats['intact']}"
        )
    if stats.get("violations"):
        _log(f"  QA rejections/retries: {stats['violations']} (see report)")
    if stats.get("failed_blocks"):
        _log(
            f"  WARN: {stats['failed_blocks']} block(s) failed and were left "
            "unchanged (see report)"
        )
    _log(f"  fixed subtitle: {fixed_path}")
    _log(f"  report: {report_json}")
    _log(f"  report: {report_md}")

    if args.mux and is_mkv:
        out_mkv = (
            Path(args.out_mkv).resolve()
            if args.out_mkv
            else default_output_path(str(source), str(out_dir))
        )
        _log(f"  mux: -> {out_mkv}")

        def mux_pct(pct: int) -> None:
            if pct in (0, 100) or pct % 10 == 0:
                _log(f"  mux: {pct}%")

        out, mux_error = mux_corrected_track(
            str(source),
            str(fixed_path),
            str(out_mkv),
            on_progress=mux_pct,
        )
        if mux_error or not out:
            _log(f"ERROR: mux failed: {mux_error}")
            return 1
        out_path = Path(out)
        report_base = out_path.with_suffix("")
        try:
            target_json = f"{report_base}.report.json"
            target_md = f"{report_base}.report.md"
            if os.path.abspath(target_json) != os.path.abspath(report_json):
                shutil.copyfile(report_json, target_json)
            if os.path.abspath(target_md) != os.path.abspath(report_md):
                shutil.copyfile(report_md, target_md)
        except OSError as exc:
            _log(f"  WARN: could not copy report next to output: {exc}")
        _log(f"  mux OK: {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cr-subfix",
        description="Correct Crunchyroll ES-ES subtitles with EN/LAT witnesses.",
        epilog=(
            "Correction blocks are cached under the temp folder; re-running the same "
            "source/model resumes automatically. Use --no-cache to ignore cached blocks."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    fix = sub.add_parser("fix", help="Correct an MKV, folder of MKVs, or local .ass/.srt")
    fix.add_argument("source", help="MKV/episode folder or local .ass/.srt file")
    fix.add_argument("--es", help="ES-ES track TID for MKV (auto-detected if omitted)")
    fix.add_argument("--en", help="EN track TID for MKV, or path for local subtitles")
    fix.add_argument("--lat", help="LATAM track TID for MKV, or path for local subtitles")
    fix.add_argument("--out", help="Output directory (default: next to source)")
    fix.add_argument("--mux", action="store_true", help="Append track to an MKV with mkvmerge")
    fix.add_argument("--out-mkv", help="Explicit output MKV path when --mux is set")
    fix.add_argument("--model", help="Primary OpenCode model id")
    fix.add_argument("--base-url", help="Override inference base URL")
    fix.add_argument("--api-key", help="Override OpenCode API key (else env/settings)")
    paygo_mode = fix.add_mutually_exclusive_group()
    paygo_mode.add_argument(
        "--allow-paygo",
        dest="allow_paygo",
        action="store_true",
        default=None,
        help="Allow switching to the pay-as-you-go endpoint on a Go HTTP 403",
    )
    paygo_mode.add_argument(
        "--no-paygo",
        dest="allow_paygo",
        action="store_false",
        help="Never switch to the pay-as-you-go endpoint (overrides env/settings)",
    )
    fix.add_argument(
        "--reference",
        help="Hand-fixed reference .ass for metrics (or 'auto' for '<stem>.ass' next to the source)",
    )
    fix.add_argument("--dry-run", action="store_true", help="Estimate tokens/cost only")
    fix.add_argument("--no-cache", action="store_true", help="Disable correction cache")
    fix.add_argument("--no-fast", action="store_true", help="Skip fast MKV extraction")
    fix.add_argument("--quiet", action="store_true", help="Less per-block output")
    fix.add_argument("--core-size", type=int, default=30, help="ES cues per block")
    fix.add_argument("--context", type=int, default=4, help="Context cues around blocks")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "fix":
        parser.error("unknown command")
    inputs = _collect_inputs(args.source)
    if not inputs:
        _log(f"ERROR: no .mkv files found in {args.source}")
        return 1
    if args.out_mkv and len(inputs) > 1:
        _log("ERROR: --out-mkv only supports a single input; omit it for batches.")
        return 2

    config = resolve_provider_config(
        explicit_key=args.api_key,
        explicit_base_url=args.base_url,
        explicit_model=args.model,
        explicit_allow_paygo=args.allow_paygo,
    )
    if not args.dry_run and not config.get("hasKey"):
        _log(
            "ERROR: no OpenCode API key found. Set OPENCODE_API_KEY, pass --api-key, "
            "or sign in with OpenCode (provider opencode-go)."
        )
        return 2
    provider: OpenCodeProvider | None = None
    if not args.dry_run:
        provider = OpenCodeProvider(
            model=config["model"],
            base_url=config["baseUrl"],
            api_key=config["apiKey"],
            allow_paygo_fallback=config["allowPaygoFallback"],
            reasoning_effort=config.get("reasoningEffort"),
            on_event=lambda kind, message: _log(f"  [{kind}] {message}"),
        )
        _log(
            f"provider: model={config['model']} base={config['baseUrl']} "
            f"key={config['keySource']} "
            f"paygo-fallback={'on' if config['allowPaygoFallback'] else 'off'} "
            f"reasoning={config.get('reasoningEffort') or 'auto'}"
        )
    else:
        _log(
            f"dry-run provider: model={config['model']} base={config['baseUrl']} "
            f"paygo-fallback={'on' if config['allowPaygoFallback'] else 'off'}"
        )
    cache = CorrectionCache(enabled=not args.no_cache)
    cache.cleanup()
    cleanup_extract_cache()

    out_dir = Path(args.out).resolve() if args.out else Path(inputs[0]).resolve().parent
    if args.out:
        out_dir.mkdir(parents=True, exist_ok=True)

    final_code = 0
    for source in inputs:
        try:
            code = _run_one(
                source.resolve(),
                args,
                provider,
                cache,
                out_dir,
                config["model"],
            )
        except Exception as exc:  # noqa: BLE001 - CLI surfaces unexpected errors
            _log(f"ERROR processing {source.name}: {exc}")
            code = 1
        if code != 0:
            final_code = code
    return final_code


if __name__ == "__main__":
    raise SystemExit(main())
