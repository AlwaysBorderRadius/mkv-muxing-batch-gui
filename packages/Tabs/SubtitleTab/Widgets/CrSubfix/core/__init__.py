"""Shared cr-subfix correction core (stdlib only, no Qt/webview).

Modules:
- document: clone .ass/.srt subtitles replacing only the changed cue text
- qa: per-cue validators (lines, tags, numbers, names, latinisms, CPS)
- prompt / chunk: block building and prompt/response parsing
- provider: OpenCode inference client (Go / pay-as-you-go endpoints)
- correct: block orchestration, retries, rolling summary and cache
- report: JSON/Markdown report and golden-reference comparison
- mux: append the corrected track with mkvmerge
- extract: CLI extraction helper reusing Compare/engine
"""

PROMPT_VERSION = "crsubfix-3"
