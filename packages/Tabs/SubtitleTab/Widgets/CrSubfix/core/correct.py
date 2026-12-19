"""Block orchestration: prompt, provider calls, QA retry, rolling summary, cache."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable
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
    ProviderCancelled,
    ProviderError,
    estimate_messages_cost,
)
from .qa import normalize_new_raw, raw_to_plain, validate_change

_log = logging.getLogger(__name__)

Blocker = Callable[[], bool] | None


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


def _add_usage(usage: dict, response: Any) -> None:
    usage["prompt_tokens"] += int(getattr(response, "prompt_tokens", 0) or 0)
    usage["completion_tokens"] += int(getattr(response, "completion_tokens", 0) or 0)
    usage["cached_tokens"] += int(getattr(response, "cached_tokens", 0) or 0)
    usage["cost_usd"] = round(
        float(usage["cost_usd"]) + float(getattr(response, "cost_usd", 0.0) or 0.0), 8
    )
    usage["calls"] += 1
    model = str(getattr(response, "model", "") or "")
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
            accepted[cue_id] = _make_change_record(change, item, new_raw, model)
    return accepted, rejected, out_of_scope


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
    episode_label: str = "",
    model: str | None = None,
) -> dict:
    """Correct ES cues using EN/LAT witnesses.

    Returns changes keyed by ES cue index plus block/usage/violation details.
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
    recent_changes: list[dict] = []
    total_blocks = len(blocks)
    for block in blocks:
        if cancel and cancel():
            raise ProviderCancelled("cancelled")
        block_usage = {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}
        summary = format_rolling_summary(recent_changes)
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
                    _messages_hash(messages),
                ]
            )
            cached = cache.get(cache_key)
        block_info = {
            "index": block["index"],
            "target_ids": len(core_ids),
            "cached": False,
            "model": "",
            "changes": 0,
            "violations": 0,
            "calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
        }
        if cached is not None and (
            cached.get("ok") is not True
            or not isinstance(cached.get("changes"), list)
        ):
            cached = None
        if cached is not None:
            block_info["cached"] = True
            usage["cached_blocks"] += 1
            accepted: dict[int, dict] = {}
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
                    entry, item, normalize_new_raw(entry.get("es", "")), entry_model
                )
            cached_violations = cached.get("violations") or []
            for violation in cached_violations:
                if isinstance(violation, dict):
                    result["violations"].append(violation)
            block_info["model"] = str(cached.get("model") or primary_model)
            block_info["violations"] = len(cached_violations)
        else:
            accepted = {}
            raw_reply = ""
            parsed_changes: list[dict] = []
            model_used = primary_model
            block_ok = True
            try:
                response = provider.chat(messages, cancel=cancel)
                raw_reply = str(getattr(response, "text", "") or "")
                model_used = str(getattr(response, "model", "") or primary_model)
                _add_usage(usage, response)
                _add_block_usage(block_usage, response)
                block_info["calls"] += 1
                parsed_changes, parse_error = parse_changes(raw_reply)
                if parse_error:
                    retry_messages = build_parse_retry_messages(
                        messages, raw_reply, parse_error
                    )
                    response2 = provider.chat(retry_messages, cancel=cancel)
                    raw_reply = str(getattr(response2, "text", "") or "")
                    model_used = str(getattr(response2, "model", "") or model_used)
                    _add_usage(usage, response2)
                    _add_block_usage(block_usage, response2)
                    block_info["calls"] += 1
                    parsed_changes, parse_error = parse_changes(raw_reply)
                    if parse_error:
                        result["violations"].append(
                            {
                                "block": block["index"],
                                "id": None,
                                "stage": "parse_retry",
                                "violations": [parse_error],
                            }
                        )
                        parsed_changes = []
                        block_ok = False
            except ProviderCancelled:
                raise
            except ProviderError:
                raise
            except Exception as exc:
                _log.warning(
                    "cr-subfix block %s failed: %s",
                    block["index"],
                    exc,
                    exc_info=True,
                )
                raise ProviderError(
                    f"block {block['index']} failed: {exc}"
                ) from exc

            accepted, rejected, out_of_scope = _validate_block_changes(
                parsed_changes, core_ids, items_by_id, model_used
            )
            del out_of_scope
            if rejected and raw_reply:
                feedback = [
                    {
                        "id": entry["id"],
                        "es": entry["es"],
                        "violations": entry["violations"],
                    }
                    for entry in rejected
                ]
                retry_messages = build_retry_messages(messages, raw_reply, feedback)
                try:
                    response2 = provider.chat(retry_messages, cancel=cancel)
                    _add_usage(usage, response2)
                    _add_block_usage(block_usage, response2)
                    block_info["calls"] += 1
                    retry_model = str(
                        getattr(response2, "model", "") or model_used
                    )
                    retry_changes, retry_error = parse_changes(
                        str(getattr(response2, "text", "") or "")
                    )
                    if retry_error:
                        result["violations"].append(
                            {
                                "block": block["index"],
                                "id": None,
                                "stage": "retry_parse",
                                "violations": [retry_error],
                            }
                        )
                        block_ok = False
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
                        # Final violations only for changes still rejected after retry.
                        still_bad = {entry["id"]: entry for entry in retry_rejected}
                        for entry in rejected:
                            if entry["id"] in retry_accepted:
                                continue
                            final_entry = still_bad.get(entry["id"])
                            result["violations"].append(
                                {
                                    "block": block["index"],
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
                except ProviderCancelled:
                    raise
                except ProviderError:
                    raise
                except Exception as exc:
                    _log.warning(
                        "cr-subfix block %s retry failed: %s",
                        block["index"],
                        exc,
                        exc_info=True,
                    )
                    raise ProviderError(
                        f"block {block['index']} retry failed: {exc}"
                    ) from exc
            if rejected:
                for entry in rejected:
                    result["violations"].append(
                        {
                            "block": block["index"],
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
                cache.put(
                    cache_key,
                    {
                        "ok": True,
                        "changes": list(accepted.values()),
                        "violations": [
                            item
                            for item in result["violations"]
                            if item.get("block") == block["index"]
                        ],
                        "model": model_used,
                    },
                )
        block_info["changes"] = len(accepted)
        block_info["violations"] = sum(
            1 for item in result["violations"] if item.get("block") == block["index"]
        )
        if not block_info["cached"]:
            block_info["prompt_tokens"] = int(block_usage["prompt_tokens"])
            block_info["completion_tokens"] = int(block_usage["completion_tokens"])
            block_info["cost_usd"] = float(block_usage["cost_usd"])
        result["blocks"].append(block_info)
        if accepted:
            ordered_ids = [
                int(item["id"])
                for item in block["items"]
                if item.get("target") and int(item["id"]) in accepted
            ]
            for cue_id in ordered_ids:
                record = accepted[cue_id]
                result["changes"][cue_id] = record
                recent_changes.append(record)
        if on_progress:
            pct = round((block["index"] + 1) / total_blocks * 100)
            on_progress(min(100, pct), "")
    usage["elapsed_s"] = round(time.time() - started, 2)
    return result


def _add_block_usage(block_usage: dict, response: Any) -> None:
    block_usage["prompt_tokens"] += int(getattr(response, "prompt_tokens", 0) or 0)
    block_usage["completion_tokens"] += int(
        getattr(response, "completion_tokens", 0) or 0
    )
    block_usage["cost_usd"] = round(
        float(block_usage["cost_usd"])
        + float(getattr(response, "cost_usd", 0.0) or 0.0),
        8,
    )
