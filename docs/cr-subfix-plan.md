# cr-subfix — plan (Fase 1 cerrada)

Estado repo al apuntar esto: rama `dev`, v3.4.0. El comparador ya tiene modo
libre, i18n EN/ES y resync por texto; este documento es la spec cerrada de
cr-subfix (sin implementar todavía).

## Objetivo

Interfaz en el muxer que corrige la pista ES-ES de Crunchyroll usando EN y
ES-LATAM como testigos, con cambios mínimos, literal y fiel, español de España
neutro, sin revisión: ante duda, original intacto. Salida: 4ª pista
`ES-ES Fixed` + report. Más adelante, mismo core en mpv (botón al final del
menú de subs).

## Decisiones validadas con ejemplos

- Enfoque (a): partir de ES-ES y corregir con EN + LATAM. 75-86% líneas
  intactas (CSM 14-20% cambio, Nier 14-25%). Retraducir desde cero descartado.
  Italiano innecesario.
- Testigos con peso por categoría: sentido/humor → ENG manda (LATAM inventa
  `bribones`); números/datos → sesgo LATAM si ENG/LATAM discrepan (100 vs 109:
  ES inventa, LATAM acierta); números y nombres jamás se tocan sin doble
  testigo.
- Sin exclusiones por estilo: se procesa TODO lo de CR (diálogo + carteles, que
  también fallan). Karaoke casi no existe en CR, no merece regla propia.
  SONG/ROMAJI solo aparecen en los fixed del usuario (añadidas a mano), no en
  vanilla.
- Romaji con matiz (senpai vs tsuguko): sin prohibición dura. Regla por
  ponderación igual que números: si todos los testigos lo conservan, se queda
  (`senpai` vocativo, conocido, no disruptivo); si solo el ES lo mete o si
  afecta a la comprensión (`tsuguko` → `sucesor`, LATAM traduce y EN lo aclara),
  se traduce o se quita como digan los testigos.
- Sin regla dura `vosotros siempre` (riesgo de sobre-generación): el vosotros
  sale de comparar pistas + validador anti-latino (`ustedes`, `carro`,
  `computadora`… flag, fix desde testigos, no reemplazo ciego).
- Sin regla especial de vocativo ambiguo (caso YoRHa): lo cubre la comparación
  + umbral conservador. Caso real: `unidades YoRHa existís` era correcto con
  audio/vídeo (comandante arengando); solo-texto no puede decidirlo.
- Reglas duras que sí quedan: `nunca traducir nombres` (si EN y LATAM conservan
  el token idéntico, se conserva), `persona/número/alcance no se cambian sin
  doble testigo`, `nada de censuras/localizaciones` (`Buddha→santo` prohibido).
- `speaker_misattr` (director/Tengen) fuera de alcance v1: se loguea, no se
  auto-corrige sin vídeo. Límite declarado.
- Taxonomía `reason_code`: `inventada, meme, localismo, calco_en, inversa,
  resumen_exceso, honorifico_trato, genero_numero, persona_swap, numero_unidad,
  alcance_plural, posesivo, localizacion_censura, intacta`.

## Arquitectura

Core Python compartido + frontends finos:

- `core/`: `sources (Local|Stream)` → `extract (mkvextract | ffmpeg/ffprobe)` →
  `parse (pysubs2)` → `align (solape IoU, no start exacto)` → `chunk (30-50 +
  overlap 5 + resumen rolling + Name/Style)` → `prompt (reglas)` →
  `provider (OpenCode)` → `correct (threshold)` → `build (ASS clonado)` →
  `cache`.
- `cli.py` batch local/temporada. La pestaña Mux GUI importa `core` (respeta
  `Path`, type hints, `line-length 90`, `QThread`, caché `(path,mtime,size)`,
  sin `except` silencioso).
- Ventana 4 carriles en el muxer (detalle abajo). Luego botón mpv reusa core.

## Interfaz en Mux GUI: ventana 4 carriles

- **Ventana nueva e independiente** lanzada con el patrón del comparador:
  segundo ejecutable (`crsubfix_app.py` + `web/`, target `cr-subfix-subs` en
  `setup.py`), pywebview/WebView2, `QProcess` + `session.json` en AppData +
  `result.json` opcional + poda de sesiones. Módulo hermano; no tocar
  `Compare/`.
- **Reutiliza del comparador:** `engine/mkv_tools.py` (listar/extraer pistas,
  progreso), `engine/mkv_sparse.fast_extract`, `engine/subs.parse_sub_file`,
  clave de caché `(path, size, mtime, tid, codec)`, `Options`/`setting.json`,
  i18n (`tr`, catálogo `Resources/Languages/ui/es.json`, `ui_i18n` con `t()` y
  `data-i18n*`). No reutiliza `compar.py` ni `web/app.js` (son A/B y 2
  columnas); el layout y el agrupador de 4 vías son nuevos.
- **Entrada en `SubtitleTab`:** botón `Corregir ES-ES…` junto a los de
  comparación; 3 selectores de track por batch (ES-ES, EN, LATAM) o
  autodetección por `language` si hay candidata única. Estado de sesión (no
  persistir TID), reglas de bloqueo de pestaña y avisos vía `WarningDialog`.
- **Diseño:** 4 carriles horizontales con cabeceras fijas, de arriba a abajo
  `EN | LAT | ES | Resultado`, columna de tiempo a la izquierda, scroll
  virtualizado (200-350 filas).
- **Alineado:** filas por segmento temporal (grupos por solape, no por `start`
  exacto). Si un carril tiene 2 cues en el tiempo en que otro tiene 1, ambas
  se apilan en su celda; la fila adopta la altura del carril más alto y los
  demás quedan alineados a su lado. 1 cue fusionando 2 del otro carril = mismo
  grupo; carril sin cue = celda vacía.
- **Resaltado:** celda `Resultado` en verde cuando `changed=true`; tooltip con
  `reason_code`; filas intactas en blanco. Extras: filtro "solo cambiadas",
  contador resumen (`% intactas / fix / motivo`), toggle
  `Resultado = ES original` y botón `Corregir` si se abre antes de procesar.
- **Modo offline primero:** el visor se valida con los `.ass` de ejemplo del
  usuario (`D:\Videos\.Workeo2\ejemplos`), usando su pista corregida como
  columna Resultado, sin llamadas API.

## Orden de implementación (actualizado: visor primero)

1. **2a — ventana 4 carriles + agrupador offline:** core de agrupado temporal +
   engine reutilizado + `crsubfix_app.py`/`web/` + botón/selectores en
   `SubtitleTab` + target en `setup.py`. Validar alineado y render con los
   ejemplos (vanilla ES vs fixed del usuario), sin API.
2. **2b — core de corrección + CLI local:** prompt, provider OpenCode,
   correct, build ASS, caché; piloto golden set; mux de la 4ª pista + report.
3. **2c — botón mpv** (reusa core; detalle abajo).
4. **2d — StreamSource Seanime** (misma UX, adaptador http).
5. **2e — Whisper opcional** solo `persona/numero` en disputa.

## Integración mpv (cerrada, pendiente de implementar)

- Sin auto-arranque: solo bajo demanda.
- mpvnet nativo: bajo marcador `END` en `input.conf`, `Subtitle > -` +
  `Subtitle > ✨ Corregir ES-ES (Desuka)` → `script-message-to cr_subfix run`.
  Último del submenú Subtitle.
- ModernX `cy_sub`: fila sintética final en `track_menu_build()` (`osc_id=-1`);
  en `track_menu_select()` dispara job en vez de `set sub`. Estados
  `… → ⏳ N% → ✓ lista (sub-add + auto-set)`, con `cancel`, sin reentrancia. En
  ventana estrecha solo toast + keybind.
- `cr_subfix.lua`: detecta local/stream, hit caché = instantáneo; si no,
  `mp.utils.subprocess` a `python.exe` con args directos (sin shell/consola),
  OSD vía `modernx-toast`. Respeta límite 200 locales chunk, marcadores
  `CUSTOM Desuka`, sección `menu-controls`, validación en `validate_user_opts`.
- Seanime: URL `http://127.0.0.1…`, `ffprobe/ffmpeg`, clave
  `(infohash/media-title, file_index, track_ids)`, estado `waiting-data` con
  backoff, `sub-add` en sesión + caché AppData. Orden: primero local,
  StreamSource después.

## Proveedor (1 sola sub)

Endpoint `https://opencode.ai/inference/openai/v1`, `OPENCODE_API_KEY` (nunca
en el repo; `setting.json`/env). Default `opencode/muse-spark-1.3`; fallbacks
`gemini-3.8-flash, gpt-6.2-sol, deepseek-v4.1-flash`; escalado del bloque en
disputa a `sonnet/opus`. Caché `(source_key, model, prompt_ver, block_hash)` +
resume + backoff 429. Objetivo <$0.10/ep.

## Validación y QA

Por bloque: nº líneas, tags balanceados, `\N`, CPS≤25, `¿?¡!`, no-truncado, sin
latino, sin token no-español si testigos traducen. Fallo → 1 reintento → si
persiste, originales. Golden: sus diffs (~200 líneas) + 12 capturas Discord
como few-shots. Métricas: `% intacta/fix bueno/regresión`, violaciones es-ES,
coste Spark vs Sol/Flash.

## Convenciones del repo aplicables

- Python type hints, `line-length 90`, `ruff`.
- i18n: textos visibles con `tr("...")` (clave en inglés; traducción en
  `Resources/Languages/ui/es.json`), visor web con `t()`/`data-i18n*`; no
  traducir logs/datos internos. `Options.Interface_Language` (`en`/`es`).
- Cachés con clave `(path, mtime, size)`, cotas/limpieza; `Path` con `==`.
- Trabajo pesado fuera del hilo GUI (`QThread`/`QProcess`, cancelación);
  prohibido `except Exception: pass` silencioso en extracción/mux.
- Sin tests automatizados: verificación = `ruff` + arranque smoke + prueba
  manual con 1-2 episodios (para cr-subfix: ejemplos CSM y Nier).
