# Ideas y anotaciones futuras

Pila de cosas que no entran en el build actual pero no se quieren perder.

## Infra

### Desvincular el fork (pendiente, sin prisa)

El banner "X commits ahead / Y behind" contra `origin` (Khaoklong51)
nunca volverá a tener sentido: la purga de binarios dejó las historias
inconexas (sin merge-base). Opciones:

1. **Dejarlo estar (actual):** ignorar el banner. Los PRs usan `fork/main`
   como base. El tracking real es
   `git fetch origin && git log --oneline upstream-last-reviewed..origin/main`.
2. **Desvincular el fork:** repo Settings → "Detach fork" (o pedir a
   support). El repo pasa a standalone, el banner desaparece para siempre.
   Después: `git remote remove origin` en local. Se pierde la etiqueta
   "forked from" y el PR upstream con un clic (ya inviable con historias
   inconexas; sería por patch). Los tags `upstream-fork-point` /
   `upstream-last-reviewed` siguen funcionando igual.

Decisión: esperar hasta que el banner moleste de verdad.

## Features

### Jobs sin vídeo (`has_video`, backport pendiente de `d857ea2`)

**Para qué sirve:** muxear solo audio/subtítulos/adjuntos sin ningún
vídeo fuente, generando un `.mks`. Casos reales: empaquetar un pack de
fuentes + subtítulos sincronizados, generar un `.mks` de doblaje para
adjuntar después, salidas audio-only.

**Cómo lo resuelve upstream:** las filas del queue sin vídeo toman el
nombre del subtítulo como plantilla de salida (`output_N.mkv` si ni eso
hay) y `video_name_absolute = ""` para que nada lo confunda con un
fichero fuente real.

**Qué tocaría en nuestro código:**

1. `JobQueueTable.set_row_value_name` / `setup_queue`: filas sin vídeo
   con plantilla de nombre + `has_video = False`.
2. `StartMuxingWorker`: saltar CRC/espacio/mkvpropedit si no hay vídeo.
3. `GetJsonForMkvmergeJob`: `json_info` vacío sin fuente,
   `setup_input_video_command` vacío, `setup_output_video_command` sin
   overwrite.
4. **Choques con nuestro código:** `extract_embedded_assets(video)` y
   `apply_subtitle_start_time_sync` asumen vídeo por fila → guardar con
   `if has_video` en ambos y en el worker del diálogo de análisis.
   Columna "Size Before" y `MuxSetting.file_size` asumen fuente en disco.
5. Riesgo UX: filas "fantasma" si el usuario no entiende por qué hay un
   job sin vídeo.

Hacer en un build propio con pruebas manuales, no mezclado con otra cosa.

## Mejoras de rendimiento (próximo build)

1. `setup_queue` llama a `extract_embedded_assets` (N×`mkvmerge -J` +
   N×`mkvextract` síncronos) en el hilo de UI → mover a worker con
   progreso o cachear por sesión + timeout visible.
2. Cachés sin cota en `FontAnalysis` (`_family_cache`,
   `_identity_cache`, `_subtitle_usage_cache`, `_stat_cache`,
   `_embedded_assets_cache`) → `lru_cache` o limpieza al cambiar de
   carpeta/preset.
3. Verificar `WarningDialog(parent=None)` del hotfix de extracción no
   deja ventana huérfana detrás del diálogo principal en todos los SO.
