import { useEffect, useState } from "react";
import { api } from "../api";
import type { LlmConfigResponse, LlmProfile, LlmProviderPreset } from "../types";
import { Avatar, ErrorBanner, Spinner } from "../ui";
import { Icon } from "../icons";
import { getProfileName, saveProfileName } from "../profile";

const SLOTS = [
  {
    key: "fast",
    label: "Rápido · fast",
    desc: "Clasificación, extracción, chats simples y tareas de bajo coste.",
  },
  {
    key: "reasoning",
    label: "Razonamiento · reasoning",
    desc: "Análisis, planificación, redacción y decisiones complejas.",
  },
  {
    key: "code",
    label: "Código · code",
    desc: "Generación, revisión y refactor de código.",
  },
] as const;

interface Draft {
  provider: string;
  model: string;
  base_url: string;
  api_key: string;
  clear_key: boolean;
  temperature: number;
  max_tokens: number;
  timeout: number;
}

interface TestResult {
  ok: boolean;
  message: string;
}

interface ConnectionDraft {
  base_url: string;
  api_key: string;
  clear_key: boolean;
  image_endpoint: string;
  video_endpoint: string;
}

function draftFromProfile(profile: LlmProfile): Draft {
  return {
    provider: profile.provider,
    model: profile.model,
    base_url: profile.base_url,
    api_key: "",
    clear_key: false,
    temperature: profile.temperature,
    max_tokens: profile.max_tokens,
    timeout: profile.timeout,
  };
}

export function Settings() {
  const [config, setConfig] = useState<LlmConfigResponse | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [connectionDrafts, setConnectionDrafts] = useState<
    Record<string, ConnectionDraft>
  >({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, TestResult>>({});
  const [displayName, setDisplayName] = useState(getProfileName);

  const applyConfig = (next: LlmConfigResponse) => {
    setConfig(next);
    const nextDrafts: Record<string, Draft> = {};
    for (const slot of SLOTS) {
      const profile = next.profiles[slot.key];
      if (profile) nextDrafts[slot.key] = draftFromProfile(profile);
    }
    setDrafts(nextDrafts);

    const nextConnections: Record<string, ConnectionDraft> = {};
    for (const [provider, connection] of Object.entries(next.connections ?? {})) {
      nextConnections[provider] = {
        base_url: connection.base_url,
        api_key: "",
        clear_key: false,
        image_endpoint: connection.image_endpoint ?? "",
        video_endpoint: connection.video_endpoint ?? "",
      };
    }
    setConnectionDrafts(nextConnections);
  };

  useEffect(() => {
    api
      .llmConfig()
      .then(applyConfig)
      .catch((err) =>
        setError(err instanceof Error ? err.message : String(err))
      );
  }, []);

  const update = (slot: string, patch: Partial<Draft>) => {
    setDrafts((prev) => ({ ...prev, [slot]: { ...prev[slot], ...patch } }));
    setNotice(null);
  };

  const updateConnection = (provider: string, patch: Partial<ConnectionDraft>) => {
    setConnectionDrafts((prev) => ({
      ...prev,
      [provider]: { ...prev[provider], ...patch },
    }));
    setNotice(null);
  };

  const saveConnection = async (provider: string) => {
    const draft = connectionDrafts[provider];
    if (!draft) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const body: Record<string, unknown> = {
        base_url: draft.base_url,
        clear_key: draft.clear_key,
        image_endpoint: draft.image_endpoint,
        video_endpoint: draft.video_endpoint,
      };
      if (draft.api_key.trim()) body.api_key = draft.api_key.trim();
      const next = await api.updateLlmConfig({
        connections: { [provider]: body },
      });
      setConfig(next);
      setConnectionDrafts((prev) => ({
        ...prev,
        [provider]: {
          base_url: next.connections?.[provider]?.base_url ?? draft.base_url,
          api_key: "",
          clear_key: false,
          image_endpoint:
            next.connections?.[provider]?.image_endpoint ??
            draft.image_endpoint,
          video_endpoint:
            next.connections?.[provider]?.video_endpoint ??
            draft.video_endpoint,
        },
      }));
      window.dispatchEvent(new Event("llm:changed"));
      setNotice(
        `Conexión de ${next.connections?.[provider]?.label ?? provider} guardada.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const providerPreset = (id: string): LlmProviderPreset | undefined =>
    config?.providers.find((p) => p.id === id);

  const changeProvider = (slot: string, provider: string) => {
    const preset = providerPreset(provider);
    const current = drafts[slot];
    update(slot, {
      provider,
      base_url: preset?.base_url ?? "",
      model: preset?.models[0] ?? current?.model ?? "",
      api_key: "",
      clear_key: false,
    });
    setResults((prev) => {
      const next = { ...prev };
      delete next[slot];
      return next;
    });
  };

  const payload = () => {
    const profiles: Record<string, Record<string, unknown>> = {};
    for (const slot of SLOTS) {
      const draft = drafts[slot.key];
      if (!draft) continue;
      const item: Record<string, unknown> = {
        provider: draft.provider,
        model: draft.model,
        base_url: draft.base_url,
        temperature: draft.temperature,
        max_tokens: draft.max_tokens,
        timeout: draft.timeout,
        clear_key: draft.clear_key,
      };
      if (draft.api_key.trim()) item.api_key = draft.api_key.trim();
      profiles[slot.key] = item;
    }
    return profiles;
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = await api.updateLlmConfig({ profiles: payload() });
      applyConfig(next);
      window.dispatchEvent(new Event("llm:changed"));
      setNotice(
        "Configuración guardada. Los agentes, crews y el chat usarán estos modelos en la próxima llamada."
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const test = async (slot: string) => {
    const draft = drafts[slot];
    if (!draft) return;
    setTesting(slot);
    setResults((prev) => {
      const next = { ...prev };
      delete next[slot];
      return next;
    });
    try {
      const result = await api.testLlm({
        slot,
        provider: draft.provider,
        model: draft.model,
        base_url: draft.base_url,
        api_key: draft.api_key,
        temperature: 0,
        max_tokens: 16,
        timeout: Math.min(draft.timeout, 90),
      });
      setResults((prev) => ({
        ...prev,
        [slot]: {
          ok: true,
          message: `Conexión OK · ${result.latency_seconds}s · ${result.reply || "sin texto"}`,
        },
      }));
    } catch (err) {
      setResults((prev) => ({
        ...prev,
        [slot]: {
          ok: false,
          message: err instanceof Error ? err.message : String(err),
        },
      }));
    } finally {
      setTesting(null);
    }
  };

  const reset = async () => {
    if (
      !confirm(
        "¿Restaurar los modelos locales por defecto? Se borrarán las API keys guardadas."
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = await api.resetLlmConfig();
      applyConfig(next);
      window.dispatchEvent(new Event("llm:changed"));
      setNotice("Configuración restaurada a Ollama local.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>Configuración</h2>
          <p className="page-sub">
            Elige el modelo para cada slot. Puedes usar Ollama local o proveedores
            cloud (OpenAI, Anthropic, NVIDIA NIM, OpenCode Go o cualquier endpoint
            compatible con OpenAI).
          </p>
        </div>
        <button className="btn btn-primary" onClick={save} disabled={busy || !config}>
          {busy ? <Spinner /> : <Icon name="check" size={16} />} Guardar cambios
        </button>
      </header>

      <ErrorBanner error={error} />
      {notice && <div className="notice notice-blue">{notice}</div>}

      <section className="panel settings-intro">
        <div className="settings-intro-title">
          <Icon name="shield" size={17} />
          <strong>Claves y privacidad</strong>
        </div>
        <p className="muted small">
          Las API keys se guardan solo en tu equipo, en{" "}
          <code>data/llm_connections.json</code> y{" "}
          <code>data/llm_config.json</code>. Nunca se devuelven al navegador (se
          muestran enmascaradas) y las llamadas las hace el backend local.
          También puedes definirlas con variables de entorno
          (<code>OPENAI_API_KEY</code>, <code>ANTHROPIC_API_KEY</code>,{" "}
          <code>NVIDIA_API_KEY</code>, <code>OPENCODE_API_KEY</code>).
        </p>
        <div className="chips">
          {(config?.providers ?? []).map((p) => (
            <span key={p.id} className="chip">
              {p.label}
              {p.requires_key ? " · key" : " · local"}
            </span>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>
            <Icon name="plug" size={17} /> Conexiones de proveedores
          </h3>
          <span className="chip">API keys</span>
        </div>
        <p className="muted small">
          Configura una vez la API key de cada proveedor. El catálogo del chat y
          los slots la usarán automáticamente; si un slot tiene su propia key,
          esa tiene prioridad.
        </p>

        <div className="connection-grid">
          {Object.entries(config?.connections ?? {}).map(([provider, connection]) => {
            const draft = connectionDrafts[provider];
            const preset = providerPreset(provider);
            if (!draft) return null;
            return (
              <article key={provider} className="connection-card">
                <header>
                  <strong>{connection.label}</strong>
                  <span
                    className={`chip ${
                      connection.api_key_set ? "chip-green" : "chip-gray"
                    }`}
                  >
                    {connection.api_key_set ? "key configurada" : "sin key"}
                  </span>
                </header>

                <label className="field">
                  <span>Base URL</span>
                  <input
                    value={draft.base_url}
                    onChange={(e) =>
                      updateConnection(provider, { base_url: e.target.value })
                    }
                    placeholder={preset?.base_url || "https://..."}
                  />
                </label>

                <label className="field">
                  <span>API key</span>
                  <input
                    type="password"
                    value={draft.api_key}
                    onChange={(e) =>
                      updateConnection(provider, {
                        api_key: e.target.value,
                        clear_key: false,
                      })
                    }
                    placeholder={
                      connection.api_key_set
                        ? `•••••••• (guardada ${
                            connection.api_key_hint ?? ""
                          }; vacío = conservar)`
                        : "Pega la API key del proveedor"
                    }
                    autoComplete="new-password"
                  />
                </label>

                <details className="service-advanced">
                  <summary>Endpoints de imagen / vídeo</summary>
                  <div className="mcp-form-grid">
                    <label className="field">
                      <span>Imágenes</span>
                      <input
                        value={draft.image_endpoint}
                        onChange={(e) =>
                          updateConnection(provider, {
                            image_endpoint: e.target.value,
                          })
                        }
                        placeholder="/images/generations"
                      />
                    </label>
                    <label className="field">
                      <span>Vídeo</span>
                      <input
                        value={draft.video_endpoint}
                        onChange={(e) =>
                          updateConnection(provider, {
                            video_endpoint: e.target.value,
                          })
                        }
                        placeholder="/videos"
                      />
                    </label>
                  </div>
                  <p className="muted small">
                    Se usan al seleccionar un modelo de imagen/vídeo del proveedor.
                  </p>
                </details>

                <div className="connection-actions">
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={() => saveConnection(provider)}
                    disabled={busy}
                  >
                    {busy ? <Spinner /> : <Icon name="check" size={14} />}
                    Guardar conexión
                  </button>
                  {connection.api_key_set && (
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={draft.clear_key}
                        onChange={(e) =>
                          updateConnection(provider, {
                            clear_key: e.target.checked,
                            api_key: "",
                          })
                        }
                      />
                      <span>Borrar key guardada</span>
                    </label>
                  )}
                </div>

                {preset?.help && <p className="provider-help">{preset.help}</p>}
              </article>
            );
          })}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>
            <Icon name="sliders" size={17} /> Perfil
          </h3>
          <span className="chip chip-blue">se guarda en este navegador</span>
        </div>
        <p className="muted small">
          Tu nombre se usa para generar las iniciales del avatar.
        </p>

        <div className="profile-name-row">
          <Avatar
            seed="local-user"
            name={displayName.trim() || "Usuario Local"}
            size="md"
          />
          <label className="field grow">
            <span>Nombre visible</span>
            <input
              value={displayName}
              onChange={(e) => {
                setDisplayName(e.target.value);
                saveProfileName(e.target.value);
              }}
              onBlur={() => setDisplayName(getProfileName())}
              placeholder="Ej: Alex Chen"
              maxLength={40}
            />
          </label>
        </div>

      </section>

      <div className="settings-grid">
        {SLOTS.map((slot) => {
          const draft = drafts[slot.key];
          const profile = config?.profiles[slot.key];
          const preset = draft ? providerPreset(draft.provider) : undefined;
          const result = results[slot.key];
          return (
            <section key={slot.key} className="panel settings-card">
              <div className="settings-card-head">
                <div>
                  <div className="settings-slot">{slot.label}</div>
                  <p className="muted small">{slot.desc}</p>
                </div>
                {profile && (
                  <span className="chip chip-blue">{profile.effective_model}</span>
                )}
              </div>

              {!draft ? (
                <Spinner />
              ) : (
                <>
                  <div className="settings-fields">
                    <label className="field">
                      <span>Proveedor</span>
                      <select
                        value={draft.provider}
                        onChange={(e) => changeProvider(slot.key, e.target.value)}
                      >
                        {(config?.providers ?? []).map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.label}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="field">
                      <span>Modelo</span>
                      <input
                        value={draft.model}
                        onChange={(e) => update(slot.key, { model: e.target.value })}
                        placeholder="Ej: gpt-4o-mini / llama3.2:3b"
                        list={`models-${slot.key}`}
                      />
                      <datalist id={`models-${slot.key}`}>
                        {(preset?.models ?? []).map((m) => (
                          <option key={m} value={m} />
                        ))}
                      </datalist>
                    </label>

                    <label className="field">
                      <span>Base URL</span>
                      <input
                        value={draft.base_url}
                        onChange={(e) => update(slot.key, { base_url: e.target.value })}
                        placeholder={preset?.base_url || "https://..."}
                      />
                    </label>

                    <label className="field">
                      <span>API key</span>
                      <input
                        type="password"
                        value={draft.api_key}
                        onChange={(e) =>
                          update(slot.key, { api_key: e.target.value, clear_key: false })
                        }
                        placeholder={
                          profile?.api_key_set
                            ? `•••••••• (guardada ${profile.api_key_hint ?? ""}; vacío = conservar)`
                            : preset?.requires_key
                            ? "sk-..."
                            : "No requerida para Ollama"
                        }
                        disabled={!preset?.requires_key}
                        autoComplete="new-password"
                      />
                    </label>
                  </div>

                  {preset?.help && <p className="provider-help">{preset.help}</p>}

                  <div className="settings-advanced">
                    <label className="field">
                      <span>Temperatura</span>
                      <input
                        type="number"
                        step="0.1"
                        min="0"
                        max="1.5"
                        value={draft.temperature}
                        onChange={(e) =>
                          update(slot.key, { temperature: Number(e.target.value) })
                        }
                      />
                    </label>
                    <label className="field">
                      <span>Max tokens</span>
                      <input
                        type="number"
                        min="64"
                        max="32000"
                        step="64"
                        value={draft.max_tokens}
                        onChange={(e) =>
                          update(slot.key, { max_tokens: Number(e.target.value) })
                        }
                      />
                    </label>
                    <label className="field">
                      <span>Timeout (s)</span>
                      <input
                        type="number"
                        min="10"
                        max="1800"
                        step="10"
                        value={draft.timeout}
                        onChange={(e) =>
                          update(slot.key, { timeout: Number(e.target.value) })
                        }
                      />
                    </label>
                  </div>

                  <div className="settings-card-actions">
                    <button
                      className="btn btn-sm"
                      onClick={() => test(slot.key)}
                      disabled={testing === slot.key || !draft.model}
                    >
                      {testing === slot.key ? <Spinner /> : <Icon name="live" size={14} />}
                      Probar conexión
                    </button>

                    {profile?.api_key_set && (
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={draft.clear_key}
                          onChange={(e) =>
                            update(slot.key, {
                              clear_key: e.target.checked,
                              api_key: "",
                            })
                          }
                        />
                        <span>Borrar key guardada</span>
                      </label>
                    )}

                    {result && (
                      <span
                        className={`test-result ${result.ok ? "ok" : "fail"}`}
                        title={result.message}
                      >
                        {result.ok ? <Icon name="check" size={14} /> : <Icon name="close" size={14} />}
                        {result.message}
                      </span>
                    )}
                  </div>
                </>
              )}
            </section>
          );
        })}
      </div>

      <section className="panel">
        <div className="panel-header">
          <h3>
            <Icon name="sparkles" size={17} /> Aprendizaje de los agentes
          </h3>
          <span className="chip chip-green">perfil vivo</span>
        </div>
        <p className="muted small">
          Cada respuesta exitosa del chat actualiza el <code>.md</code> del agente:
          suma interacciones, registra una entrada en <strong># Bitácora</strong> y
          conserva las últimas 12. Si <code>auto_learn: true</code> (por defecto),
          cada 5 interacciones el LLM destila la bitácora en{" "}
          <strong># Conocimiento</strong>. Puedes revisar, editar, exportar o
          consolidar manualmente desde <strong>Agentes</strong>.
        </p>
        <div className="settings-card-actions">
          <button className="btn btn-sm" onClick={() => (location.hash = "#/agents")}>
            <Icon name="agents" size={15} /> Gestionar agentes
          </button>
          <button className="btn btn-ghost btn-sm" onClick={reset} disabled={busy}>
            <Icon name="refresh" size={14} /> Restaurar Ollama local
          </button>
        </div>
      </section>
    </div>
  );
}
