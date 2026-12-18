---
description: Draft temprano con ES, translate, merge+tag, asset y draft final (siempre draft)
---
Flujo /release (el agente principal lo ejecuta paso a paso, nada es automatico):

0. Auditoria de versiones (fail-fast, aborta si algo difiere):
   `FINAL_VERSION = VERSION + RELEASE_SUFFIX` (`packages/Startup/Version.py`)
   == `pyproject.toml:version` == version del tag previsto `vN`.
   Hoy `RELEASE_SUFFIX = ""`, pero el check es sobre `FINAL_VERSION`, no solo `VERSION`.
   Tags legacy sin `v` no se repiten.
1. `dev` listo: bump de version + `ruff` + smoke OK. `README.es.md`/`README.md`
   se actualizan antes del merge (si se edita el README en la web de GitHub
   apuntando a rama `dev`, al volver en local hay que reconciliar:
   `git pull --ff-only fork dev` + re-correr `ruff` y smoke (un commit web
   salta la verificacion local)). El mux manual vale una sola vez: sirve el
   test periodico con el `.bat` si ya cubrio lo tocado.
   Hacer `git fetch origin` y anotar si `upstream-last-reviewed` avanzo
   (no bloquea, ver `docs/upstream-tracking.md`).
2. Draft temprano: delega la mitad española del cuerpo en el subagente `releaser`
   pasandole en el prompt el LOG (`git log --no-merges --grep="^docs sync:" --invert-grep <ultimo-publicado>..HEAD --oneline`),
   FINAL_VERSION, FULL_NAME, comparativa de versiones (`Version.py` vs
   `pyproject.toml`) y cualquier cambio visible que no salga en los commits.
   El subagente devuelve SOLO la mitad ES del body, con decoraciones fijas
   (cabecera, ancla ES, Novedades, instrucciones y Descargas), sin separadores
   finales, sin `<a id="english"></a>`, sin seccion EN ni marcadores EN.
   Guarda su salida en `.dist/vN-body.md` y crea el draft YA, sin asset:
   `gh release create vN --draft --title "vN" -R AlwaysBorderRadius/mkv-muxing-batch-gui -F .dist/vN-body.md`
   (`gh` apunta a `origin` por defecto, que aquí es solo lectura: siempre `-R` al `fork`.)
   No existe archivo `notes`: `.dist/vN-body.md` es el unico artefacto local
   de notas y su ES inicial es el body del draft.
3. El usuario retoca el ES directamente en la web del draft (ese ES es la
   fuente unica definitiva). Cuando confirme que esta a su gusto, `/translate`
   descarga el ES del draft (`gh release view vN --json body`), refresca
   `.dist/vN-body.md` si el local difiere, y añade el espejo EN 1:1
   (separadores + `<a id="english"></a>` + What's new / Update instructions /
   Downloads) actualizando el draft in place
   (`gh release edit vN --notes-file .dist/vN-body.md -R ...fork`). `/translate`
   genera tambien `README.md` desde `README.es.md` antes del merge.
4. Gate pre-merge (obligatorio salvo docs-only): `/review` sin criticos sobre el diff
   `main..dev` + compilado de prueba en `dev` (`python setup.py build_exe` con
   `FINAL_VERSION` ya fijada + arranque smoke del `.exe` en `build/exe.win-amd64-*/`
   sin excepciones). El mux manual ya conto en el paso 1, no se repite en el `.exe`.
   Si falla, fix en `dev` y repetir. `build/` es scratch gitignored.
   Sin este gate no hay merge. Nada de `/review` al final.
5. Merge `dev` -> `main` con mensaje `[vN] merge dev: <resumen>` + cuerpo con los subjects
   de `git log --no-merges main..dev`. Solo cuando el usuario lo ordene.
   Tag anotado `vN` sobre ese mismo commit (version y tag siempre juntos).
   Post-merge obligatorio (el commit de merge dejaria a `dev` 1 behind por diseno):
   `checkout dev` -> `merge main` (fast-forward, sin commits nuevos) -> `git push fork dev main vN`.
   Resultado: `dev` == `main` y el tag queda contenido en ambas.
   Remotos: `git remote -v` de referencia (`origin` = Khaoklong51 solo lectura,
   `fork` = AlwaysBorderRadius trabajo; en un clon tipico de fork `origin` seria el fork,
   aqui no). Nunca push a `origin`. Nunca commit directo a `main`.
   Excepcion docs-only (solo con orden explicita del usuario): si solo hay que
   publicar docs (`*.md`, sin codigo ni version), merge `dev` -> `main` con mensaje
   `docs sync: <resumen> (sin version ni release)`, SIN tag, + sync de vuelta a `dev`.
   Esos commits se excluyen del LOG del proximo draft con
   `git log --no-merges --grep="^docs sync:" --invert-grep <base>..vN --oneline`.
6. Empaquetar el final: reutilizar el `build_exe` ya validado y comprimir el portable en
   `.dist/vN/FULL_NAME` (FULL_NAME = `mkv-muxing-batch-gui-vFINAL_VERSION-win64.zip`;
   incluye `Resources/Tools/<sistema>/` solo si existe en local, como ya hace `setup.py`).
   `build/` es scratch local, `.dist/` es salida versionada; ambos gitignored, nada se commitea.
7. Subir el asset al draft existente (`gh release upload vN .dist/vN/FULL_NAME --clobber
   -R AlwaysBorderRadius/mkv-muxing-batch-gui`) y dejar la URL para revision humana.
   El draft ya trae el cuerpo final (ES + EN) desde el paso 3; solo refrescarlo
   si algo cambio desde entonces. Tag publicado = abortar. Jamas publicar
   (el publish es clic manual del usuario).
