# cr-subfix — plan cerrado (Fase 1)

## Objetivo
Botón al final del menú de subs en mpv (`✨ Corregir ES-ES`) que genera en fondo una 4ª pista ES-ES corregida desde las 3 pistas del episodio (ES-ES + EN + LATAM). Cambios mínimos, literal y fiel (ES-España neutro), sin revisión: ante duda, original intacto.

## Decisiones validadas con ejemplos
- Enfoque (a): partir de ES-ES y corregir con EN + LATAM. 75-86% líneas intactas (CSM 14-20% cambio, Nier 14-25%). Retraducir desde cero queda descartado. Italiano innecesario.
- Testigos con peso por categoría: sentido/humor → ENG manda (LATAM inventa `bribones`); números/datos → sesgo LATAM si ENG/LATAM discrepan (100 vs 109: ES inventa, LATAM acierta); números y nombres jamás se tocan sin doble testigo.
- Sin exclusiones por estilo: se procesa TODO lo de CR (diálogo + carteles, que también fallan). Karaoke casi no existe en CR, no merece regla propia. SONG/ROMAJI solo aparecen en los fixed del usuario (añadidas a mano), no en vanilla.
- Romaji con matiz (senpai vs tsuguko): sin prohibición dura. Regla por ponderación igual que números: si todos los testigos lo conservan, se queda (`senpai` vocativo, conocido, no disruptivo); si solo el ES lo mete o si afecta a la comprensión (`tsuguko` → `sucesor`, LATAM traduce y EN lo aclara), se traduce/quitacomo digan los testigos.
- Sin regla dura `vosotros siempre` (riesgo de sobre-generación): el vosotros sale de comparar pistas + validador anti-latino (`ustedes`, `carro`, `computadora`… flag, fix desde testigos, no reemplazo ciego).
- Sin regla especial de vocativo ambiguo (caso YoRHa): lo cubre la comparación + umbral conservador.
- Reglas duras que sí quedan: `nunca traducir nombres` (si EN y LATAM conservan el token idéntico, se conserva), `persona/número/alcance no se cambian sin doble testigo`, `nada de censuras/localizaciones` (`Buddha→santo` prohibido).
- `speaker_misattr` (director/Tengen) fuera de alcance v1: se loguea, no se auto-corrige sin vídeo. Límite declarado.
- Taxonomía `reason_code`: `inventada, meme, localismo, calco_en, inversa, resumen_exceso, honorifico_trato, genero_numero, persona_swap, numero_unidad, alcance_plural, posesivo, localizacion_censura, intacta`.

## Arquitectura
Core Python compartido + frontends finos:
- `core/`: `sources (Local|Stream)` → `extract (mkvextract | ffmpeg/ffprobe)` → `parse (pysubs2)` → `align (solape IoU, no start exacto)` → `chunk (30-50 + overlap 5 + resumen rolling + Name/Style)` → `prompt (reglas)` → `provider (OpenCode)` → `correct (threshold)` → `build (ASS clonado)` → `cache`.
- `cli.py` batch local/temporada. Luego pestaña Mux GUI importa `core` (respeta `Path`, type hints, `line-length 90`, `QThread`, caché `(path,mtime,size)`, sin `except` silencioso).
- `cr_subfix.lua` + `script-opts/cr_subfix.conf`: launcher mpv (fino).

## Orden de implementación (acordado): muxer primero, mpv después
1. **2a — core + CLI local** (iteración permanente, afinar prompt/umbral con golden set de sus `.ass` + 12 capturas Discord).
2. **2b — pestaña Mux GUI** (batch, mux 4ª pista, report).
3. **2c — botón mpv** (reusa core; ver detalle abajo, ya cerrado para no perderse).
4. **2d — StreamSource Seanime** (misma UX, adaptador http).
5. **2e — Whisper opcional** solo `persona/numero` en disputa.

## Integración mpv (cerrada, pendiente de implementar)
- Sin auto-arranque: solo bajo demanda.
- mpvnet nativo: bajo marcador `END` en `input.conf`, `Subtitle > -` + `Subtitle > ✨ Corregir ES-ES (Desuka)` → `script-message-to cr_subfix run`. Último del submenú Subtitle.
- ModernX `cy_sub`: fila sintética final en `track_menu_build()` (`osc_id=-1`); en `track_menu_select()` dispara job en vez de `set sub`. Estados `… → ⏳ N% → ✓ lista (sub-add + auto-set)`, con `cancel`, sin reentrancia. En ventana estrecha solo toast + keybind.
- `cr_subfix.lua`: detecta local/stream, hit caché = instantáneo; si no, `mp.utils.subprocess` a `python.exe` con args directos (sin shell/consola), OSD vía `modernx-toast`. Respeta límite 200 locales chunk, marcadores `CUSTOM Desuka`, sección `menu-controls`, validación en `validate_user_opts`.
- Seanime: URL `http://127.0.0.1…`, `ffprobe/ffmpeg`, clave `(infohash/media-title, file_index, track_ids)`, estado `waiting-data` con backoff, `sub-add` en sesión + caché AppData. Orden: primero local, StreamSource después.

## Proveedor (1 sola sub)
Endpoint `https://opencode.ai/inference/openai/v1`, `OPENCODE_API_KEY`. Default `opencode/muse-spark-1.3`; fallbacks `gemini-3.8-flash, gpt-6.2-sol, deepseek-v4.1-flash`; escalado del bloque en disputa a `sonnet/opus`. Caché `(source_key, model, prompt_ver, block_hash)` + resume + backoff 429. Objetivo <$0.10/ep.

## Validación y QA
Por bloque: nº líneas, tags balanceados, `\N`, CPS≤25, `¿?¡!`, no-truncado, sin latino, sin token no-español si testigos traducen. Fallo → 1 reintento → si persiste, originales. Golden: sus diffs (~200 líneas) + capturas como few-shots. Métricas: `% intacta/fix bueno/regresión`, violaciones es-ES, coste Spark vs Sol/Flash.
