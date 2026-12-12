# Security Policy

## Modelo de seguridad

**Harmonia · Sistema Agentes** es una aplicación **local-first para un único usuario**. La API
se sirve en `127.0.0.1` por defecto y la app de escritorio abre WebView2 contra
ese mismo origen. **No hay autenticación de usuarios ni multiusuario**: el
perímetro de seguridad es la cuenta de Windows del usuario que ejecuta la app.

Si necesitas acceso desde la LAN o Docker:

- No expongas la API directamente a Internet.
- Usa `--host 0.0.0.0` solo en una red de confianza y, preferiblemente, detrás
  de un reverse proxy con TLS y autenticación.
- Revisa `SECURITY.md` y `docs/audit-2026-12-11.md` antes de cambiar el host.

## Datos sensibles

Se guardan **en texto plano** en la carpeta de datos (por diseño, para que puedas
inspeccionarlos y migrarlos):

| Archivo | Contenido |
|---|---|
| `.env` | claves de proveedores LLM |
| `data/llm_config.json` | perfiles y claves de proveedores |
| `data/llm_connections.json` | endpoints/claves por proveedor |
| `data/service_connections.json` | tokens de Drive/Figma/Canva/custom |
| `data/mcp_servers.json` | variables de entorno/headers de MCP |
| `data/chat_memory.db` | conversaciones por agente (SQLite) |
| `data/chats/` | JSON antiguos, solo migración |
| `data/sistema_agentes.db` | ejecuciones, memoria, métricas |

- No subas estos archivos al repositorio. `.gitignore` ya excluye `data/`,
  `.env`, `logs/`, `dist/`, `build/`, `media/` y `outputs/`.
- El ZIP portable se genera **sin** `data/` ni `.env`.
- Rota las claves si alguna vez se filtran.
- En equipos compartidos, protege la carpeta de instalación con permisos de
  Windows y no uses la app con la sesión de otro usuario.

## Ejecución de código y tools

Los agentes pueden ejecutar tools locales con **los privilegios del usuario**:

- `run_command` ejecuta comandos de una allowlist, sin `shell=True`, con
  timeout y workdir limitado. La allowlist incluye `python`, `git`, `pip`,
  `npm`, `docker`, etc.
- `run_python` ejecuta código Python. **No es un sandbox**; la lista de
  patrones bloqueados es una barrera básica, no una garantía.
- `read_file`, `write_file`, `delete_file` están limitados al root configurado,
  pero pueden leer/escribir archivos legítimos del proyecto.
- `http_get`/`http_post` pueden hacer peticiones a URLs arbitrarias (incluido
  `localhost` o redes internas); no hay protección SSRF.
- Los servidores **MCP stdio** ejecutan el comando que configures (por ejemplo
  `npx ...`). Solo instala servidores MCP de confianza.
- Las tools de servicios externos (Drive/Figma/Canva/custom) son de solo
  lectura (`GET`), pero usan el token que configures.

**Riesgo principal: prompt injection.** Un documento, web o respuesta de un
modelo puede intentar convencer al agente de leer claves o ejecutar comandos.
No uses agentes con tools habilitadas sobre contenido no confiable. Para
contenido no confiable, ejecuta la app en una máquina virtual o usa un usuario
de Windows sin acceso a tus secretos.

## Endurecimiento aplicado

- API por defecto en `127.0.0.1` (no `0.0.0.0`).
- CORS limitado al dev server de Vite (`5173`/`4173`); la UI de producción es
  same-origin y no necesita CORS.
- WebSocket rechaza orígenes remotos y valida el `client_id`.
- Los errores 500 no devuelven el detalle interno al cliente (solo al log).
- Allowlist de shell valida también rutas absolutas/relativas.
- Claves enmascaradas en las respuestas de configuración.
- `.gitignore` y ZIP portable sin datos/secretos.

## Reportar una vulnerabilidad

No abras un issue público con claves, capturas de datos privados o pasos que
expongan a otros usuarios. Usa el canal privado del repositorio (GitHub
Security Advisory) o contacta al mantenedor. Incluye versión, sistema
operativo, pasos de reproducción y el impacto esperado.

## Checklist antes de publicar una release

- [ ] `data/`, `.env`, `logs/`, `dist/`, `build/`, `outputs/` no están en el commit.
- [ ] Búsqueda de secretos revisada (`oc_sk_`, `sk-`, `AIza`, `ghp_`, PEM, etc.).
- [ ] `python -m pytest -q` en verde.
- [ ] `frontend`: `npm ci && npm run build` en verde.
- [ ] `.exe`/ZIP generados y probados en una carpeta distinta (portabilidad).
- [ ] Si distribuyes el `.exe`, fírmalo con un certificado de código.
- [ ] Revisa `docs/audit-2026-12-11.md` y actualiza la matriz de riesgos.
