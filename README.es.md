# MKV Muxing Batch GUI

[🇬🇧 English](README.md) | 🇪🇸 Español

Aplicación robusta para muxear (fusionar) vídeos con subtítulos, audios, capítulos y adjuntos, con muchas opciones de personalización.

## Novedades de este fork

- Sincronizar inicios de subtítulos: corrige tandas que no empiezan a tiempo, calculando el delay desde una tanda de referencia correcta.
- Guardar nombres de pista de subtítulos frecuentes en un desplegable editable.
- Añadido español latinoamericano como idioma de subtítulos.
- Filtrado de fuentes externas y embedidas, segun uso real en los subtítulos de cada episodio, con diálogo de análisis.
- Corregido `Modify Old Tracks`: ya no normaliza códigos regionales como `es-419` o `es-ES` a Spanish ni reescribe el idioma al tocar otras propiedades (default/forced/nombre); distingue Spanish (LA) y Spanish (Spain) y solo aplica el campo que modificas.
- La tabla inferior de `Modify Old Tracks` (`Information About`) muestra el formato de cada pista (`Format`: AC-3, TrueHD, ASS, PGS, AVC, HEVC…) y los canales en audio (`Channels`: 5.1, 7.1…).
- Nombres de pista favoritos para audio y vídeo (como los de subtítulos): se gestionan en Options → Track Names y salen en desplegables en la pestaña Audio y en la columna Track Name de `Modify Old Tracks`.
- Diálogo de opciones reorganizado en pestañas Presets / General / Track Names.
- Comparador de subtítulos integrado: elige la pista interna por pestaña, compara tandas en un visor web, aplica sustituciones a la cola de muxado y conserva las marcas; incluye comparación libre A/B con fuentes cargadas.
- `File Title` en Mux Setting: conserva, personaliza, usa el nombre del archivo o quita el título tanto en mkvmerge como en mkvpropedit.
- Interfaz bilingüe English / Español seleccionable en Settings → General (por defecto English; el cambio se aplica al reiniciar).
- Mejoras en `Modify Old Tracks`: flechas para reordenar pistas, edición y reordenado de nombres favoritos, columnas Track Name / Track Language y anchos estables.
- Herramientas portables actualizadas a MKVToolNix v104.0 ('Chimera'): mkvmerge, mkvextract y mkvpropedit.
- Avisador de actualizaciones (solo notifica, no descarga): app contra `releases/latest` del fork y MKVToolNix contra su `latest-release.xml` oficial. Botón `Check for updates` en About y opciones en Settings (activar, automático/manual, omitir versión).
- Eliminados ficheros y dependencias sin uso, carpeta portable reorganizada.
- Solo Windows, solo portable.

> [!WARNING]
> Los avisos de bugs y las sugerencias son bienvenidos, pero mi prioridad es añadir o mejorar lo que yo uso o necesito.
> Además, muy vibe-coded, pero muy probado.

[![Github All Releases](https://img.shields.io/github/downloads/AlwaysBorderRadius/mkv-muxing-batch-gui/total.svg?color=4DC71F&label=Downloads&logo=github)](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/latest)

- [MKV Muxing Batch GUI](#mkv-muxing-batch-gui)
  - [✨Vista previa](#vista-previa)
  - [📖Funciones](#funciones)
    - [Opciones de vídeo](#opciones-de-vídeo)
    - [Opciones de subtítulos](#opciones-de-subtítulos)
    - [Opciones de audio](#opciones-de-audio)
    - [Opciones de capítulos](#opciones-de-capítulos)
    - [Opciones de adjuntos](#opciones-de-adjuntos)
    - [Opciones de archivos fuente](#opciones-de-archivos-fuente)
    - [Opciones de muxado](#opciones-de-muxado)
  - [🔔Actualizaciones](#actualizaciones)
  - [📝Notas](#notas)
  - [📁Extensiones soportadas](#extensiones-soportadas)
  - [⬇Descargas](#descargas)
    - [Para usuarios de Linux](#para-usuarios-de-linux)
    - [Usando la versión en Python](#usando-la-versión-en-python)
    - [Actualizando la versión de MKVmerge](#actualizando-la-versión-de-mkvmerge)
  - [🗺Roadmap](#roadmap)
  - [🙏Atribución](#atribución)
  - [🦟Reportar un bug](#reportar-un-bug)
  - [🏷Licencia](#licencia)

## ✨Vista previa

_Una vista previa de la aplicación en acción:_

<https://github.com/yaser01/mkv-muxing-batch-gui/assets/52576632/33f8bf3e-600c-4e0d-8ee2-ca51abdf79dc>

## 📖Funciones

### Opciones de vídeo

- Ver el media info de cada fichero para vigilar las pistas de vídeo
- Reordenar los vídeos arrastrando sus filas en la tabla (también con `Ctrl + Flecha Arriba / Ctrl + Flecha Abajo`)
- Cambiar la duración/FPS por defecto del vídeo [úsalo con cautela]

### Opciones de subtítulos

- Añadir subtítulos nuevos a cada vídeo
- Los nombres de subtítulos **no tienen que coincidir** con los de los vídeos
- Reordenar los subtítulos para que encajen con el vídeo correcto
- Quitar ficheros de la pestaña de subtítulos
- Marcar subtítulos como default/forced
- Ajustar delay, nombre de pista e idioma
- Muxear el subtítulo nuevo en la posición que quieras del vídeo de salida
- Añadir varios subtítulos a cada vídeo con ajustes propios por subtítulo

### Opciones de audio

- Añadir audios nuevos a cada vídeo
- Los nombres de audios **no tienen que coincidir** con los de los vídeos
- Reordenar los audios para que encajen con el vídeo correcto
- Quitar ficheros de la pestaña de audios
- Marcar audios como default/forced
- Ajustar delay, nombre de pista e idioma
- Muxear el audio nuevo en la posición que quieras del vídeo de salida
- Añadir varios audios a cada vídeo con ajustes propios por audio

### Opciones de capítulos

- Añadir capítulos nuevos a cada vídeo
- Los nombres de capítulos **no tienen que coincidir** con los de los vídeos
- Reordenar los capítulos para que encajen con el vídeo correcto
- Quitar ficheros de la pestaña de capítulos

### Opciones de adjuntos

- Añadir adjuntos nuevos a todos los vídeos
- Descartar los adjuntos antiguos de todos los vídeos
- Adjuntar fichero/carpeta por vídeo [modo experto]
- Evitar duplicar adjuntos ya existentes [se omite cualquier adjunto que ya esté en el vídeo fuente]

### Opciones de archivos fuente

- Descartar subtítulos antiguos
- Quedarse solo con subtítulos de ciertos idiomas o IDs de pista
- Descartar audios antiguos
- Quedarse solo con audios de ciertos idiomas o IDs de pista
- Marcar una pista antigua de subtítulo/audio como default/forced
- Modificar pistas existentes **(cada pista por separado)**: nombre, borrar, default, forced e idioma; se puede cambiar su orden con los botones de flecha arriba/abajo de la tabla

### Opciones de muxado

- Sobreescribir ajustes globales cambiando delay, nombre de pista e idioma por fichero de subtítulo/audio
- Guardar un log
- Recordar directorios, idiomas y extensiones por defecto para próximas ejecuciones
- Optimizar el muxado modificando el fichero fuente cuando se pueda. Aparece un aviso cuando esta opción está disponible

## 🔔Actualizaciones

- La app comprueba al arrancar (con retraso, sin bloquear) si hay release nueva en el fork, y MKVToolNix contra su `latest-release.xml` oficial (la herramienta en uso, de sistema o portable). Solo notifica, nunca descarga nada.
- Cuando hay novedad sale un diálogo combinado (app + tools) con `View` y omitir independiente por componente.
- Comprobación manual en About (`Check for updates`) y ajustes en Settings (activar avisos, automático/manual, versión omitida con Clear). Sin red o con fallo, avisa y sigue funcionando.

## 📝Notas

> [!NOTE]
>
>1. Dejar vacía la carpeta destino hace que se sobreescriban los vídeos fuente; aparece un aviso para confirmarlo.
>2. Si activas [hacer default este subtítulo/audio] con un idioma/pista que no existe en el fuente, se ignora.
>3. Si activas [quedarse solo con este idioma/pista] con un idioma/pista que no existe en el fuente, el vídeo de salida quedará solo con ese idioma/pista (aunque toque descartar todo lo demás).
>4. Al usar `Modify Old Tracks` en la pestaña de vídeo, estas opciones quedan **desactivadas/limitadas**: hacer default, quedarse solo con un idioma/pista, muxear en posición concreta.
>5. Al muxear subtítulo/audio en la misma posición para el mismo tipo de pista, se respeta el orden del resto de subtítulos/audios nuevos.
>6. En cada pestaña/diálogo puedes reordenar pistas con `Ctrl + Flecha Arriba / Ctrl + Flecha Abajo`, excepto en: pestaña de adjuntos, de muxado y en `Modificar pistas antiguas` (usa los botones de flecha).

## 📁Extensiones soportadas

|     Tipo    |                                        Extensiones                                       |
|:-----------:|:---------------------------------------------------------------------------------------:|
|    Vídeo    | AVI, MKV, MP4, M4V, MOV, MPEG, TS, OGG, OGM, H264, H265, WEBM, WMV, IVF, M2TS, VOB      |
|  Subtítulo  | ASS, SRT, SSA, SUP, PGS, MKS, VTT, SUB                                                  |
|    Audio    | AAC, AC3, FLAC, EAC3, MKA, M4A, MP3, DTS, DTSMA, THD, WAV, OGG, OPUS                    |
|  Capítulo   | XML                                                                                     |

## ⬇Descargas

La app es portable de Windows 10/11 64-bit (este fork). Puedes descargarla en la [página de releases](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/).

### Para usuarios de Linux

La app desplegada en descargas solo soporta glibc 2.17 y superior.
Antes de arrancarla, instala estas librerías [no siempre hacen falta, la mayoría ya van incluidas]:

```bash
sudo apt-get install -y libpugixml-dev
sudo apt-get install -y libmatroska-dev
sudo apt install libxcb-cursor0
```

### Usando la versión en Python

1. Clona el repositorio: `git clone https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui.git`.
2. Requiere `python >= 3.10` y `PySide6 >= 6.9.2` (ver `pyproject.toml`), solo sistemas x64.
3. Crea y activa un `.venv` con tu Python y ejecuta `pip install -r requirements.txt`.
4. Arranca sin compilar con doble clic en `Run-GUI.bat` (usa `.venv\Scripts\python.exe` si existe) o con `.venv\Scripts\python main.py`.
5. Puedes usar `python3/pip3` en vez de `python/pip` según tu sistema.
6. En Linux, si quieres otra versión de Python distinta de la del sistema, se recomienda `uv`. Si no lo conoces, mira [esto](https://github.com/astral-sh/uv).
7. En Linux, como la app depende de mkvtoolnix, se recomienda instalarlo desde los repositorios de tu distro; la app lo detecta sola.

### Actualizando la versión de MKVmerge

La app detecta mkvtoolnix en este orden: PATH >> ubicación común de instalación (solo Windows, `C:\Program Files\MKVToolNix`) >> portable (`Resources\Tools\[tu sistema]`).

Puedes actualizar a mano la versión portable, pero solo si sabes lo que haces, porque puede obligar a reinstalar:

```bash
# Ve al directorio de instalación de la app, p. ej. en Windows:
"C:\Program Files (x86)\MKV Muxing Batch GUI"
# Entra en Resources\Tools\ [tu sistema] y sustituye mkvmerge.exe y mkvpropedit.exe por la versión nueva
```

> En Linux se recomienda instalar mkvtoolnix desde los repositorios de tu distro; la app lo detecta sola. El aviso de tools te dice qué versión llevas y cuál es la última.

## 🗺Roadmap

Ideas futuras (sin garantías): [ROADMAP.md](ROADMAP.md).
¿Tienes una idea para mejorar? Cuéntala en un issue.

## 🙏Atribución

- La aplicación depende de [MKVToolNix](https://codeberg.org/mbunkus/mkvtoolnix), muchas gracias a ellos.
- Gracias a mis amigos por probar la app y proponer ideas.

## 🦟Reportar un bug

Los bugs se reportan en la [página de issues](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/issues). También se agradecen sugerencias de futuro.

## 🏷Licencia

[![GitHub](https://img.shields.io/github/license/AlwaysBorderRadius/mkv-muxing-batch-gui?style=for-the-badge)](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/blob/main/LICENSE)
