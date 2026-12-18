# Workflow plan → build → review

1. **Plan**: solo diseño, sin tocar código.
2. **Build**: implementación en una rama/sesión por tarea coherente.
3. **Review**: verificación obligatoria + `/review` (delega en el subagente
   `reviewer`: sesión hija, contexto fresco, read-only; reporta por severidad
   con archivo y línea).

## Verificación mínima en este repo

- `ruff` limpio (`ruff.toml`, `line-length = 90`):
  `.venv\Scripts\python -m ruff check .`
- Arranque smoke sin compilar: doble clic en `Run-GUI.bat` (raíz, usa
  `.venv\Scripts\python.exe` si existe, si no `python`) o en terminal
  `.venv\Scripts\python main.py`. Sin excepciones en log.
- Prueba manual de mux con 1-2 episodios cuando toque `JobQueueTable`,
  `FontAnalysis` o `SubtitleStartTimeSync`.

## Gate pre-publicación (compilado de prueba)

Antes de publicar una versión nueva, la versión se prueba compilada,
no solo con `python main.py`:

- En `dev`, con la versión ya fijada (`FINAL_VERSION`):
  `python setup.py build_exe`.
- Probar el `.exe` compilado en `build/exe.win-amd64-*/`:
  arranque smoke sin excepciones en log. El mux manual vale una sola vez:
  sirve el test periódico con el `.bat` en `dev` si ya cubrió lo tocado
  (`JobQueueTable`, `FontAnalysis` / `FontsAnalysisDialog`,
  `SubtitleStartTimeSync` / `SubtitleStartReviewDialog`), no se repite
  en el `.exe`. Si el build tocó arranque o rutas,
  verificar el orden PATH → Program Files →
  `Resources/Tools/<sistema>/`.
- `build/` es scratch local (gitignored), nada se commitea. Opcional beta
  privada: zip de prueba en `.dist/vN-test/` a mano, sin tag/draft/merge.
- Sin este gate superado no hay merge a `main`.

## Git

- `main` = solo estable. `dev` = trabajo diario (puede romper).
- Tras cada build verificado (verificación OK + review sin críticos):
  `commit + push` a `dev` automáticamente, sin pedir permiso.
  Remotos de referencia (`git remote -v`): `origin` = Khaoklong51 solo lectura,
  `fork` = AlwaysBorderRadius trabajo. Ojo: en un clon típico de fork `origin`
  sería el fork; aquí no. Push siempre a `fork`, nunca a `origin`.
- A `main` SOLO por merge cuando el usuario lo diga explícito. Nunca commit
  directo a `main`.
- Merge a `main` con versión en el mensaje: `[vN] merge dev: <resumen>`
  + cuerpo con los subjects de `git log --no-merges main..dev`.
- Tag anotado sobre ese mismo commit (`git tag -a vN -m "vN: <resumen>"` +
  `git push fork dev main vN`). Versión y tag suben siempre juntos: cada merge a
  `main` es candidato a release; la release pública se declara aparte, sin
  renumerar. Tags legacy sin `v` (`1.0.4`) no se repiten: siempre `vN`.
- Post-merge obligatorio (el commit de merge dejaría a `dev` 1 behind por
  diseño): `checkout dev` → `merge main` (fast-forward, sin commits nuevos)
  → `git push fork dev`. Resultado: `dev` == `main` y el tag queda contenido
  en ambas.
- Excepción docs-only (solo con orden explícita del usuario): si solo hay
  que publicar docs (`*.md`, sin código ni versión), merge `dev` → `main`
  con mensaje `docs sync: <resumen> (sin version ni release)`, SIN tag,
  SIN compilado y sin gate de compilado, + sync de vuelta a `dev`.
  Esos commits se excluyen del LOG del próximo draft
  con `--grep="^docs sync:" --invert-grep`.
- Rollback: en `dev`, `reset --hard` al commit bueno; en `main`, `revert`
  del merge (`reset` al tag con `--force` solo en emergencia).

## Versión (fuente única)

- Manda `FINAL_VERSION = VERSION + RELEASE_SUFFIX`
  (`packages/Startup/Version.py`); `setup.py` tira de ahí.
  `pyproject.toml:version` es espejo y debe coincidir con `FINAL_VERSION`.
- Se audita en el paso 0 de `/release` (fail-fast, aborta si difiere):
  `FINAL_VERSION` == `pyproject.toml` == versión del tag previsto (`vN`).
- Artefactos usan `FINAL_VERSION`: `mkv-muxing-batch-gui-vFINAL_VERSION-win64.zip`.

## Upstream (un solo upstream, sin merge-base)

- `origin` (Khaoklong51) = solo lectura. `fork` (AlwaysBorderRadius) =
  trabajo (`dev` / `main` + tags). Sin merge-base con `origin/main`
  (historial purgado): el ahead/behind de GitHub no es significativo.
- Nunca PRs ni merges contra `origin`: solo merges locales directos
  de `dev` a `main`.
- Tracking por rango en `docs/upstream-tracking.md`
  (`upstream-fork-point`, `upstream-last-reviewed`). El tag
  `upstream-last-reviewed` es un puntero móvil (no convencional, se mantiene
  por historia existente): moverlo reescribe el tag en `fork`, avisar si
  alguien ya lo fetcheó (`git fetch fork --tags --force` para recuperarse).
  Flujo ejecutable:

```powershell
git fetch origin
git fetch fork --tags
git log --oneline upstream-last-reviewed..origin/main   # pendiente real
# ... revisar, portar lo útil adaptado (nunca cherry-pick: los hashes
# locales cambiaron con la purga y JobQueueTable/GetJsonForMkvmergeJob
# divergieron) ...
git tag -f -a upstream-last-reviewed -m "2026-10-01 ab065e5: <asunto>" <nuevo-SHA>
git push fork upstream-last-reviewed --force
# ... y añadir las filas correspondientes a la tabla en el mismo commit
```

- Formato del mensaje del tag: `YYYY-MM-DD <SHA> <asunto>` (ejemplo arriba).
- Pre-release: no bloquea por upstream pendiente, pero exige `fetch` +
  anotar en el draft si `last-reviewed` avanzó en ese ciclo.

## Releases (draft-first, publish manual)

- `/release` crea en `dev` el draft temprano con la mitad española del body
  (generada directamente en `.dist/vN-body.md`: cabecera, ancla ES, Novedades,
  instrucciones y Descargas, sin sección EN ni marcadores pendientes; sin
  archivo `notes` aparte) y sin asset → el usuario retoca el ES en la web del
  draft (ese ES es la fuente única) → `/translate` descarga el ES del draft,
  refresca `.dist/vN-body.md` si difiere y añade el espejo EN 1:1 desplegado
  (separadores + `<a id="english"></a>` + What's new / Update instructions /
  Downloads), actualizando el draft in place; también regenera `README.md`
  desde `README.es.md` (si se edita el README en la web apuntando a `dev`, al
  volver en local reconciliar con `git pull --ff-only fork dev` + re-correr
  `ruff` y smoke antes del merge) → gate pre-merge en `dev` (`setup.py build_exe`
  + smoke del `.exe`; el mux manual vale una sola vez, sirve el test periódico
  con el `.bat`; sin esto no hay merge) → merge `[vN]` + tag lockstep (gate de
  `/review` ya pasado antes del merge, no después) → `/release` sube el asset
  al draft existente (`--draft` siempre; tag publicado = abortar). Cuerpos
  editados a mano en la web se preservan: el refresco de esqueleto nunca pisa
  ediciones manuales; regenerar todo exige orden explícita. El ES del draft es
  la fuente única de las notas y el EN es su espejo 1:1 desplegado (sin
  `<details>`); plantilla con emojis e instrucciones fijas en
  `.opencode/agents/releaser.md`.
- Publish manual en la web. Beta privada = ficheros de `.dist/` a mano,
  sin tag/draft/merge.
- `README.es.md` = fuente, `README.md` = espejo EN vía `/translate`.
  Ambos apuntan ya a `fork` (badge, releases, clone, issues, licencia).
  Si cambia el ES, regenerar el EN con `/translate`, no editarlo a mano.
- Artefactos: `mkv-muxing-batch-gui-vFINAL_VERSION-win64.zip` (portable; incluye
  `Resources/Tools/<sistema>/` solo si existe en local, como ya hace
  `setup.py`). Salida en `.dist/vN/` (gitignored). `build/` sigue como
  scratch local de cx-Freeze (gitignored).

## Docs y skills

- Al cambiar estructura/stack/workflow: actualizar `AGENTS.md` y `docs/`
  (`workflow.md`, `diagnostic-kit.md`,
  `upstream-tracking.md`, `backlog.md` según toque) + `ROADMAP.md` en raíz.
- Patrón repetido 3 veces → extraer a skill/comando.
- `TODO.txt` fue absorbido por `ROADMAP.md` (raíz) y eliminado; no recrearlo.
  La doble fuente (`TODO.txt` + `ROADMAP.md` + `diagnostic-kit.md`) queda
  resuelta: las ideas están en `ROADMAP.md`, las recetas en
  `docs/diagnostic-kit.md`.
- `docs/backlog.md` = aparcado/descartado, no es plan de trabajo.
- `test*.*` en `.gitignore` es intencionalmente amplio (legado sin tests);
  si se añaden tests, acotar el patrón en ese mismo commit.
