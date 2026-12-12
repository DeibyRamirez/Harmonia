import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type {
  McpRuntimeInfo,
  McpServer,
  McpTool,
  McpTransport,
} from "../types";
import { EmptyState, ErrorBanner, Spinner } from "../ui";
import { Icon } from "../icons";

interface ServerDraft {
  name: string;
  transport: McpTransport;
  command: string;
  args: string;
  url: string;
  env: string;
  headers: string;
  enabled: boolean;
  auto_start: boolean;
  timeout: number;
}

const EMPTY_DRAFT: ServerDraft = {
  name: "",
  transport: "stdio",
  command: "npx",
  args: "",
  url: "",
  env: "{}",
  headers: "{}",
  enabled: true,
  auto_start: true,
  timeout: 30,
};

const TRANSPORTS: Array<{ value: McpTransport; label: string; hint: string }> = [
  {
    value: "stdio",
    label: "stdio · proceso local",
    hint: "Comando local (npx, python, node...). Requiere Node si usas npx.",
  },
  {
    value: "http",
    label: "Streamable HTTP · remoto",
    hint: "URL MCP moderna (POST JSON-RPC). Recomendado para servidores remotos.",
  },
  {
    value: "sse",
    label: "SSE legado · remoto",
    hint: "Servidores antiguos con event-stream + endpoint de mensajes.",
  },
];

function draftFrom(server: McpServer): ServerDraft {
  return {
    name: server.name,
    transport: server.transport,
    command: server.command,
    args: server.args.join("\n"),
    url: server.url ?? "",
    env: JSON.stringify(server.env, null, 2),
    headers: JSON.stringify(server.headers, null, 2),
    enabled: server.enabled,
    auto_start: server.auto_start,
    timeout: server.timeout,
  };
}

function parseMap(text: string, label: string): Record<string, string> {
  const trimmed = text.trim();
  if (!trimmed) return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new Error(`${label}: JSON inválido`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`${label}: debe ser un objeto JSON`);
  }
  const result: Record<string, string> = {};
  for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
    if (value !== null && value !== undefined) result[key] = String(value);
  }
  return result;
}

function toolKey(tool: McpTool): string {
  return tool.full_name || `${tool.server}.${tool.name}`;
}

export function Mcp() {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [tools, setTools] = useState<McpTool[]>([]);
  const [runtime, setRuntime] = useState<McpRuntimeInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<ServerDraft>(EMPTY_DRAFT);
  const [startOnSave, setStartOnSave] = useState(true);

  const [toolServer, setToolServer] = useState("");
  const [openTool, setOpenTool] = useState<string | null>(null);
  const [toolArgs, setToolArgs] = useState<Record<string, string>>({});
  const [toolResults, setToolResults] = useState<Record<string, string>>({});
  const [toolErrors, setToolErrors] = useState<Record<string, string>>({});
  const [testing, setTesting] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = async (spinner = true) => {
    if (spinner) setLoading(true);
    const [serverResult, runtimeResult, toolsResult] = await Promise.allSettled([
      api.mcpServers(),
      api.mcpRuntime(),
      api.mcpTools(),
    ]);
    if (serverResult.status === "fulfilled") setServers(serverResult.value);
    if (runtimeResult.status === "fulfilled") setRuntime(runtimeResult.value);
    if (toolsResult.status === "fulfilled") setTools(toolsResult.value);

    const failed = [serverResult, runtimeResult, toolsResult].find(
      (result) => result.status === "rejected"
    );
    if (failed && failed.status === "rejected") {
      setError(
        failed.reason instanceof Error ? failed.reason.message : String(failed.reason)
      );
    } else {
      setError(null);
    }
    setLoading(false);
  };

  useEffect(() => {
    load();
  }, []);

  const toolServers = useMemo(() => {
    const names = new Set(servers.map((server) => server.name));
    for (const tool of tools) names.add(tool.server);
    return Array.from(names).sort((a, b) => a.localeCompare(b));
  }, [servers, tools]);

  const visibleTools = useMemo(
    () => (toolServer ? tools.filter((tool) => tool.server === toolServer) : tools),
    [tools, toolServer]
  );

  const updateDraft = (patch: Partial<ServerDraft>) => {
    setDraft((current) => ({ ...current, ...patch }));
    setNotice(null);
  };

  const resetForm = () => {
    setDraft(EMPTY_DRAFT);
    setEditing(null);
    setFormOpen(false);
    setStartOnSave(true);
  };

  const startNew = () => {
    setEditing(null);
    setDraft(EMPTY_DRAFT);
    setFormOpen(true);
    setNotice(null);
  };

  const editServer = (server: McpServer) => {
    setEditing(server.name);
    setDraft(draftFrom(server));
    setFormOpen(true);
    setNotice(null);
  };

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft.name.trim()) {
      setError("El servidor necesita un nombre");
      return;
    }
    setBusy("save");
    setError(null);
    setNotice(null);
    try {
      const env = parseMap(draft.env, "Variables de entorno");
      const headers = parseMap(draft.headers, "Cabeceras");
      const body: Record<string, unknown> = {
        name: draft.name.trim(),
        transport: draft.transport,
        command: draft.command.trim(),
        args: draft.args
          .split("\n")
          .map((line) => line.trim())
          .filter(Boolean),
        url: draft.url.trim() || null,
        env,
        headers,
        enabled: draft.enabled,
        auto_start: draft.auto_start,
        timeout: draft.timeout,
      };
      const saved = editing
        ? await api.mcpUpdateServer(editing, body)
        : await api.mcpCreateServer(body);

      let extra = "";
      if (startOnSave && saved.enabled) {
        try {
          const started = await api.mcpStartServer(saved.name);
          extra = started.connected
            ? ` Conectado; ${started.tools_count} tools.`
            : "";
        } catch (startError) {
          extra = ` Guardado, pero no inició: ${
            startError instanceof Error ? startError.message : String(startError)
          }`;
        }
      }
      setNotice(`Servidor «${saved.name}» guardado.${extra}`);
      resetForm();
      await load(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const act = async (name: string, action: "start" | "stop" | "restart") => {
    setBusy(name);
    setError(null);
    setNotice(null);
    try {
      if (action === "start") {
        const result = await api.mcpStartServer(name);
        setNotice(`${result.message} · ${result.tools_count} tools.`);
      } else if (action === "stop") {
        const result = await api.mcpStopServer(name);
        setNotice(result.message);
      } else {
        const result = await api.mcpRestartServer(name);
        setNotice(`${result.message} · ${result.tools_count} tools.`);
      }
      await load(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const remove = async (server: McpServer) => {
    if (!window.confirm(`¿Eliminar el servidor MCP «${server.name}»?`)) return;
    setBusy(server.name);
    setError(null);
    setNotice(null);
    try {
      await api.mcpDeleteServer(server.name);
      if (editing === server.name) resetForm();
      setNotice(`Servidor «${server.name}» eliminado.`);
      await load(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const refreshTools = async () => {
    setRefreshing(true);
    setError(null);
    try {
      await api.mcpDiscover(toolServer || undefined, true);
      await load(false);
      setNotice("Tools actualizadas.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRefreshing(false);
    }
  };

  const runTool = async (tool: McpTool) => {
    const key = toolKey(tool);
    let args: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(toolArgs[key] || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Los argumentos deben ser un objeto JSON");
      }
      args = parsed as Record<string, unknown>;
    } catch (err) {
      setToolErrors((prev) => ({
        ...prev,
        [key]: err instanceof Error ? err.message : String(err),
      }));
      return;
    }
    setTesting(key);
    setToolErrors((prev) => ({ ...prev, [key]: "" }));
    setToolResults((prev) => ({ ...prev, [key]: "" }));
    try {
      const response = await api.mcpCallTool({
        server: tool.server,
        tool: tool.name,
        arguments: args,
      });
      setToolResults((prev) => ({
        ...prev,
        [key]: JSON.stringify(response.result, null, 2),
      }));
      await load(false);
    } catch (err) {
      setToolErrors((prev) => ({
        ...prev,
        [key]: err instanceof Error ? err.message : String(err),
      }));
    } finally {
      setTesting(null);
    }
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>
            <Icon name="server" size={22} /> MCP y conexiones
          </h2>
          <p className="page-sub">
            Conecta servidores MCP locales o remotos. Sus tools se exponen a los
            agentes como capacidades reales; las claves quedan en el backend.
          </p>
        </div>
        <div className="toolbar">
          <button className="btn btn-primary btn-sm" onClick={startNew}>
            <Icon name="plus" size={14} /> Nuevo servidor
          </button>
          <button
            className="btn btn-sm"
            onClick={() => load()}
            disabled={loading}
          >
            {loading ? <Spinner /> : <Icon name="refresh" size={14} />}
            Recargar
          </button>
        </div>
      </header>

      <ErrorBanner error={error} />
      {notice && <div className="notice notice-blue">{notice}</div>}

      <section className="panel mcp-runtime-panel">
        <div className="mcp-runtime">
          <span className={`dot ${runtime?.ready ? "dot-green" : "dot-red"}`} />
          <div className="mcp-runtime-text">
            <strong>Runtime MCP</strong>
            <span className="muted small">
              {runtime
                ? runtime.ready
                  ? `Node ${runtime.node_version ?? ""} · npx disponible`
                  : "Node.js/npx no disponible: los servidores stdio no arrancarán"
                : "Comprobando Node.js/npx..."}
            </span>
          </div>
          <div className="mcp-runtime-paths">
            {runtime?.node && <code title={runtime.node}>{runtime.node}</code>}
            {runtime?.servers_path && (
              <code title={runtime.servers_path}>{runtime.servers_path}</code>
            )}
          </div>
        </div>
        {runtime && !runtime.ready && (
          <div className="notice notice-blue small">
            Para servidores stdio instala Node.js (incluye npx). Los servidores
            HTTP/SSE remotos no necesitan Node.
          </div>
        )}
      </section>

      <div className="mcp-layout">
        <div className="mcp-column">
          <section className="panel">
            <div className="panel-header">
              <h3>
                <Icon name="plug" size={17} /> Servidores
              </h3>
              <span className="chip">{servers.length}</span>
            </div>

            {loading && servers.length === 0 ? (
              <div className="empty">
                <Spinner /> Cargando servidores MCP...
              </div>
            ) : servers.length === 0 ? (
              <EmptyState>
                No hay servidores MCP. Crea uno con <strong>Nuevo servidor</strong>.
              </EmptyState>
            ) : (
              <div className="mcp-server-list">
                {servers.map((server) => (
                  <article
                    key={server.name}
                    className={`mcp-server-card ${server.connected ? "connected" : ""}`}
                  >
                    <div className="mcp-server-head">
                      <div>
                        <strong>{server.name}</strong>
                        <div className="mcp-server-meta">
                          <span
                            className={`chip ${
                              server.connected ? "chip-green" : "chip-gray"
                            }`}
                          >
                            {server.connected ? "conectado" : "detenido"}
                          </span>
                          <span className="chip">{server.transport}</span>
                          {!server.enabled && (
                            <span className="chip chip-red">deshabilitado</span>
                          )}
                          <span className="chip">{server.tools_count} tools</span>
                        </div>
                      </div>
                      <div className="mcp-server-actions">
                        {server.connected ? (
                          <button
                            className="btn btn-sm"
                            onClick={() => act(server.name, "stop")}
                            disabled={busy === server.name}
                            title="Detener servidor"
                          >
                            {busy === server.name ? (
                              <Spinner />
                            ) : (
                              <Icon name="stop" size={13} />
                            )}
                            Detener
                          </button>
                        ) : (
                          <button
                            className="btn btn-primary btn-sm"
                            onClick={() => act(server.name, "start")}
                            disabled={busy === server.name || !server.enabled}
                            title="Iniciar servidor"
                          >
                            {busy === server.name ? (
                              <Spinner />
                            ) : (
                              <Icon name="play" size={13} />
                            )}
                            Iniciar
                          </button>
                        )}
                        <button
                          className="btn btn-sm"
                          onClick={() => act(server.name, "restart")}
                          disabled={busy === server.name || !server.enabled}
                          title="Reiniciar"
                        >
                          <Icon name="refresh" size={13} />
                        </button>
                        <button
                          className="btn btn-sm"
                          onClick={() => editServer(server)}
                          title="Editar"
                        >
                          <Icon name="edit" size={13} />
                        </button>
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => remove(server)}
                          disabled={busy === server.name}
                          title="Eliminar"
                        >
                          <Icon name="trash" size={13} />
                        </button>
                      </div>
                    </div>
                    <code className="mcp-command">
                      {server.transport === "stdio"
                        ? [server.command, ...server.args].join(" ")
                        : server.url}
                    </code>
                    {server.last_error && (
                      <div className="mcp-error">{server.last_error}</div>
                    )}
                  </article>
                ))}
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-header">
              <h3>
                <Icon name={editing ? "edit" : "plus"} size={17} />{" "}
                {editing ? `Editar ${editing}` : "Agregar servidor MCP"}
              </h3>
              <button
                className="btn btn-sm btn-ghost"
                onClick={() => (formOpen ? resetForm() : startNew())}
              >
                {formOpen ? "Cerrar" : "Abrir formulario"}
              </button>
            </div>

            {!formOpen ? (
              <p className="muted small">
                Ejemplos: <code>npx -y @modelcontextprotocol/server-filesystem .</code>,
                un servidor HTTP de Figma/Canva o un MCP propio para Drive.
              </p>
            ) : (
              <form className="mcp-form" onSubmit={save}>
                <div className="mcp-form-grid">
                  <label className="field">
                    <span>Nombre</span>
                    <input
                      value={draft.name}
                      onChange={(e) => updateDraft({ name: e.target.value })}
                      placeholder="drive, figma, filesystem..."
                      disabled={Boolean(editing)}
                      autoFocus
                    />
                  </label>
                  <label className="field">
                    <span>Transporte</span>
                    <select
                      value={draft.transport}
                      onChange={(e) =>
                        updateDraft({ transport: e.target.value as McpTransport })
                      }
                    >
                      {TRANSPORTS.map((transport) => (
                        <option key={transport.value} value={transport.value}>
                          {transport.label}
                        </option>
                      ))}
                    </select>
                  </label>

                  {draft.transport === "stdio" ? (
                    <>
                      <label className="field full">
                        <span>Comando</span>
                        <input
                          value={draft.command}
                          onChange={(e) =>
                            updateDraft({ command: e.target.value })
                          }
                          placeholder="npx"
                        />
                      </label>
                      <label className="field full">
                        <span>Argumentos (uno por línea)</span>
                        <textarea
                          value={draft.args}
                          onChange={(e) => updateDraft({ args: e.target.value })}
                          placeholder={"-y\n@modelcontextprotocol/server-filesystem\nC:\\ruta"}
                          className="mcp-json"
                        />
                      </label>
                    </>
                  ) : (
                    <>
                      <label className="field full">
                        <span>URL del servidor</span>
                        <input
                          value={draft.url}
                          onChange={(e) => updateDraft({ url: e.target.value })}
                          placeholder={
                            draft.transport === "sse"
                              ? "https://.../sse"
                              : "https://.../mcp"
                          }
                        />
                      </label>
                      <label className="field full">
                        <span>Cabeceras (JSON)</span>
                        <textarea
                          value={draft.headers}
                          onChange={(e) =>
                            updateDraft({ headers: e.target.value })
                          }
                          placeholder={'{"Authorization": "Bearer ..."}'}
                          className="mcp-json"
                        />
                      </label>
                    </>
                  )}

                  <label className="field full">
                    <span>Variables de entorno (JSON)</span>
                    <textarea
                      value={draft.env}
                      onChange={(e) => updateDraft({ env: e.target.value })}
                      placeholder={'{"GITHUB_TOKEN": "ghp_..."}'}
                      className="mcp-json"
                    />
                    <small className="muted">
                      Las claves con KEY/TOKEN/SECRET/AUTH se muestran enmascaradas
                      al editar.
                    </small>
                  </label>

                  <label className="field">
                    <span>Timeout (s)</span>
                    <input
                      type="number"
                      min={5}
                      max={300}
                      value={draft.timeout}
                      onChange={(e) =>
                        updateDraft({ timeout: Number(e.target.value) || 30 })
                      }
                    />
                  </label>

                  <div className="mcp-checks">
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={draft.enabled}
                        onChange={(e) =>
                          updateDraft({ enabled: e.target.checked })
                        }
                      />
                      <span>Habilitado</span>
                    </label>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={draft.auto_start}
                        onChange={(e) =>
                          updateDraft({ auto_start: e.target.checked })
                        }
                      />
                      <span>Auto-start con la API</span>
                    </label>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={startOnSave}
                        onChange={(e) => setStartOnSave(e.target.checked)}
                      />
                      <span>Iniciar al guardar</span>
                    </label>
                  </div>
                </div>

                <p className="muted small">
                  {TRANSPORTS.find((t) => t.value === draft.transport)?.hint}
                </p>

                <div className="form-row form-row-end">
                  <button
                    type="button"
                    className="btn"
                    onClick={resetForm}
                    disabled={busy === "save"}
                  >
                    Cancelar
                  </button>
                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={busy === "save"}
                  >
                    {busy === "save" ? <Spinner /> : <Icon name="check" size={15} />}
                    Guardar servidor
                  </button>
                </div>
              </form>
            )}
          </section>
        </div>

        <section className="panel mcp-tools-panel">
          <div className="panel-header">
            <h3>
              <Icon name="sparkles" size={17} /> Tools disponibles
            </h3>
            <div className="toolbar">
              <select
                value={toolServer}
                onChange={(e) => setToolServer(e.target.value)}
                aria-label="Filtrar tools por servidor"
              >
                <option value="">Todos los servidores</option>
                {toolServers.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
              <button
                className="btn btn-sm"
                onClick={refreshTools}
                disabled={refreshing}
              >
                {refreshing ? <Spinner /> : <Icon name="refresh" size={13} />}
                Actualizar
              </button>
            </div>
          </div>

          <p className="muted small">
            {visibleTools.length} tools descubiertas. Expande una para ver su
            esquema y probarla con argumentos JSON.
          </p>

          {visibleTools.length === 0 ? (
            <EmptyState>
              Sin tools. Inicia un servidor o pulsa <strong>Actualizar</strong>.
            </EmptyState>
          ) : (
            <div className="mcp-tool-list">
              {visibleTools.map((tool) => {
                const key = toolKey(tool);
                const open = openTool === key;
                return (
                  <article key={key} className="mcp-tool">
                    <button
                      className="mcp-tool-head"
                      onClick={() => setOpenTool(open ? null : key)}
                      aria-expanded={open}
                    >
                      <span className="mcp-tool-icon">
                        <Icon name="plug" size={14} />
                      </span>
                      <span className="mcp-tool-title">
                        <strong>{tool.name}</strong>
                        <span className="muted small">
                          {tool.server} ·{" "}
                          {tool.description || "sin descripción"}
                        </span>
                      </span>
                      <Icon name="chevron" size={15} />
                    </button>
                    {open && (
                      <div className="mcp-tool-body">
                        <pre className="result-block small mcp-schema">
                          {JSON.stringify(tool.input_schema, null, 2)}
                        </pre>
                        <label className="field">
                          <span>Argumentos JSON</span>
                          <textarea
                            className="mcp-json"
                            value={toolArgs[key] ?? "{}"}
                            onChange={(e) =>
                              setToolArgs((prev) => ({
                                ...prev,
                                [key]: e.target.value,
                              }))
                            }
                            placeholder='{"query": "..."}'
                          />
                        </label>
                        <div className="form-row">
                          <button
                            className="btn btn-primary btn-sm"
                            onClick={() => runTool(tool)}
                            disabled={testing === key}
                          >
                            {testing === key ? (
                              <Spinner />
                            ) : (
                              <Icon name="play" size={13} />
                            )}
                            Probar tool
                          </button>
                          <span className="muted small">
                            Se ejecuta directamente contra el servidor MCP.
                          </span>
                        </div>
                        {toolErrors[key] && (
                          <div className="error-banner">{toolErrors[key]}</div>
                        )}
                        {toolResults[key] && (
                          <pre className="result-block small mcp-result">
                            {toolResults[key]}
                          </pre>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
