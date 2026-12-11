---
description: Congela main+tag, empaqueta y crea/actualiza el draft (siempre draft)
---
Flujo /release (el agente principal lo ejecuta paso a paso, nada es automatico):

0. Auditoria de versiones (fail-fast, aborta si algo difiere):
   `FINAL_VERSION = VERSION + RELEASE_SUFFIX` (`packages/Startup/Version.py`)
   == `pyproject.toml:version` == version del tag previsto `vN`.
   Hoy `RELEASE_SUFFIX = ""`, pero el check es sobre `FINAL_VERSION`, no solo `VERSION`.
   Tags legacy sin `v` no se repiten.
1. Gate de calidad ANTES de tocar `main`: verificacion minima
   (`docs/workflow.md`: `ruff` + smoke + mux manual si toca) OK y `/review`
   sin criticos sobre el diff `main..dev`. Sin esto no hay merge ni draft.
   Nada de `/review` al final: al final solo queda dejar la URL del draft.
2. Precondiciones: rama `dev` limpia de lo que se va a publicar, `README.es.md` ya editado.
   Vale editarlo en la web de GitHub apuntando a rama `dev`, pero al volver en local
   hay que reconciliar: `git pull --ff-only fork dev` + re-correr `ruff` y smoke antes
   del merge (un commit web salta la verificacion local).
   Si el ES del draft se pulio en la web, esa es la version buena. Hacer `git fetch origin`
   y anotar si `upstream-last-reviewed` avanzo (no bloquea, ver `docs/upstream-tracking.md`).
3. Compilado de prueba en `dev` (gate pre-merge, obligatorio salvo docs-only):
   `python setup.py build_exe` con `FINAL_VERSION` ya fijada y probar el `.exe`
   en `build/exe.win-amd64-*/`: arranque smoke sin excepciones + mux manual de
   1-2 episodios cubriendo lo tocado. Si falla, fix en `dev` y repetir.
   `build/` es scratch gitignored; opcional beta privada en `.dist/vN-test/`.
   Sin este gate no hay merge.
4. Merge `dev` -> `main` con mensaje `[vN] merge dev: <resumen>` + cuerpo con los subjects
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
5. Empaquetar el final: reutilizar el `build_exe` ya validado y comprimir el portable en
   `.dist/vN/FULL_NAME` (FULL_NAME = `mkv-muxing-batch-gui-vFINAL_VERSION-win64.zip`;
   incluye `Resources/Tools/<sistema>/` solo si existe en local, como ya hace `setup.py`).
   `build/` es scratch local, `.dist/` es salida versionada; ambos gitignored, nada se commitea.
6. Cuerpo del draft: delega en el subagente `releaser` pasandole en el prompt el LOG
   (`git log --no-merges --grep="^docs sync:" --invert-grep <ultimo-publicado>..vN --oneline`),
   FINAL_VERSION, FULL_NAME y comparativa de versiones (`Version.py` vs `pyproject.toml`).
   Guarda su salida en `.dist/vN-body.md`.
   Relee el ES antes de seguir (ortografia, links, placeholders `TODO-EN` /
   `TODO-EN-INSTRUCTIONS` / `TODO-EN-TABLE`): no pases al paso 7 con texto pendiente de pulir.
7. `gh release create vN --draft --title "vN" -R AlwaysBorderRadius/mkv-muxing-batch-gui -F .dist/vN-body.md .dist/vN/FULL_NAME`
   (`gh` apunta a `origin` por defecto, que aquí es solo lectura: siempre `-R` al `fork`.)
   Si existe draft del MISMO tag: respalda su cuerpo en `.dist/` y actualiza in place
   (`gh release edit -R ...fork` + re-subida del asset homonimo); si el cuerpo fue editado a mano
   en la web, solo regenera el esqueleto fijo (nav de idiomas con anclas,
   `<a id>`, separador `---`, headings `## 🇪🇸 Novedades` / `## 🇬🇧 What's new`
   (wrapper `<details>` solo en EN), bloques `## 📦 Descargas` /
   `## 📦 Downloads` y `## 🔄 Instrucciones para actualizar` /
   `## 🔄 Update instructions`,
   placeholders `TODO-EN` / `TODO-EN-INSTRUCTIONS` / `TODO-EN-TABLE` intactos)
   y conserva las secciones ES editadas; nunca regeneres todo sin orden explicita.
   Draft de OTRO tag: no tocar. Tag ya publicado: abortar. Jamas publicar
   (el publish es clic manual del usuario).
8. Deja la URL del draft para revision humana. Sin mas gates: los gates ya pasaron en los pasos 1 y 3.
