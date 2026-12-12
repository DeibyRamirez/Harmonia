import { useEffect, useState } from "react";
import { api } from "../api";
import type {
  ServiceConnection,
  ServiceConnectionsResponse,
  ServiceTestResponse,
} from "../types";
import { ErrorBanner, Spinner } from "../ui";
import { Icon } from "../icons";

interface Draft {
  base_url: string;
  api_key: string;
  clear_key: boolean;
  enabled: boolean;
  test_path: string;
}

function draftFrom(connection: ServiceConnection): Draft {
  return {
    base_url: connection.base_url,
    api_key: "",
    clear_key: false,
    enabled: connection.enabled,
    test_path: connection.test_path,
  };
}

export function Connections() {
  const [config, setConfig] = useState<ServiceConnectionsResponse | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [testing, setTesting] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, ServiceTestResponse>>({});

  const applyConfig = (next: ServiceConnectionsResponse) => {
    setConfig(next);
    const nextDrafts: Record<string, Draft> = {};
    for (const [service, connection] of Object.entries(next.connections ?? {})) {
      nextDrafts[service] = draftFrom(connection);
    }
    setDrafts(nextDrafts);
  };

  useEffect(() => {
    api
      .serviceConnections()
      .then(applyConfig)
      .catch((err) =>
        setError(err instanceof Error ? err.message : String(err))
      );
  }, []);

  const update = (service: string, patch: Partial<Draft>) => {
    setDrafts((prev) => ({
      ...prev,
      [service]: { ...prev[service], ...patch },
    }));
    setNotice(null);
  };

  const save = async (service: string, alsoTest = false) => {
    const draft = drafts[service];
    if (!draft) return;
    setBusy(service);
    setError(null);
    setNotice(null);
    try {
      const body: Record<string, unknown> = {
        base_url: draft.base_url,
        test_path: draft.test_path,
        enabled: draft.enabled,
        clear_key: draft.clear_key,
      };
      if (draft.api_key.trim()) body.api_key = draft.api_key.trim();
      const next = await api.updateServiceConnection(service, body);
      applyConfig(next);
      setNotice(
        `Conexión «${next.connections[service]?.label ?? service}» guardada.`
      );
      if (alsoTest) {
        setBusy(null);
        await test(service);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const test = async (service: string) => {
    setTesting(service);
    setError(null);
    try {
      const result = await api.testServiceConnection(service);
      setResults((prev) => ({ ...prev, [service]: result }));
      setNotice(
        result.ok
          ? `Conexión con ${config?.connections[service]?.label ?? service} verificada.`
          : `La prueba falló: ${result.error ?? "revisa la configuración"}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setTesting(null);
    }
  };

  const reset = async (service: string) => {
    if (
      !window.confirm(
        `¿Restablecer la conexión «${
          config?.connections[service]?.label ?? service
        }» y borrar su token?`
      )
    ) {
      return;
    }
    setBusy(service);
    setError(null);
    setNotice(null);
    try {
      const next = await api.resetServiceConnection(service);
      applyConfig(next);
      setResults((prev) => {
        const copy = { ...prev };
        delete copy[service];
        return copy;
      });
      setNotice("Conexión restablecida.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const connections = Object.values(config?.connections ?? {});

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>
            <Icon name="plug" size={22} /> Servicios externos
          </h2>
          <p className="page-sub">
            Guarda tokens de Drive, Figma, Canva o cualquier API REST. Las tools
            de integración los usan sin exponerlos al modelo.
          </p>
        </div>
        <span className="chip chip-blue">{connections.length} servicios</span>
      </header>

      <ErrorBanner error={error} />
      {notice && <div className="notice notice-blue">{notice}</div>}

      <section className="panel settings-intro">
        <div className="settings-intro-title">
          <Icon name="shield" size={17} />
          <strong>Tokens y alcance</strong>
        </div>
        <p className="muted small">
          Los tokens se guardan solo en el backend, en{" "}
          <code>data/service_connections.json</code>, y se muestran enmascarados.
          Las tools de integración son de <strong>solo lectura</strong> por ahora
          (Drive, Figma y Canva). OAuth con refresco automático queda pendiente:
          pega un access token válido o una API key.
        </p>
        <p className="muted small">
          Para usar estas conexiones en un agente, añade sus tools al perfil
          `.md` (por ejemplo <code>drive_list_files</code>) y activa{" "}
          <strong>Usar tools del perfil</strong> al ejecutar la tarea.
        </p>
      </section>

      <div className="service-grid">
        {connections.map((connection) => {
          const draft = drafts[connection.id];
          if (!draft) return null;
          const result = results[connection.id];
          const configured =
            connection.api_key_set || !connection.requires_key;
          const status = !connection.enabled
            ? "deshabilitada"
            : configured
              ? "activa"
              : "falta token";
          const statusClass = !connection.enabled
            ? "chip-gray"
            : configured
              ? "chip-green"
              : "chip-red";
          const tokenPlaceholder = connection.api_key_set
            ? `•••••••• (guardado ${connection.api_key_hint ?? ""}; vacío = conservar)`
            : connection.service === "figma"
              ? "Personal Access Token de Figma"
              : connection.service === "custom"
                ? "Bearer token (opcional)"
                : "Access token OAuth2";

          return (
            <article key={connection.id} className="service-card">
              <header className="service-card-head">
                <div>
                  <strong>{connection.label}</strong>
                  <p className="muted small">{connection.description}</p>
                </div>
                <span className={`chip ${statusClass}`}>{status}</span>
              </header>

              <label className="field">
                <span>Base URL</span>
                <input
                  value={draft.base_url}
                  onChange={(e) =>
                    update(connection.id, { base_url: e.target.value })
                  }
                  placeholder="https://api.ejemplo.com/v1"
                />
              </label>

              <label className="field">
                <span>
                  {connection.requires_key ? "Token / API key" : "Token (opcional)"}
                </span>
                <input
                  type="password"
                  value={draft.api_key}
                  onChange={(e) =>
                    update(connection.id, {
                      api_key: e.target.value,
                      clear_key: false,
                    })
                  }
                  placeholder={tokenPlaceholder}
                  autoComplete="new-password"
                />
              </label>

              <details className="service-advanced">
                <summary>Ruta de prueba</summary>
                <label className="field">
                  <span>Endpoint relativo</span>
                  <input
                    value={draft.test_path}
                    onChange={(e) =>
                      update(connection.id, { test_path: e.target.value })
                    }
                    placeholder="/"
                  />
                </label>
                <p className="muted small">
                  Se usa con GET al guardar y probar. Ejemplos:{" "}
                  <code>/about</code>, <code>/me</code>, <code>/users/me</code>.
                </p>
              </details>

              <div className="service-checks">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={draft.enabled}
                    onChange={(e) =>
                      update(connection.id, { enabled: e.target.checked })
                    }
                  />
                  <span>Habilitada</span>
                </label>
                {connection.api_key_set && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={draft.clear_key}
                      onChange={(e) =>
                        update(connection.id, {
                          clear_key: e.target.checked,
                          api_key: "",
                        })
                      }
                    />
                    <span>Borrar token guardado</span>
                  </label>
                )}
              </div>

              <div className="service-actions">
                <button
                  className="btn btn-primary btn-sm"
                  onClick={() => save(connection.id, false)}
                  disabled={busy === connection.id}
                >
                  {busy === connection.id ? <Spinner /> : <Icon name="check" size={14} />}
                  Guardar
                </button>
                <button
                  className="btn btn-sm"
                  onClick={() => save(connection.id, true)}
                  disabled={busy === connection.id || testing === connection.id}
                >
                  {testing === connection.id ? <Spinner /> : <Icon name="play" size={13} />}
                  Guardar y probar
                </button>
                <button
                  className="btn btn-sm btn-ghost"
                  onClick={() => reset(connection.id)}
                  disabled={busy === connection.id}
                >
                  Restablecer
                </button>
              </div>

              <p className="provider-help">{connection.help}</p>

              <div className="chips">
                {connection.tools.map((tool) => (
                  <span key={tool} className="chip">
                    {tool}
                  </span>
                ))}
              </div>

              {result && (
                <div
                  className={`service-test ${result.ok ? "ok" : "error"}`}
                >
                  <div className="service-test-head">
                    <strong>
                      {result.ok ? "Conexión correcta" : "Error de conexión"}
                    </strong>
                    <span className="muted small">
                      {result.status_code ? `HTTP ${result.status_code} · ` : ""}
                      {result.latency_seconds}s
                    </span>
                  </div>
                  {(result.error || result.preview) && (
                    <pre className="result-block small">
                      {result.error || result.preview}
                    </pre>
                  )}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
