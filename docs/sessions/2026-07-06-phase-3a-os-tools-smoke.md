# Session handoff — Phase 3a follow-up: OS tools alcance + smoke live

## Date / Date range
2026-07-06 (8ª sesión — PC Hub).

## Phase / sub-phase
Roadmap **Phase 3a — OS control**: cierre real. 3a se marcó ✅ en mayo solo
con tests unitarios; esta sesión definió el alcance con el dueño y validó
las tools en vivo (directo + e2e por el gateway de producción).

## Goal of this session
Discutir alcance de las OS tools (workspace, apps lanzables, gates de
confirmación, Docker) y hacer el smoke test live que nunca se hizo.

## What was done
- **Investigación OpenClaw** (petición de Javier): cómo logra "control total
  del PC". Verificado contra el repo oficial (github.com/openclaw/openclaw):
  las tools corren en el host con acceso completo por defecto en la sesión
  principal (Docker sandbox opt-in) y confirmaciones opcionales (costo:
  CVE-2026-25253, RCE de un click, CVSS 8.8). El control de escritorio
  pixel-level NO es core: es skill comunitaria de directorios tipo ClawHub
  (pyautogui + screenshots + OpenCV). Conclusión: NO copiamos la postura del
  shell; SÍ registramos la idea `desktop_use` (ver→actuar nativo, análogo a
  BrowserOS) como **3a.1 FUTURE** — en Wayland/Hyprland sería `grim` +
  `ydotool`/`wtype` + `hyprctl`. Tareas pesadas siguen en `coding_agent`.
  **Aviso del dueño (post-sesión):** los sitios "directorio de skills" de
  OpenClaw son no-oficiales y con reportes de ciberataques — la
  investigación inicial tocó uno (openclawdir.com); los hallazgos quedaron
  re-verificados contra el repo oficial y así anotados en el roadmap.
  Regla para el futuro: fuentes oficiales primero, jamás código de
  directorios comunitarios.
- **Workspace fuera del repo**: default de `settings.workspace` →
  `~/JarvisWorkspace` (era `<repo>/workspace`); contenido migrado y el dir
  del repo eliminado. *Futuro (petición del dueño):* el nombre/ubicación debe
  ser elegible por el usuario, no "Jarvis" hardcodeado (anotado en roadmap).
- **`app_launch` configurable por host**: nuevo `JARVIS_APP_COMMANDS` (JSON
  alias→argv) en config, cableado como `extra_map` en cli.py y tui/app.py.
  El mapa hardcodeado era Debian/GNOME (`x-terminal-emulator`,
  `gnome-calculator`, `gedit` — ninguno existe en este Arch/Hyprland).
  `.env` del Hub: `terminal→kitty`, `files→thunar`. Default de
  `allowed_apps`: `terminal,files` (fuera `browser` — sin mapping a
  propósito, la web va por BrowserOS; fuera alias rotos).
  Parse tolerante: JSON malo degrada a {} con warning (el servicio 24/7 no
  se cae por una línea mala de .env).
- **Consentimiento por sesión** (`tools/session_consent.py`,
  `SessionConsentCache`): el primer "sí" a una tool `confirm` se recuerda
  por el resto de la sesión (conexión WS en gateway / run del TUI / run del
  CLI); las `dangerous` re-preguntan siempre; un "no" no se cachea. Cableado
  en gateway/api.py (cache por conexión), tui/app.py y cli.py. Protocolo WS
  documentado en el docstring de api.py. UX pedida por el dueño: un popup
  por sesión, no por llamada.
- **`code_run` aparcado** (decisión del dueño): Docker daemon sigue off;
  la tool falla con error claro y accionable ("sudo systemctl start docker").
- **Tests +14**: parsed_app_commands (7: válido, normalización, malformado
  degrada, entradas malas se saltan), SessionConsentCache (5: cachea sí,
  no cachea no, dangerous re-pregunta, por-tool, por-sesión), WS e2e (2:
  confirm recordado en la conexión / dangerous re-pregunta). Core **846**.

## Decisions taken in this session
1. **Workspace en `~/JarvisWorkspace`** — datos del dueño fuera del repo de
   código (espíritu D10). Rename configurable queda para 6.5/futuro.
2. **Mapa de apps por env, no por código** — el default del repo queda
   genérico; cada host define lo suyo en `.env` (portabilidad 6.5).
3. **Consent por sesión solo para `confirm`** — `dangerous` (borrar, gastar,
   enviar) mantiene confirmación por llamada (regla 2 de CLAUDE.md intacta).
4. **No adoptar el modelo OpenClaw de shell abierto** — evidencia: su CVE.
   La fluidez se recupera con el consent-por-sesión, no quitando gates.
5. **Docker/`code_run` diferido** — se activa solo cuando haya demanda real
   de demos sandboxed.

## What is NOT done (carry-over)
- **Re-test desde el iPhone** (Javier, pendiente de 4.2.1/4.2.2): voz EN/ES
  con y sin pin, PTT nuevo, multi-oración, indicador de tools, mic en
  standalone. Ahora también: probar un turno con `shell_run`/`file_write`
  desde la PWA y ver el confirm una-sola-vez por sesión.
- **3a.1 `desktop_use`** — FUTURE, solo registrado.
- La PWA no distingue visualmente que un confirm "se recordará por esta
  sesión" — texto/copy pendiente si molesta en la práctica.
- Backlog previo sin cambios: cancel de turno por WS, KI-36 (eco), KI-40,
  KI-41 (bind al boot), wake-word cp312, rama remota `hub-2026-07-03`,
  4.2.3 (screenshots browser→PWA), 4.2.4 (icono mic).

## Risks / surprises
- **El gateway escucha SOLO en la IP de Tailscale** (`JARVIS_HOST=<tailscale-ip>`,
  .env) — smoke contra 127.0.0.1 falla con ConnectError. Recordarlo para
  futuros e2e (y es la causa de KI-41 al boot).
- El default viejo de `allowed_apps` incluía `browser` sin mapping y alias
  Debian inexistentes en Arch: `app_launch` NUNCA pudo funcionar en este
  host hasta hoy — confirma el valor de smoke-testear lo "done".
- `shell_run` sigue sin contención real (solo cwd + blocklist + confirm);
  contención Docker es fase futura, documentado en el código.

## Tests / validation status
- Unit: core **846 passed, 4 skipped** (+14). Ruff + ruff-format + mypy
  (archivos tocados) en verde.
- **Smoke directo (dispatcher, efectos reales):** 7/7 — write→read en
  `~/JarvisWorkspace`, traversal denegado, `ls` por shell, `sudo rm -rf /`
  bloqueado, kitty abierto en el escritorio, app no permitida denegada,
  `code_run` error claro sin Docker.
- **E2E gateway de producción** (pair → WS, frases naturales): "Guarda una
  nota…" → confirm `file_write` → archivo real escrito; "Ejecuta ls…" →
  confirm `shell_run` → listado correcto; segundo `ls` → **cero confirms**
  (cache de sesión live). Dispositivo smoke revocado; archivos limpiados.

## How to retake
1. Javier: re-test iPhone (lista arriba) — incluye probar el confirm
   una-vez-por-sesión desde la PWA.
2. Decidir siguiente fase: **5.0 Router v2** (KI-28, dolor #1) vs **4.2.3
   screenshots browser→PWA**.
3. Pendientes chicos disponibles: 4.2.4 icono mic, prewarm de BrowserOS.

## Token / time budget used
~1h30 activos (M). Sesión de Hub.

---
Handoff anterior: `docs/sessions/2026-07-05-phase-4.2.1-voice-polish.md`.
