# AGENTS.md — mkv muxing batch gui (fork)

GUI batch para muxear MKV con PySide6 + MKVToolNix. Entrada: `main.py`.
Lógica en `packages/`: `Startup/`, `Tabs/`, `Widgets/`.

## Stack

- **Python >=3.10**, **PySide6 >=6.9.2**, `psutil`, `comtypes` (win32), `fonttools>=4.54.0`, `certifi` (TLS de los checks de update con bundle propio).
- **MKVToolNix** vía `packages/Startup/GlobalFiles.py`: `MKVMERGE_PATH`, `MKVPROPEDIT_PATH`, `MKVEXTRACT_PATH` (sistema, Program Files o portable en `Resources/Tools/<sistema>/`).
- **Fuentes**: `packages/Tabs/AttachmentTab/FontAnalysis.py` (`TTFont`/`TTCollection`, `fontTools.subset`) + `packages/Tabs/AttachmentTab/Widgets/FontsAnalysisDialog.py` (preview por episodio en worker `QThread`).
- **Subtítulos**: `packages/Startup/SubtitleStartTimeSync.py` (parse SRT/ASS/SSA/VTT/SUB + sync por delay) + `packages/Tabs/SubtitleTab/Widgets/SubtitleStartReviewDialog.py` (overrides por archivo). Estado global en `packages/Tabs/GlobalSetting.py`, persistencia en `packages/Startup/Options.py` (`setting.json` en AppData).
- Sin tests automatizados: verificación = `ruff` + arranque smoke + prueba manual de mux con 1-2 episodios.

## Ficheros clave + docs

- `packages/Tabs/AttachmentTab/FontAnalysis.py` — familias por hash, dedupe por identidad (PostScript), trim de glifos, extracción de embebidos (`extract_embedded_assets`).
- `packages/Tabs/AttachmentTab/Widgets/FontsAnalysisDialog.py` — `SeriesSummaryWorker` + tabla por grupo de subtítulos.
- `packages/Tabs/AttachmentTab/AttachmentSelection.py` — checkboxes `FilterUnused/FilterEmbedded/Trim` + `FontsAnalysisButton`.
- `packages/Startup/SubtitleStartTimeSync.py` — `get_subtitle_cues`, `compute_start_time_sync_delays`.
- `packages/Tabs/MuxSetting/Widgets/JobQueueTable.py` — `set_attachments_setting_for_job`, `apply_subtitle_start_time_sync`, `setup_queue`.
- `packages/Startup/Options.py`, `packages/Tabs/GlobalSetting.py` — flags nuevos `ATTACHMENT_FILTER_*`, `SUBTITLE_SET_AS_REFERENCE/SYNC_TO_REFERENCE/SYNC_START_OVERRIDES`, `SUBTITLE_COMPARE_INTERNAL_TID/LABEL` (None = batch excluido del comparador), `Update_Check_Enabled/Auto/Skipped_Version`, `Update_Check_Tools_Enabled`, `Update_Tools_Skipped_Version/Last_Check`.
- `packages/Tabs/SubtitleTab/Widgets/Compare/` — hibrido comparador (vendored): `engine/` (`subs/compar/mkv_tools/mkv_sparse`, stdlib-only, sin Qt), `web/` (pestanas por batch + sustitucion + visor en tabla de filas pareadas), `comparator_app.py` (`--session/--result`, `Api` multi-batch), `session_builder.py`/`launcher.py` (`QProcess` + JSON en AppData), `CompareInternalTrackComboBox.py`/`CompareButton.py` (selector TID por pestana), `replace_store.py` (valida/guarda/poda `SUBTITLE_REPLACE_DECISIONS` + lookup con revalidacion de fila). Fase 3: `SingleJobData.subtitle_replace_old_tid/subtitle_tab_index` + `JobQueueTable.set_row_value_subtitle/cell_double_clicked` (hereda idioma/nombre/default/forced + tooltip) + `GetJsonForMkvmergeJob` (`_replace_keep_ids`/`_matches_only_keep_subtitle`/`_setup_replace_keep_subtitles`/`_new_subtitle_file_id`/orden en hueco exacto con reorder combinado). Comparador: `engine/compar.py` alinea anclado por tiempo (offset global por mediana + paseo con re-anclaje por lookahead confirmado + fallback por contenido con el mismo casefold; claves `pair_key` casefold, clasificacion con `norm` + `numbering` solo en fallback; diff por letras via `diff_token_sides` + opcion ver codigos ASS).
- `packages/Startup/Updater.py` — checks de update (stdlib): app contra `releases/latest` del fork (GitHub API) y MKVToolNix contra `latest-release.xml` oficial; `UpdaterWorker`/`MkvToolNixWorker` en `QThread` + `UpdateCheckController`/`CombinedUpdateCheck`; solo notifican, sin descargar.
- `packages/Tabs/SettingTab/Widgets/UpdateAvailableDialog.py` — diálogo combinado (`UpdateItem` por componente: app/tools) con `View` y skip independiente.
- `packages/Startup/Version.py:VERSION` (+ `RELEASE_SUFFIX`) — fuente única de versión (`setup.py` tira de aquí; `pyproject.toml:version` es espejo y debe coincidir; tags siempre `vN`).
- `Resources/Tools/<sistema>/` — portable MKVToolNix local, nunca commiteado (ver `.gitignore`: `mkvmerge`, `mkvpropedit`, `mkvextract` y `lib/` ignorados en las tres plataformas). Orden: sistema/PATH → Program Files → portable local. Si falta una herramienta solo quedan los anteriores.
- `docs/workflow.md` — workflow IA completo (plan → build → review, git lockstep, versión, upstream, releases draft-first, gate de compilado pre-merge).
- `ROADMAP.md` (raíz) — cuaderno de ideas en español (cabecera + pendientes reales).
- `docs/diagnostic-kit.md` — kit de diagnóstico (recetas por clase de fallo, no volcados de logs).
- `docs/upstream-tracking.md` — tracking por rango contra `origin` (sin merge-base, sin PRs; `origin` solo lectura, `fork` trabajo).
- `docs/backlog.md` — aparcado/descartado, no es plan de trabajo.

## Convenciones

- Python con type hints (`str | Path`, `tuple[...]`, `dict[...]`). `line-length = 90` (`ruff.toml` / `[tool.black]`).
- Cachés siempre con clave `(path, mtime, size)`, nunca solo `path` o solo `mtime`. Sin dicts globales sin cota: usar `lru_cache` o limpieza al cambiar de carpeta.
- `Path` vs `str`: `filter_and_trim_attachments` y `SingleJobData.attachments_absolute_path` deben mantener un solo tipo de extremo a extremo (`GetJsonForMkvmergeJob`, `MuxSetting.file_size`). No mezclar sin normalizar.
- Prohibido `except Exception: pass` silencioso en ruta de mux/extracción: advertir con `WarningDialog` o log. El fallback seguro es no filtrar, pero avisando.
- Trabajo pesado (`mkvmerge -J`, `mkvextract`, subset de fuentes) fuera del hilo GUI: `QThread`/`QThreadPool` con cancelación al cerrar el diálogo. No mantener locks durante subprocesos. Señales cross-thread con mutex/cola, nunca flag plano compartido.
- `QCheckBox`/`QPushButton` con tooltip deshabilitado: no duplicar `setEnabled/setDisabled/setToolTip` en cada widget, usar clase base común.
- `setdefault(key, f())` evalúa `f()` siempre: usar `if key not in d: d[key] = f()`.
- Comparar `Path` con `==`, nunca con `is`.
- Comentarios en inglés, cortos. Sin emojis en código.
- `.conf`/`.json` de AppData no se commitean; ningún binario de `Resources/Tools/` se commitea (sistema/PATH o portable local, ver `.gitignore`).

## Workflow (resumen; detalle en docs/workflow.md)

Ciclo por tarea: **plan → build → review**. Tras cada build: verificación + `/review` (subagente `reviewer`, read-only). Ramas: `main` estable, `dev` trabajo diario. Tras build verificado: commit + push a `dev` (a `fork`) automático. A `main` solo por merge explícito `[vN] merge dev` + tag anotado `vN` en lockstep + sync de vuelta `dev == main`; excepción `docs sync` sin tag. Versión única: `Version.py` manda, `pyproject.toml` espejo. Upstream: `origin` solo lectura, tracking por rango en `docs/upstream-tracking.md`, nunca PRs. Releases: `/changelog-preview` → README ES → `/translate` → compilado de prueba en `dev` (gate pre-merge) → merge+tag → `/release` (solo `--draft`, publish manual).
