# AGENTS.md — mkv muxing batch gui (fork)

GUI batch para muxear MKV con PySide6 + MKVToolNix. Entrada: `main.py`.
Lógica en `packages/`: `Startup/`, `Tabs/`, `Widgets/`.

## Stack

- **Python >=3.10**, **PySide6 >=6.9.2**, `psutil`, `comtypes` (win32), `fonttools>=4.54.0`, `certifi` (TLS de los checks de update con bundle propio).
- **MKVToolNix** vía `packages/Startup/GlobalFiles.py`: `MKVMERGE_PATH`, `MKVPROPEDIT_PATH`, `MKVEXTRACT_PATH` (sistema, Program Files o portable en `Resources/Tools/<sistema>/`).
- **Fuentes**: `packages/Tabs/AttachmentTab/FontAnalysis.py` (`TTFont`/`TTCollection`, `fontTools.subset`) + `packages/Tabs/AttachmentTab/Widgets/FontsAnalysisDialog.py` (preview por episodio en worker `QThread`).
- **Subtítulos**: `packages/Startup/SubtitleStartTimeSync.py` (parse SRT/ASS/SSA/VTT/SUB + sync por delay) + `packages/Tabs/SubtitleTab/Widgets/SubtitleStartReviewDialog.py` (overrides por archivo). Estado global en `packages/Tabs/GlobalSetting.py`, persistencia en `packages/Startup/Options.py` (`setting.json` en AppData).
- Sin tests automatizados: verificación = `ruff` + arranque smoke + prueba manual de mux con 1-2 episodios.

- **Idiomas / i18n**: `packages/Startup/I18n.py` (`tr(texto_en, **params)`, `set_language`, `catalog_snapshot`) + catalogo unico `Resources/Languages/ui/es.json` (claves = texto ingles fuente). `Options.Interface_Language` (`en`/`es`, por defecto `en`) se guarda en `setting.json` y se aplica al arrancar via `MainApplication`; combo en Ajustes (efecto al reiniciar). El comparador recibe `lang` en `session.json`; el visor web usa `Api.ui_i18n()` + `t()`/`data-i18n`/`data-i18n-title`/`data-i18n-aria`. `setup.py` incluye `Resources/Languages/ui/`.

## Ficheros clave + docs

- `packages/Tabs/AttachmentTab/FontAnalysis.py` — familias por hash, dedupe por identidad (PostScript), trim de glifos, extracción de embebidos (`extract_embedded_assets`).
- `packages/Tabs/AttachmentTab/Widgets/FontsAnalysisDialog.py` — `SeriesSummaryWorker` + tabla por grupo de subtítulos.
- `packages/Tabs/AttachmentTab/AttachmentSelection.py` — checkboxes `FilterUnused/FilterEmbedded/Trim` + `FontsAnalysisButton`.
- `packages/Startup/SubtitleStartTimeSync.py` — `get_subtitle_cues`, `compute_start_time_sync_delays`.
- `packages/Tabs/MuxSetting/Widgets/JobQueueTable.py` — `set_attachments_setting_for_job`, `apply_subtitle_start_time_sync`, `setup_queue`.
- `packages/Startup/Options.py`, `packages/Tabs/GlobalSetting.py` — flags nuevos `ATTACHMENT_FILTER_*`, `SUBTITLE_SET_AS_REFERENCE/SYNC_TO_REFERENCE/SYNC_START_OVERRIDES`, `Update_Check_Enabled/Auto/Skipped_Version`, `Update_Check_Tools_Enabled`, `Update_Tools_Skipped_Version/Last_Check`, `Compare_*` (opciones + caché), `Font_Cache_Max_Age_Days` y `File_Title_Source/Custom_Text` (persistidos; `MUX_SETTING_FILE_TITLE_*` en sesión). `SUBTITLE_COMPARE_INTERNAL_TID/LABEL` es solo sesión (None = batch excluido, nunca se autoselecciona ni persiste).
- `packages/Startup/FileTitle.py` — modos de File Title (`keep`/`custom`/`filename`/`remove`), resolución por job y comandos JSON escapados para mkvmerge (`--title`) y mkvpropedit (`--edit info --set/--delete title`); controles `FileTitleSourceComboBox`/`FileTitleCustomLineEdit` en una fila de Mux Setting.
- `packages/Tabs/SubtitleTab/Widgets/Compare/` — hibrido comparador (vendored): `engine/` (`subs/compar` orden estable por tiempo + nº originales/flag moved + rescate de texto idéntico desplazado como resync (siempre activo) + paso opt-in `pairSlots` (ordena por tiempo + une huecos idénticos; off = sin ordenar ni emparejar slots), `mkv_tools/mkv_sparse`, stdlib-only, sin Qt), `web/` (solo visor: pestanas arriba + selector con capítulos desde el arranque + opciones por grupos (lógica/vista) con auto re-comparar + sustitucion + modo libre con selectores de fuente A/B (embebidas/externas, solo lectura, sin barra de sustitucion) + tabla de filas pareadas con cabeceras en cajas + leyenda y filtros abajo sin F8 + resumen al pie (aviso de opciones cambiadas); cierre sin marcas en silencio), `comparator_app.py` (`--session` obligatorio, `--result` opcional: sin él, aplicar devuelve error controlado; `Api` multi-batch con `ui_begin/ui_begin_all`, parejas listadas sin sesión, marcas conservadas al re-comparar; `mode:"free"` catalogo de fuentes cargadas con `ui_free_select` y sin decisiones/result.json), `session_builder.py`/`launcher.py` (`QProcess` + JSON en AppData + limpieza de cache en arranque; `build_free_compare_session`/`write_free_compare_session`/`launch_free` sin `--result`), `CompareInternalTrackComboBox.py`/`CompareButton.py`/`FreeCompareButton.py` (selector TID por pestana, session-only sin autoseleccion; botones `Sustitución…` y `Comparación libre…`), `replace_store.py` (valida/guarda/poda `SUBTITLE_REPLACE_DECISIONS` + lookup con revalidacion de fila). Ajustes agrupa caches (comparador + fonts) con limpieza en arranque.
- `packages/Tabs/SubtitleTab/Widgets/CrSubfix/` — ventana 4 carriles (Fase 2a, offline): `engine/lanes.py` (agrupado por solape EN/LAT/ES/Result), `crsubfix_app.py` (`--session` obligatorio, pywebview + `Api` con `ui_state/ui_set_selection/ui_request/ui_get/ui_i18n`; extrae pistas embebidas reutilizando `Compare/engine` y cachea en `crsubfix_subs_cache`), `web/` (visor con dos modos: `Tabla compacta` por defecto -grupos con columnas imantadas 220ms, anchos por contenido resolviendo spans, casillas pegadas- y `Timeline` 60px/s con `Comprimir huecos`; 4 islas EN/LAT/ES/Result con altura según contenido y scroll vertical por barra si hace falta, cabecera `Columna fija` sticky por defecto o `Flotante` (`--debug`/`CRSUBFIX_DEBUG=1` para DevTools), casillas con altura de texto (mín. 2 líneas), guías animadas con hover por bloque y tooltip de metadatos solo en el tiempo, scroll horizontal compartido y rueda mapeada a horizontal, tiempo dentro de cada casilla, controles persistentes de tamaño texto/tiempo, guías SVG `Flechas`/`Barras` por grupo, cues solapados del mismo carril como carta apilada `+N` con popover al hover, fondo de casilla = fondo ventana, Result verde si `changed`, filtro solo cambiadas, toggle `Result=ES original`, tags ASS), `session_builder.py`/`launcher.py` (`QProcess`, `CrSubfixSessions`, selección automática por idioma/nombre priorizando pistas Crunchyroll), `CrSubfixButton.py` (`Corregir ES-ES…` en `SubtitleSelection`, solo lectura, no bloquea pestaña). Segundo exe `cr-subfix-subs` en `setup.py`.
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
- i18n: textos visibles con `tr("...")` (clave en ingles; valor es en `es.json`; placeholders `{name}` con kwargs). No envolver logs, datos/valores internos (`result.json`, `setting.json`, `[Old]`, `---*---`, nombres de idiomas/presets, argumentos mkvmerge). El visor web usa `t("clave")` y atributos `data-i18n*`; mismo catalogo via `ui_i18n`.
- `.conf`/`.json` de AppData no se commitean; ningún binario de `Resources/Tools/` se commitea (sistema/PATH o portable local, ver `.gitignore`).

## Workflow (resumen; detalle en docs/workflow.md)

Ciclo por tarea: **plan → build → review**. Tras cada build: verificación + `/review` (subagente `reviewer`, read-only). Ramas: `main` estable, `dev` trabajo diario. Tras build verificado: commit + push a `dev` (a `fork`) automático. A `main` solo por merge explícito `[vN] merge dev` + tag anotado `vN` en lockstep + sync de vuelta `dev == main`; excepción `docs sync` sin tag. Versión única: `Version.py` manda, `pyproject.toml` espejo. Upstream: `origin` solo lectura, tracking por rango en `docs/upstream-tracking.md`, nunca PRs. Releases: `/release` crea draft con la mitad ES directa en `.dist/vN-body.md` → edición web del ES → `/translate` añade espejo EN (y README EN desde `README.es.md`) → compilado de prueba en `dev` (gate pre-merge) → merge+tag → `/release` sube asset (solo `--draft`, publish manual).
