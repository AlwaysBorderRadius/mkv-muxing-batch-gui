"""Block orchestration: prompt, provider calls, QA retry, rolling summary, cache."""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Any

from lanes import compare_text

from . import PROMPT_VERSION
from .cache import CorrectionCache
from .chunk import DEFAULT_CONTEXT, DEFAULT_CORE_SIZE, build_aligned_items, make_blocks
from .prompt import (
    build_messages,
    build_parse_retry_messages,
    build_retry_messages,
    format_rolling_summary,
    parse_changes,
)
from .provider import (
    MAX_RETRY_TOKENS,
    ProviderCancelled,
    ProviderError,
    estimate_messages_cost,
)
from .qa import normalize_new_raw, raw_to_plain, validate_change

_log = logging.getLogger(__name__)

Blocker = Callable[[], bool] | None
DEFAULT_CONCURRENCY = 3


def _messages_hash(messages: list[dict]) -> str:
    payload = json.dumps(messages, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _make_change_record(
    change: dict,
    item: dict,
    new_raw: str,
    model: str,
) -> dict:
    plain_new = raw_to_plain(new_raw).strip()
    return {
        "id": int(item["id"]),
        "es": new_raw,
        "reason": str(change.get("reason") or "inventada"),
        "note": str(change.get("note") or ""),
        "raw": str(item.get("raw") or ""),
        "plain": str(item.get("plain") or ""),
        "fixed_plain": plain_new,
        "start_ms": int(item.get("start_ms") or 0),
        "end_ms": int(item.get("end_ms") or 0),
        "style": str(item.get("style") or ""),
        "name": str(item.get("name") or ""),
        "en": str(item.get("en") or ""),
        "lat": str(item.get("lat") or ""),
        "model": model,
    }


def _provider_model(provider: Any) -> str:
    model = getattr(provider, "primary_model", None)
    if model:
        return str(model)
    describe = getattr(provider, "describe", None)
    if callable(describe):
        try:
            data = describe()
            if isinstance(data, dict) and data.get("model"):
                return str(data["model"])
        except Exception:  # noqa: BLE001 - descriptive only
            _log.warning("Provider describe() failed", exc_info=True)
    return "unknown"


def _add_response_usage(usage: dict, response: Any, fallback_model: str) -> str:
    usage["prompt_tokens"] += int(getattr(response, "prompt_tokens", 0) or 0)
    usage["completion_tokens"] += int(getattr(response, "completion_tokens", 0) or 0)
    usage["cached_tokens"] += int(getattr(response, "cached_tokens", 0) or 0)
    usage["cost_usd"] = round(
        float(usage["cost_usd"]) + float(getattr(response, "cost_usd", 0.0) or 0.0),
        8,
    )
    usage["calls"] += 1
    model = str(getattr(response, "model", "") or fallback_model or "")
    if model and model not in usage["models"]:
        usage["models"].append(model)
    return model


def _merge_usage(usage: dict, block_usage: dict) -> None:
    usage["prompt_tokens"] += int(block_usage.get("prompt_tokens") or 0)
    usage["completion_tokens"] += int(block_usage.get("completion_tokens") or 0)
    usage["cached_tokens"] += int(block_usage.get("cached_tokens") or 0)
    usage["cost_usd"] = round(
        float(usage["cost_usd"]) + float(block_usage.get("cost_usd") or 0.0),
        8,
    )
    usage["calls"] += int(block_usage.get("calls") or 0)
    for model in block_usage.get("models") or []:
        if model and model not in usage["models"]:
            usage["models"].append(model)


def _is_noop(item: dict, new_raw: str) -> bool:
    if new_raw == str(item.get("raw") or ""):
        return True
    new_plain = raw_to_plain(new_raw)
    return compare_text(new_plain) == compare_text(item.get("plain") or "")


def _validate_block_changes(
    changes: list[dict],
    core_ids: set[int],
    items_by_id: dict[int, dict],
    model: str,
) -> tuple[dict[int, dict], list[dict], list[dict]]:
    accepted: dict[int, dict] = {}
    rejected: list[dict] = []
    out_of_scope: list[dict] = []
    for change in changes:
        cue_id = int(change["id"])
        if cue_id not in core_ids or cue_id not in items_by_id:
            out_of_scope.append({"id": cue_id, "es": change.get("es", "")})
            continue
        if cue_id in accepted:
            continue
        item = items_by_id[cue_id]
        new_raw = normalize_new_raw(change.get("es", ""))
        if _is_noop(item, new_raw):
            continue
        violations = validate_change(
            item.get("raw") or "",
            new_raw,
            item.get("en") or "",
            item.get("lat") or "",
            int(item.get("end_ms") or 0) - int(item.get("start_ms") or 0),
        )
        if violations:
            rejected.append(
                {
                    "id": cue_id,
                    "es": new_raw,
                    "reason": change.get("reason", "inventada"),
                    "violations": violations,
                    "change": change,
                }
            )
        else:
            accepted[cue_id] = _make_change_record(
                change, item, new_raw, model
            )
    return accepted, rejected, out_of_scope


def _provider_accepts_max_tokens(provider: Any) -> bool:
    chat = getattr(provider, "chat", None)
    if not callable(chat):
        return False
    try:
        parameters = inspect.signature(chat).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        param.name == "max_tokens" or param.kind == inspect.Parameter.VAR_KEYWORD
        for param in parameters
    )


def _call_provider(
    provider: Any,
    messages: list[dict],
    cancel: Blocker,
    max_tokens: int | None,
    accepts_max_tokens: bool,
) -> Any:
    if max_tokens is not None and accepts_max_tokens:
        return provider.chat(messages, cancel=cancel, max_tokens=max_tokens)
    return provider.chat(messages, cancel=cancel)


def _emit_update(
    on_update: Callable[[dict], None] | None, payload: dict
) -> None:
    if on_update is None:
        return
    try:
        on_update(payload)
    except Exception:  # noqa: BLE001 - progress observers must not break correction
        _log.warning("cr-subfix progress callback failed", exc_info=True)


def _changes_snapshot(changes: dict[int, dict]) -> list[dict]:
    ordered = sorted(
        changes.values(),
        key=lambda change: (
            int(change.get("start_ms") or 0),
            int(change.get("id") or 0),
        ),
    )
    return [
        {
            "id": int(change.get("id") or 0),
            "es": str(change.get("es") or ""),
            "fixed_plain": str(change.get("fixed_plain") or ""),
            "reason": str(change.get("reason") or ""),
        }
        for change in ordered
    ]


def _process_block(
    block: dict,
    total_blocks: int,
    *,
    items_by_id: dict[int, dict],
    provider: Any,
    primary_model: str,
    source_key: str,
    prompt_ver: str,
    cache: CorrectionCache | None,
    cache_lock: threading.Lock,
    cancel: Blocker,
    episode_label: str,
    summary: str,
    accepts_max_tokens: bool,
    phase_callback: Callable[[int, str, dict], None] | None,
) -> dict:
    block_index = int(block["index"])
    block_usage: dict = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cached_tokens": 0,
        "cost_usd": 0.0,
        "calls": 0,
        "models": [],
    }
    violations: list[dict] = []
    block_info = {
        "index": block_index,
        "target_ids": len(block["core_ids"]),
        "cached": False,
        "model": "",
        "changes": 0,
        "violations": 0,
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_usd": 0.0,
        "ok": True,
        "failed": False,
    }

    def emit_phase(name: str, **extra: Any) -> None:
        if phase_callback is not None:
            phase_callback(block_index, name, extra)

    messages = build_messages(block, total_blocks, episode_label, summary)
    core_ids = {int(cid) for cid in block["core_ids"]}
    cache_key = ""
    cached = None
    if cache is not None and getattr(cache, "enabled", False):
        cache_key = "|".join(
            [
                str(source_key),
                primary_model,
                str(prompt_ver),
                str(getattr(provider, "cache_tag", "") or ""),
                _messages_hash(messages),
            ]
        )
        with cache_lock:
            cached = cache.get(cache_key)
    if cached is not None and (
        cached.get("ok") is not True
        or not isinstance(cached.get("changes"), list)
    ):
        cached = None

    accepted: dict[int, dict] = {}
    block_ok = True
    if cached is not None:
        block_info["cached"] = True
        emit_phase("cached")
        for entry in cached["changes"]:
            try:
                cue_id = int(entry["id"])
            except (KeyError, TypeError, ValueError):
                continue
            item = items_by_id.get(cue_id)
            if item is None or cue_id not in core_ids:
                continue
            entry_model = str(
                entry.get("model") or cached.get("model") or primary_model
            )
            accepted[cue_id] = _make_change_record(
                entry,
                item,
                normalize_new_raw(entry.get("es", "")),
                entry_model,
            )
        for violation in cached.get("violations") or []:
            if isinstance(violation, dict):
                violations.append(violation)
        block_info["model"] = str(cached.get("model") or primary_model)
        block_info["violations"] = len(violations)
    else:
        raw_reply = ""
        parsed_changes: list[dict] = []
        model_used = primary_model
        active_budget: int | None = None
        base_budget = int(getattr(provider, "max_tokens", 0) or 0)
        try:
            response = _call_provider(
                provider, messages, cancel, None, accepts_max_tokens
            )
            raw_reply = str(getattr(response, "text", "") or "")
            model_used = _add_response_usage(
                block_usage, response, primary_model
            )
            block_info["calls"] += 1
            finish_reason = str(getattr(response, "finish_reason", "") or "")
            parsed_changes, parse_error = parse_changes(raw_reply)
            truncated = finish_reason == "length" or not raw_reply.strip()
            if parse_error or truncated:
                emit_phase(
                    "parse_retry",
                    reason=parse_error or "truncated",
                    finish_reason=finish_reason,
                )
                retry_messages = build_parse_retry_messages(
                    messages, raw_reply, parse_error or "finish_reason=length"
                )
                if accepts_max_tokens and base_budget > 0 and truncated:
                    active_budget = min(MAX_RETRY_TOKENS, base_budget * 2)
                response2 = _call_provider(
                    provider,
                    retry_messages,
                    cancel,
                    active_budget,
                    accepts_max_tokens,
                )
                raw_reply = str(getattr(response2, "text", "") or "")
                model_used = _add_response_usage(
                    block_usage, response2, model_used
                )
                block_info["calls"] += 1
                finish_reason = str(
                    getattr(response2, "finish_reason", "") or ""
                )
                truncated = finish_reason == "length" or not raw_reply.strip()
                parsed_changes, parse_error = parse_changes(raw_reply)
                if parse_error or truncated:
                    violations.append(
                        {
                            "block": block_index,
                            "id": None,
                            "stage": "parse_retry",
                            "violations": [
                                parse_error or "empty/truncated response"
                            ],
                            "finish_reason": finish_reason,
                        }
                    )
                    parsed_changes = []
                    block_ok = False
                    block_info["ok"] = False
                    block_info["failed"] = True

            accepted, rejected, out_of_scope = _validate_block_changes(
                parsed_changes, core_ids, items_by_id, model_used
            )
            del out_of_scope
            if rejected and raw_reply:
                emit_phase("qa_retry", count=len(rejected))
                feedback = [
                    {
                        "id": entry["id"],
                        "es": entry["es"],
                        "violations": entry["violations"],
                    }
                    for entry in rejected
                ]
                retry_messages = build_retry_messages(
                    messages, raw_reply, feedback
                )
                retry_budget = active_budget
                response2 = _call_provider(
                    provider,
                    retry_messages,
                    cancel,
                    retry_budget,
                    accepts_max_tokens,
                )
                retry_model = _add_response_usage(
                    block_usage, response2, model_used
                )
                block_info["calls"] += 1
                retry_text = str(getattr(response2, "text", "") or "")
                retry_finish = str(
                    getattr(response2, "finish_reason", "") or ""
                )
                retry_truncated = (
                    retry_finish == "length" or not retry_text.strip()
                )
                retry_changes, retry_error = parse_changes(retry_text)
                if retry_truncated and accepts_max_tokens and base_budget > 0:
                    current_budget = int(retry_budget or base_budget)
                    next_budget = min(
                        MAX_RETRY_TOKENS, current_budget * 2
                    )
                    if next_budget > current_budget:
                        response_q = _call_provider(
                            provider,
                            retry_messages,
                            cancel,
                            next_budget,
                            accepts_max_tokens,
                        )
                        retry_model = _add_response_usage(
                            block_usage, response_q, retry_model
                        )
                        block_info["calls"] += 1
                        retry_text = str(
                            getattr(response_q, "text", "") or ""
                        )
                        retry_finish = str(
                            getattr(response_q, "finish_reason", "") or ""
                        )
                        retry_truncated = (
                            retry_finish == "length"
                            or not retry_text.strip()
                        )
                        retry_changes, retry_error = parse_changes(
                            retry_text
                        )
                if retry_error or retry_truncated:
                    violations.append(
                        {
                            "block": block_index,
                            "id": None,
                            "stage": "retry_parse",
                            "violations": [
                                retry_error or "empty/truncated response"
                            ],
                            "finish_reason": retry_finish,
                        }
                    )
                else:
                    model_used = retry_model
                    rejected_ids = {entry["id"] for entry in rejected}
                    retry_accepted, retry_rejected, _ = _validate_block_changes(
                        [
                            change
                            for change in retry_changes
                            if int(change["id"]) in rejected_ids
                        ],
                        rejected_ids,
                        items_by_id,
                        retry_model,
                    )
                    accepted.update(retry_accepted)
                    still_bad = {
                        entry["id"]: entry for entry in retry_rejected
                    }
                    for entry in rejected:
                        if entry["id"] in retry_accepted:
                            continue
                        final_entry = still_bad.get(entry["id"])
                        violations.append(
                            {
                                "block": block_index,
                                "id": entry["id"],
                                "stage": "retry",
                                "violations": (
                                    final_entry["violations"]
                                    if final_entry is not None
                                    else list(entry["violations"])
                                ),
                            }
                        )
                    rejected = []
            if rejected:
                for entry in rejected:
                    violations.append(
                        {
                            "block": block_index,
                            "id": entry["id"],
                            "stage": "initial",
                            "violations": entry["violations"],
                        }
                    )

            block_info["model"] = model_used
            if (
                block_ok
                and cache is not None
                and getattr(cache, "enabled", False)
                and cache_key
            ):
                with cache_lock:
                    cache.put(
                        cache_key,
                        {
                            "ok": True,
                            "changes": list(accepted.values()),
                            "violations": violations,
                            "model": model_used,
                        },
                    )
        except ProviderCancelled:
            raise
        except ProviderError:
            raise
        except Exception as exc:
            _log.warning(
                "cr-subfix block %s failed: %s",
                block_index,
                exc,
                exc_info=True,
            )
            raise ProviderError(
                f"block {block_index} failed: {exc}"
            ) from exc

    if not block_ok:
        block_info["ok"] = False
        block_info["failed"] = True
    block_info["changes"] = len(accepted)
    block_info["violations"] = len(violations)
    if not block_info["cached"]:
        block_info["prompt_tokens"] = int(block_usage["prompt_tokens"])
        block_info["completion_tokens"] = int(block_usage["completion_tokens"])
        block_info["cost_usd"] = float(block_usage["cost_usd"])
    ordered_ids = [
        int(item["id"])
        for item in block["items"]
        if item.get("target") and int(item["id"]) in accepted
    ]
    return {
        "block_index": block_index,
        "block_info": block_info,
        "accepted": accepted,
        "ordered_ids": ordered_ids,
        "violations": violations,
        "usage": block_usage,
        "failed": bool(block_info.get("failed")) or not block_ok,
        "cached": bool(block_info["cached"]),
    }


def correct_cues(
    cues_by_lane: dict[str, list[Any]],
    provider: Any,
    *,
    source_key: str = "",
    core_size: int = DEFAULT_CORE_SIZE,
    context: int = DEFAULT_CONTEXT,
    prompt_ver: str = PROMPT_VERSION,
    cache: CorrectionCache | None = None,
    dry_run: bool = False,
    cancel: Blocker = None,
    on_progress: Callable[[int, str], None] | None = None,
    on_update: Callable[[dict], None] | None = None,
    concurrency: int | None = None,
    episode_label: str = "",
    model: str | None = None,
) -> dict:
    """Correct ES cues using EN/LAT witnesses.

    Returns changes keyed by ES cue index plus block/usage/violation details.
    `on_update` receives structured progress events (phase/block changes).
    """
    started = time.time()
    items, _grouped = build_aligned_items(
        cues_by_lane.get("es") or [],
        cues_by_lane.get("en") or [],
        cues_by_lane.get("lat") or [],
    )
    blocks = make_blocks(items, core_size, context)
    primary_model = str(model or _provider_model(provider))
    usage: dict = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cached_tokens": 0,
        "cost_usd": 0.0,
        "calls": 0,
        "models": [primary_model],
        "cached_blocks": 0,
    }
    result: dict = {
        "changes": {},
        "blocks": [],
        "failed_blocks": [],
        "usage": usage,
        "violations": [],
        "items_total": len(items),
        "blocks_total": len(blocks),
        "dry_run": bool(dry_run),
        "estimate": None,
    }
    if cancel and cancel():
        raise ProviderCancelled("cancelled")
    if not blocks:
        usage["elapsed_s"] = 0.0
        return result

    if dry_run:
        est_prompt = 0
        est_completion = 0
        est_cost = 0.0
        for block in blocks:
            messages = build_messages(block, len(blocks), episode_label, "")
            targets = sum(1 for item in block["items"] if item.get("target"))
            est = estimate_messages_cost(
                primary_model,
                messages,
                output_tokens=max(120, targets * 30),
            )
            est_prompt += int(est["prompt_tokens"])
            est_completion += int(est["completion_tokens"])
            est_cost += float(est["cost_usd"])
            result["blocks"].append(
                {
                    "index": block["index"],
                    "target_ids": targets,
                    "estimated_prompt_tokens": est["prompt_tokens"],
                    "estimated_completion_tokens": est["completion_tokens"],
                    "estimated_cost_usd": est["cost_usd"],
                }
            )
        result["estimate"] = {
            "model": primary_model,
            "prompt_tokens": est_prompt,
            "completion_tokens": est_completion,
            "cost_usd": round(est_cost, 6),
        }
        usage["elapsed_s"] = round(time.time() - started, 2)
        return result

    items_by_id = {int(item["id"]): item for item in items}
    total_blocks = len(blocks)
    workers = max(1, min(int(concurrency or DEFAULT_CONCURRENCY), total_blocks))
    accepts_max_tokens = _provider_accepts_max_tokens(provider)
    cache_lock = threading.Lock()
    recent_changes: list[dict] = []
    completed_blocks = 0
    _emit_update(
        on_update,
        {
            "kind": "start",
            "phase": "starting",
            "block": 1,
            "blocks_total": total_blocks,
            "pct": 0,
            "changes_total": 0,
            "failed_blocks": 0,
            "elapsed_s": 0.0,
        },
    )

    executor = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None
    aborted = False
    try:
        block_pos = 0
        while block_pos < total_blocks:
            wave = blocks[block_pos : block_pos + workers]
            summary = format_rolling_summary(recent_changes)
            wave_pct = round(completed_blocks / total_blocks * 100)
            futures: list[tuple[Any, dict]] = []
            for block in wave:
                if cancel and cancel():
                    raise ProviderCancelled("cancelled")
                _emit_update(
                    on_update,
                    {
                        "kind": "phase",
                        "phase": "request",
                        "block": int(block["index"]) + 1,
                        "blocks_total": total_blocks,
                        "pct": wave_pct,
                        "changes_total": len(result["changes"]),
                        "failed_blocks": len(result["failed_blocks"]),
                    },
                )

                def emit_phase(
                    block_index: int,
                    phase_name: str,
                    extra: dict,
                    _pct: int = wave_pct,
                ) -> None:
                    payload = {
                        "kind": "phase",
                        "phase": phase_name,
                        "block": block_index + 1,
                        "blocks_total": total_blocks,
                        "pct": _pct,
                        "changes_total": len(result["changes"]),
                        "failed_blocks": len(result["failed_blocks"]),
                    }
                    payload.update(extra)
                    _emit_update(on_update, payload)

                worker_provider = (
                    provider.fork() if hasattr(provider, "fork") else provider
                )
                arguments = {
                    "items_by_id": items_by_id,
                    "provider": worker_provider,
                    "primary_model": primary_model,
                    "source_key": source_key,
                    "prompt_ver": prompt_ver,
                    "cache": cache,
                    "cache_lock": cache_lock,
                    "cancel": cancel,
                    "episode_label": episode_label,
                    "summary": summary,
                    "accepts_max_tokens": accepts_max_tokens,
                    "phase_callback": emit_phase if on_update else None,
                }
                if executor is not None:
                    future = executor.submit(
                        _process_block, block, total_blocks, **arguments
                    )
                    futures.append((future, block))
                else:
                    outcome = _process_block(
                        block, total_blocks, **arguments
                    )
                    futures.append((outcome, block))

            def merge_outcome(outcome: dict) -> None:
                nonlocal completed_blocks
                result["blocks"].append(outcome["block_info"])
                result["violations"].extend(outcome["violations"])
                _merge_usage(usage, outcome["usage"])
                if outcome["cached"]:
                    usage["cached_blocks"] += 1
                if outcome["failed"]:
                    result["failed_blocks"].append(
                        int(outcome["block_index"]) + 1
                    )
                for cue_id in outcome["ordered_ids"]:
                    record = outcome["accepted"].get(cue_id)
                    if record is not None:
                        result["changes"][cue_id] = record
                completed_blocks += 1
                pct = min(100, round(completed_blocks / total_blocks * 100))
                elapsed = round(time.time() - started, 2)
                _emit_update(
                    on_update,
                    {
                        "kind": "block_done",
                        "phase": "done",
                        "block": int(outcome["block_index"]) + 1,
                        "blocks_total": total_blocks,
                        "pct": pct,
                        "block_changes": len(outcome["accepted"]),
                        "changes_total": len(result["changes"]),
                        "failed": bool(outcome["failed"]),
                        "failed_blocks": len(result["failed_blocks"]),
                        "cached": bool(outcome["cached"]),
                        "changes": _changes_snapshot(result["changes"]),
                        "elapsed_s": elapsed,
                    },
                )
                if on_progress:
                    pct_value = min(100, pct)
                    on_progress(
                        pct_value,
                        f"block {int(outcome['block_index']) + 1}/{total_blocks}",
                    )

            outcomes: list[dict] = []
            if executor is not None:
                pending = {future for future, _ in futures}
                while pending:
                    if cancel and cancel():
                        pending_now = set(pending)
                        for future in pending_now:
                            future.cancel()
                        # Wait for in-flight workers so no HTTP call outlives the
                        # cancellation and a retry cannot overlap with it.
                        for future in pending_now:
                            if future.cancelled():
                                continue
                            try:
                                future.result()
                            except Exception:  # noqa: BLE001 - cancellation cleanup
                                _log.debug(
                                    "cr-subfix cancelled worker finished",
                                    exc_info=True,
                                )
                        raise ProviderCancelled("cancelled")
                    done, pending = wait(
                        pending,
                        timeout=0.1,
                        return_when=FIRST_COMPLETED,
                    )
                    for future in done:
                        outcome = future.result()
                        outcomes.append(outcome)
                        merge_outcome(outcome)
            else:
                for outcome, _ in futures:
                    outcomes.append(outcome)
                    merge_outcome(outcome)
            for outcome in sorted(
                outcomes, key=lambda entry: int(entry["block_index"])
            ):
                for cue_id in outcome["ordered_ids"]:
                    record = outcome["accepted"].get(cue_id)
                    if record is not None:
                        recent_changes.append(record)
            block_pos += len(wave)
    except BaseException:
        aborted = True
        raise
    finally:
        if executor is not None:
            if aborted:
                executor.shutdown(wait=False, cancel_futures=True)
            else:
                executor.shutdown(wait=True)

    result["blocks"].sort(key=lambda entry: int(entry.get("index") or 0))
    result["violations"].sort(
        key=lambda entry: (
            int(entry.get("block") or 0),
            int(entry.get("id") or -1),
            str(entry.get("stage") or ""),
        )
    )
    usage["elapsed_s"] = round(time.time() - started, 2)
    _emit_update(
        on_update,
        {
            "kind": "complete",
            "phase": "done",
            "block": total_blocks,
            "blocks_total": total_blocks,
            "pct": 100,
            "changes_total": len(result["changes"]),
            "failed_blocks": len(result["failed_blocks"]),
            "elapsed_s": usage["elapsed_s"],
        },
    )
    return result
