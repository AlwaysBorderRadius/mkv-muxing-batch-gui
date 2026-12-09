# Backlog

Cosas descartadas o aparcadas por ahora. No es un plan de trabajo:
lo que entra en un build sale de aquí a un commit en `dev`.

## Infra

### Desvincular el fork (pendiente, sin prisa)

El banner "X commits ahead / Y behind" contra `origin` (Khaoklong51)
nunca volverá a tener sentido: la purga de binarios dejó las historias
inconexas (sin merge-base). Opciones:

1. **Dejarlo estar (actual):** ignorar el banner. No se hacen PRs ni
   merges contra `origin` nunca. El tracking real es
   `git fetch origin && git log --oneline upstream-last-reviewed..origin/main`.
2. **Desvincular el fork:** repo Settings → "Detach fork" (o pedir a
   support). El repo pasa a standalone, el banner desaparece para siempre.
   Después: `git remote remove origin` en local. Se pierde la etiqueta
   "forked from". Los tags `upstream-fork-point` /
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

## Límites conocidos (tras `b1f009b`)

La fila `.mks` nace del subtítulo huérfano más largo: si hay más filas
de vídeo que de subtítulos no hay `.mks` extra; si hay más subtítulos
que vídeos, las filas extra son `.mks` automáticos. No hay UI para crear
un `.mks` a mano ni para elegir qué subtítulo lo nombra (siempre el del
grupo 0). El diálogo de Fonts Analysis muestra "Episode N (no video)"
para esas filas.
