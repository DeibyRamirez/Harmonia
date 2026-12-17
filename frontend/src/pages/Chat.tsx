import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import type {
  AgentActivityStatus,
  ChatAgent,
  ChatMessage,
  ChatProgress,
  CustomAgentDetail,
  Schedule,
} from "../types";
import { Avatar, ErrorBanner, Spinner, formatClock } from "../ui";
import { Icon } from "../icons";
import { MessageContent } from "../Markdown";
import { useLlmProfiles } from "../useLlmProfiles";
import { useModelCatalog } from "../useModelCatalog";
import brandBanner from "../assets/harmonia-banner.png";

const TEMPERATURES = [
  { value: 0.2, label: "Precisa" },
  { value: 0.5, label: "Equilibrada" },
  { value: 0.8, label: "Creativa" },
];

const LENGTHS = [
  { value: 900, label: "Breve" },
  { value: 2500, label: "Normal" },
  { value: 4096, label: "Detallada" },
  { value: 8192, label: "Muy detallada" },
];

const IMAGE_SIZES = [
  { value: "1024x1024", label: "1:1 · 1024" },
  { value: "1792x1024", label: "16:9 · 1792" },
  { value: "1024x1792", label: "9:16 · 1024" },
  { value: "512x512", label: "1:1 · 512" },
];

const VIDEO_SIZES = [
  { value: "1280x720", label: "16:9 · 720p" },
  { value: "720x1280", label: "9:16 · 720p" },
  { value: "1024x1024", label: "1:1 · 1024" },
];

interface MentionTarget {
  id: string;
  name: string;
  slug: string;
}

function detectMention(
  value: string,
  cursor: number
): { query: string; start: number } | null {
  const before = value.slice(0, cursor);
  const match = before.match(/(?:^|\s)@([^\s@]*)$/);
  if (!match) return null;
  return { query: match[1], start: cursor - match[1].length - 1 };
}

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function formatElapsed(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${String(seconds % 60).padStart(2, "0")}s`;
}

function scheduleLabel(s: Schedule): string {
  if (s.cron) return `cron ${s.cron}`;
  if (s.interval_seconds) {
    const sec = s.interval_seconds;
    if (sec % 3600 === 0) return `cada ${sec / 3600} h`;
    if (sec % 60 === 0) return `cada ${sec / 60} min`;
    return `cada ${sec}s`;
  }
  const when = new Date(s.run_at.endsWith("Z") ? s.run_at : `${s.run_at}Z`);
  return `una vez · ${when.toLocaleString()}`;
}

export function Chat({
  agentId,
  agents,
  onSelectAgent,
  onCreateAgent,
  onAgentActivity,
}: {
  agentId: string | null;
  agents: ChatAgent[];
  onSelectAgent: (id: string) => void;
  onCreateAgent: () => void;
  onAgentActivity?: (id: string, status: AgentActivityStatus) => void;
}) {
  const agent = useMemo(
    () => agents.find((a) => a.id === agentId) ?? null,
    [agents, agentId]
  );
  const llmProfiles = useLlmProfiles();
  const catalog = useModelCatalog();

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [detail, setDetail] = useState<CustomAgentDetail | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [busyStartedAt, setBusyStartedAt] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [progress, setProgress] = useState<ChatProgress | null>(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [model, setModel] = useState("slot:reasoning");
  const [temperature, setTemperature] = useState(0.5);
  const [maxTokens, setMaxTokens] = useState(2500);
  const [mediaSize, setMediaSize] = useState("1024x1024");
  const [mediaCount, setMediaCount] = useState(1);
  const [mediaDuration, setMediaDuration] = useState(5);
  const [sideOpen, setSideOpen] = useState(() => {
    try {
      const stored = localStorage.getItem("sistema_agentes.chat_side");
      if (stored !== null) return stored === "1";
    } catch {
      /* almacenamiento no disponible */
    }
    return false; // La referencia muestra el rail colapsado por defecto.
  });
  const toggleSide = () => {
    setSideOpen((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("sistema_agentes.chat_side", next ? "1" : "0");
      } catch {
        /* almacenamiento no disponible */
      }
      return next;
    });
  };
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [mentions, setMentions] = useState<MentionTarget[]>([]);
  const [mentionQuery, setMentionQuery] = useState<string | null>(null);
  const [mentionStart, setMentionStart] = useState(0);
  const [mentionIndex, setMentionIndex] = useState(0);

  const messagesRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Cambio de agente: cargar historial + detalle .md
  useEffect(() => {
    if (!agentId) {
      setMessages([]);
      setDetail(null);
      return;
    }
    let alive = true;
    setMessages([]);
    setError(null);
    setLoadingHistory(true);

    api
      .chatHistory(agentId)
      .then((ms) => {
        if (alive) setMessages(ms);
      })
      .catch((err) => {
        if (alive) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (alive) setLoadingHistory(false);
      });

    if (agent?.kind === "custom") {
      api
        .customAgent(agent.agent_id)
        .then((d) => {
          if (alive) setDetail(d);
        })
        .catch(() => {
          if (alive) setDetail(null);
        });
    } else {
      setDetail(null);
    }

    return () => {
      alive = false;
    };
  }, [agentId, agent?.kind, agent?.agent_id]);

  // Modelo inicial del agente: preferencia guardada por agente o su slot
  useEffect(() => {
    if (!agent) return;
    let stored: string | null = null;
    try {
      stored = localStorage.getItem(`sistema_agentes.model.${agent.id}`);
    } catch {
      /* almacenamiento no disponible */
    }
    if (stored && ["fast", "reasoning", "code"].includes(stored)) {
      stored = `slot:${stored}`;
    }
    setModel(stored || `slot:${agent.model}`);
  }, [agentId, agent?.model]);

  const chooseModel = (value: string) => {
    setModel(value);
    if (!agent) return;
    try {
      localStorage.setItem(`sistema_agentes.model.${agent.id}`, value);
    } catch {
      /* almacenamiento no disponible */
    }
  };

  // Rutinas (schedules) para el panel derecho
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const s = await api.schedules();
        if (alive) setSchedules(s);
      } catch {
        /* el panel de rutinas es opcional */
      }
    };
    load();
    const t = window.setInterval(load, 20000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  // Auto-scroll al final
  useEffect(() => {
    const el = messagesRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, busy]);

  useEffect(() => {
    if (!busyStartedAt) {
      setElapsed(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsed(Math.max(0, Math.floor((Date.now() - busyStartedAt) / 1000)));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busyStartedAt]);

  // Sondeo periódico del progreso real (sin gastar tokens): permite ver si el
  // modelo está razonando/escribiendo o si quedó sin actividad.
  useEffect(() => {
    if (!busy || !agent) {
      setProgress(null);
      return;
    }
    let alive = true;
    const ids = [agent.id, ...mentions.map((item) => item.id)];
    const poll = async () => {
      try {
        const snapshots = await Promise.all(
          ids.map((id) => api.chatProgress(id).catch(() => null))
        );
        const active = snapshots.find((snapshot) => snapshot?.active);
        if (alive) setProgress(active ?? snapshots[0] ?? null);
      } catch {
        /* el sondeo de progreso es opcional */
      }
    };
    poll();
    const timer = window.setInterval(poll, 2000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [busy, agent, mentions]);

  // Al cambiar de asistente se limpian las menciones pendientes.
  useEffect(() => {
    setMentions([]);
    setMentionQuery(null);
    setMentionIndex(0);
  }, [agentId]);

  const mentionOptions = useMemo(() => {
    if (mentionQuery === null || !agent) return [];
    const query = mentionQuery.toLowerCase();
    return agents
      .filter((candidate) => candidate.id !== agent.id)
      .filter((candidate) => {
        const haystack = `${candidate.name} ${candidate.agent_id} ${
          candidate.role ?? ""
        }`.toLowerCase();
        return !query || haystack.includes(query);
      })
      .slice(0, 8);
  }, [agents, agent?.id, mentionQuery]);

  const resizeTextarea = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  const chooseMention = (target: ChatAgent) => {
    const token = `@${target.name} `;
    const cursor = textareaRef.current?.selectionStart ?? input.length;
    const start = detectMention(input, cursor)?.start ?? mentionStart;
    const next = `${input.slice(0, start)}${token}${input.slice(cursor)}`;
    setInput(next);
    setMentions((current) =>
      current.some((item) => item.id === target.id)
        ? current
        : [
            ...current,
            { id: target.id, name: target.name, slug: target.agent_id },
          ]
    );
    setMentionQuery(null);
    setMentionIndex(0);
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.focus();
      const pos = start + token.length;
      el.setSelectionRange(pos, pos);
      resizeTextarea();
    });
  };

  const removeMention = (id: string) => {
    const target = mentions.find((item) => item.id === id);
    setMentions((current) => current.filter((item) => item.id !== id));
    if (!target) return;
    const patterns = [target.name, target.slug].map(
      (value) => new RegExp(`@${escapeRegex(value)}\\s?`, "gi")
    );
    setInput((current) =>
      patterns.reduce((text, pattern) => text.replace(pattern, ""), current)
    );
  };

  const send = async () => {
    if (!agent || !input.trim() || busy) return;
    const text = input.trim();
    const lower = text.toLowerCase();
    const activeMentions = mentions.filter(
      (item) =>
        lower.includes(`@${item.name.toLowerCase()}`) ||
        lower.includes(`@${item.slug.toLowerCase()}`)
    );
    const optimistic: ChatMessage = {
      role: "user",
      content: text,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimistic]);
    setInput("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
    setBusy(true);
    setBusyStartedAt(Date.now());
    setElapsed(0);
    setProgress(null);
    setError(null);
    onAgentActivity?.(agent.id, activeMentions.length ? "waiting" : "typing");
    activeMentions.forEach((item) => onAgentActivity?.(item.id, "typing"));

    try {
      const res = await api.sendChat({
        agent_id: agent.id,
        message: text,
        model,
        temperature,
        max_tokens: maxTokens,
        mentions: activeMentions.map((item) => item.id),
        media_size: mediaSize,
        media_count: mediaCount,
        media_duration: mediaDuration,
      });
      setMessages(res.messages);
      onAgentActivity?.(agent.id, "done");
      const replies = res.direct_replies ?? [];
      replies.forEach((reply) =>
        onAgentActivity?.(reply.agent_id, reply.error ? "error" : "done")
      );
      activeMentions.forEach((item) => {
        if (!replies.some((reply) => reply.agent_id === item.id)) {
          onAgentActivity?.(item.id, "done");
        }
      });
      setMentions([]);
      setMentionQuery(null);
      if (res.activity_updated && agent.kind === "custom") {
        api
          .customAgent(agent.agent_id)
          .then((updated) => setDetail(updated))
          .catch(() => undefined);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      onAgentActivity?.(agent.id, "error");
      activeMentions.forEach((item) => onAgentActivity?.(item.id, "error"));
    } finally {
      setBusy(false);
      setBusyStartedAt(null);
      setProgress(null);
    }
  };

  const exportConversation = () => {
    if (!agent || messages.length === 0) return;
    const lines: string[] = [
      `# Chat con ${agent.name}`,
      "",
      `- Agente: \`${agent.id}\``,
      `- Exportado: ${new Date().toLocaleString()}`,
      "",
    ];
    for (const message of messages) {
      if (message.role === "system") continue;
      const blocks = message.content_blocks ?? [];
      const text = message.content ||
        blocks
          .map((block) =>
            block.type === "text"
              ? block.text
              : `[${block.type}](${block.url ?? ""})`
          )
          .join("\n");
      const speaker =
        message.role === "user"
          ? "Usuario"
          : message.agent_name || agent.name;
      lines.push(`## ${speaker}`, "", text, "");
    }
    const blob = new Blob([lines.join("\n")], {
      type: "text/markdown;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `chat-${agent.agent_id || agent.id.replace(":", "-")}.md`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  const clearConversation = async () => {
    if (!agent) return;
    if (!confirm(`¿Nueva conversación con ${agent.name}? Se borrará el historial guardado.`)) {
      return;
    }
    try {
      await api.clearChat(agent.id);
      setMessages([]);
      setInput("");
      setMentions([]);
      setMentionQuery(null);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  // Hooks siempre en el mismo orden, antes de cualquier return condicional.
  const allModels = useMemo(() => {
    const items = [...(catalog?.slots ?? [])];
    for (const group of catalog?.providers ?? []) items.push(...group.models);
    return items;
  }, [catalog]);

  // Sin agentes todavía
  if (agents.length === 0) {
    return (
      <div className="chat-shell">
        <div className="chat-main">
          <div className="chat-empty">
            <img
              className="chat-brand-banner is-welcome"
              src={brandBanner}
              alt="Harmonia · Sistema Agentes"
            />
            <h2>Bienvenido a Harmonia</h2>
            <p className="muted">
              Crea tu primer agente contándonos su nombre y contexto. Harmonia
              diseñará su rol y guardará su configuración en un archivo <code>.md</code>.
            </p>
            <button className="btn btn-primary" onClick={onCreateAgent}>
              <Icon name="plus" size={16} /> Crear agente
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!agent) {
    return (
      <div className="chat-shell">
        <div className="chat-main">
          <div className="chat-empty">
            <div className="chat-empty-art">
              <Icon name="chat" size={28} />
            </div>
            <h2>Elige un asistente</h2>
            <p className="muted">Selecciona un agente en la barra lateral para empezar.</p>
          </div>
        </div>
      </div>
    );
  }

  const tools = detail?.tools ?? agent.tools;
  const selectedInfo = allModels.find((item) => item.id === model);
  const fallbackSlot = model.startsWith("slot:") ? model.slice(5) : "";
  const selectedProfile = fallbackSlot ? llmProfiles[fallbackSlot] : undefined;
  const modelProvider = selectedInfo?.provider ?? selectedProfile?.provider ?? "";
  const modelName = selectedInfo?.model ?? selectedProfile?.model ?? model;
  const modelTitle =
    selectedInfo?.effective_model ?? selectedProfile?.effective_model ?? model;
  const interactions = detail?.interactions ?? agent.interactions ?? 0;
  const knowledgeCount = detail?.knowledge_count ?? agent.knowledge_count ?? 0;
  const routines = schedules.slice(0, 4);
  const selectedKind = selectedInfo?.kind ?? "chat";
  const generatingImage = selectedKind === "image";
  const generatingVideo = selectedKind === "video";
  const generatingMedia = generatingImage || generatingVideo;

  return (
    <div className="chat-shell">
      <section className="chat-main">
        <header className="chat-header">
          <div className="chat-title">
            <Avatar
              seed={agent.id}
              name={agent.name}
              role={agent.role}
              tags={agent.tags}
              size="md"
            />
            <div className="chat-title-text">
              <h2>{agent.name}</h2>
              <span className="chat-subtitle">
                <span className="dot dot-green" /> En línea · local
              </span>
            </div>
          </div>

          <div className="chat-actions">
            <label className="agent-switch">
              <span>Asistente</span>
              <select
                value={agent.id}
                onChange={(e) => onSelectAgent(e.target.value)}
              >
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="icon-btn"
              title="Exportar conversación a Markdown"
              onClick={exportConversation}
              disabled={messages.length === 0}
            >
              <Icon name="file" size={17} />
            </button>
            <button
              className="icon-btn"
              title="Nueva conversación"
              onClick={clearConversation}
            >
              <Icon name="refresh" size={17} />
            </button>
          </div>
        </header>

        <div className="chat-messages" ref={messagesRef}>
          {loadingHistory ? (
            <div className="chat-loading">
              <Spinner /> <span>Cargando conversación…</span>
            </div>
          ) : messages.length === 0 ? (
            <div className="chat-empty">
              <img
                className="chat-brand-banner"
                src={brandBanner}
                alt="Harmonia · Sistema Agentes"
              />
              <h2>{agent.name}</h2>
              <p className="muted chat-role">{agent.description || agent.role}</p>
              <div className="suggestions">
                {[
                  "¿En qué puedes ayudarme?",
                  "Explícame tu rol y cómo trabajas",
                  "Propón un plan de acción para empezar",
                ].map((s) => (
                  <button
                    key={s}
                    className="suggestion"
                    onClick={() => {
                      setInput(s);
                      textareaRef.current?.focus();
                    }}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <p className="chat-local-note">
                <Icon name="shield" size={14} /> Historial en tu equipo · proveedor configurable
              </p>
            </div>
          ) : (
            messages
              .filter((m) => m.role !== "system")
              .map((m, idx) => {
                const speakerId = m.agent_id ?? agent.id;
                const speakerName = m.agent_name ?? agent.name;
                const isDirect =
                  m.role !== "user" &&
                  Boolean(m.direct_call) &&
                  speakerId !== agent.id;
                return (
                  <div
                    key={`${m.timestamp ?? idx}-${idx}`}
                    className={`chat-message ${
                      m.role === "user" ? "is-user" : "is-agent"
                    } ${isDirect ? "is-direct" : ""}`}
                  >
                    {m.role !== "user" && (
                      <Avatar
                        seed={speakerId}
                        name={speakerName}
                        role={agent.role}
                        tags={agent.tags}
                        size="sm"
                      />
                    )}
                    <div className="bubble-wrap">
                      {isDirect && (
                        <div className="bubble-speaker">
                          <Icon name="send" size={12} />
                          {speakerName}
                          <span>llamada directa</span>
                        </div>
                      )}
                      <div className="bubble">
                        <MessageContent
                          content={m.content}
                          blocks={m.content_blocks}
                          role={m.role}
                        />
                      </div>
                      <div className="bubble-meta">
                        {formatClock(m.timestamp)}
                        {m.model ? ` · ${m.model}` : ""}
                        {m.duration_seconds ? ` · ${m.duration_seconds}s` : ""}
                      </div>
                    </div>
                  </div>
                );
              })
          )}

          {busy && (
            <div className="chat-message is-agent">
              <Avatar
                seed={agent.id}
                name={agent.name}
                role={agent.role}
                tags={agent.tags}
                size="sm"
              />
              <div className="bubble-wrap">
                <div className="bubble typing-bubble" aria-label="generando respuesta">
                  <span className="typing-dot" />
                  <span className="typing-dot" />
                  <span className="typing-dot" />
                </div>
                <div className="bubble-meta">
                  {generatingImage
                    ? `Generando imagen con ${modelName}`
                    : generatingVideo
                      ? `Generando vídeo con ${modelName}`
                      : `Pensando con ${modelName}`}
                  {mentions.length > 0
                    ? ` · llamando a ${mentions
                        .map((item) => `@${item.name}`)
                        .join(", ")}`
                    : ""}
                  {progress?.active
                    ? progress.status === "reasoning"
                      ? " · razonando"
                      : progress.status === "writing"
                        ? " · escribiendo"
                        : progress.status === "retrying"
                          ? " · reintentando"
                          : ""
                    : ""}
                  {progress?.active && progress.attempt > 1
                    ? ` · intento ${progress.attempt}/${progress.max_attempts}`
                    : ""}
                  {progress?.active && progress.reasoning_chars > 0
                    ? ` · ${progress.reasoning_chars} car. razonados`
                    : ""}
                  {progress?.active && progress.chars_received > 0
                    ? ` · ${progress.chars_received} car. escritos`
                    : ""}
                  {progress?.active && progress.idle_seconds >= 5
                    ? ` · sin actividad ${Math.floor(progress.idle_seconds)}s`
                    : ""}
                  {elapsed > 0 ? ` · ${formatElapsed(elapsed)}` : ""}
                  {progress?.active && progress.warning ? (
                    <span className="progress-warning"> · ⚠ {progress.warning}</span>
                  ) : null}
                </div>
              </div>
            </div>
          )}
        </div>

        <footer className="chat-composer">
          <ErrorBanner error={error} />

          <div className="composer-config">
            <label className="mini-select">
              <span>Modelo</span>
              <select
                className="model-select"
                value={model}
                onChange={(e) => chooseModel(e.target.value)}
                title={modelTitle}
              >
                <optgroup label="Perfiles configurados">
                  {catalog?.slots?.length
                    ? catalog.slots.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.slot} · {item.model}
                        </option>
                      ))
                    : Object.entries(llmProfiles)
                        .filter(([key]) => key !== "embedding")
                        .map(([key, profile]) => (
                          <option key={key} value={`slot:${key}`}>
                            {key} · {profile.model}
                          </option>
                        ))}
                </optgroup>
                {(catalog?.providers ?? []).map((group) => (
                  <optgroup key={group.id} label={group.label}>
                    {group.models.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.kind && item.kind !== "chat"
                          ? `[${item.kind.toUpperCase()}] ${item.label}`
                          : item.label}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>

            {generatingImage && (
              <>
                <label className="mini-select">
                  <span>Tamaño</span>
                  <select
                    value={mediaSize}
                    onChange={(e) => setMediaSize(e.target.value)}
                  >
                    {IMAGE_SIZES.map((size) => (
                      <option key={size.value} value={size.value}>
                        {size.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="mini-select">
                  <span>Imágenes</span>
                  <select
                    value={mediaCount}
                    onChange={(e) => setMediaCount(Number(e.target.value))}
                  >
                    {[1, 2, 3, 4].map((count) => (
                      <option key={count} value={count}>
                        {count}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}

            {generatingVideo && (
              <>
                <label className="mini-select">
                  <span>Formato</span>
                  <select
                    value={mediaSize}
                    onChange={(e) => setMediaSize(e.target.value)}
                  >
                    {VIDEO_SIZES.map((size) => (
                      <option key={size.value} value={size.value}>
                        {size.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="mini-select">
                  <span>Duración</span>
                  <select
                    value={mediaDuration}
                    onChange={(e) => setMediaDuration(Number(e.target.value))}
                  >
                    {[5, 10, 15].map((seconds) => (
                      <option key={seconds} value={seconds}>
                        {seconds}s
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}

            {!generatingMedia && (
              <>
                <label className="mini-select">
                  <span>Creatividad</span>
                  <select
                    value={temperature}
                    onChange={(e) => setTemperature(Number(e.target.value))}
                  >
                    {TEMPERATURES.map((t) => (
                      <option key={t.value} value={t.value}>
                        {t.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="mini-select">
                  <span>Respuesta</span>
                  <select
                    value={maxTokens}
                    onChange={(e) => setMaxTokens(Number(e.target.value))}
                  >
                    {LENGTHS.map((l) => (
                      <option key={l.value} value={l.value}>
                        {l.label}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
            <span className="composer-hint">
              {generatingMedia
                ? `Enter: ${generatingImage ? "GENERAR IMAGEN" : "GENERAR VÍDEO"}`
                : "Enter: SEND // Shift+Enter: NEWLINE"}
            </span>
          </div>

          {mentionQuery !== null && (
            <div className="mention-menu" role="listbox" aria-label="Llamar a otro asistente">
              <div className="mention-menu-head">
                <Icon name="send" size={12} /> Llamar directamente a otro asistente
              </div>
              {mentionOptions.length === 0 ? (
                <div className="mention-empty">No hay asistentes que coincidan.</div>
              ) : (
                mentionOptions.map((option, index) => (
                  <button
                    key={option.id}
                    type="button"
                    role="option"
                    aria-selected={index === mentionIndex}
                    className={`mention-option ${
                      index === mentionIndex ? "active" : ""
                    }`}
                    onMouseDown={(event) => {
                      event.preventDefault();
                      chooseMention(option);
                    }}
                  >
                    <Avatar
                      seed={option.id}
                      name={option.name}
                      role={option.role}
                      tags={option.tags}
                      size="sm"
                    />
                    <span className="mention-option-text">
                      <strong>{option.name}</strong>
                      <small>{option.role}</small>
                    </span>
                    <span className="mention-slug">@{option.agent_id}</span>
                  </button>
                ))
              )}
            </div>
          )}

          <label className="composer-label" htmlFor="chat-input">
            {generatingMedia ? "Prompt de generación" : `Mensaje para ${agent.name}`}
            {mentions.length > 0 && (
              <span className="muted"> · llamada directa a {mentions.length}</span>
            )}
          </label>

          {mentions.length > 0 && (
            <div className="mention-chips">
              <span className="muted small">Llamada directa:</span>
              {mentions.map((item) => (
                <span key={item.id} className="mention-chip">
                  @{item.name}
                  <button
                    type="button"
                    onClick={() => removeMention(item.id)}
                    title="Quitar mención"
                  >
                    <Icon name="close" size={11} />
                  </button>
                </span>
              ))}
            </div>
          )}

          <div className="composer-box">
            <button
              className="composer-plus"
              title="Nueva conversación"
              onClick={clearConversation}
              type="button"
            >
              <Icon name="plus" size={18} />
            </button>
            <textarea
              id="chat-input"
              ref={textareaRef}
              rows={1}
              value={input}
              placeholder={
                generatingImage
                  ? "Describe la imagen que quieres generar…"
                  : generatingVideo
                    ? "Describe el vídeo que quieres generar…"
                    : `Escribe a ${agent.name}… usa @ para llamar a otro asistente`
              }
              onChange={(e) => {
                const value = e.target.value;
                setInput(value);
                resizeTextarea();
                const cursor = e.target.selectionStart ?? value.length;
                const found = detectMention(value, cursor);
                setMentionQuery(found?.query ?? null);
                if (found) {
                  setMentionStart(found.start);
                  setMentionIndex(0);
                }
              }}
              onKeyDown={(e) => {
                if (mentionQuery !== null) {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setMentionIndex((index) =>
                      mentionOptions.length
                        ? (index + 1) % mentionOptions.length
                        : 0
                    );
                    return;
                  }
                  if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setMentionIndex((index) =>
                      mentionOptions.length
                        ? (index - 1 + mentionOptions.length) %
                          mentionOptions.length
                        : 0
                    );
                    return;
                  }
                  if (e.key === "Escape") {
                    e.preventDefault();
                    setMentionQuery(null);
                    return;
                  }
                  if (
                    (e.key === "Enter" || e.key === "Tab") &&
                    mentionOptions.length > 0
                  ) {
                    e.preventDefault();
                    chooseMention(
                      mentionOptions[
                        Math.min(mentionIndex, mentionOptions.length - 1)
                      ]
                    );
                    return;
                  }
                }
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <button
              className="send-btn"
              onClick={send}
              disabled={!input.trim() || busy}
              title="Enviar mensaje"
            >
              {busy ? <Spinner /> : <Icon name="send" size={18} />}
            </button>
          </div>
          <div className="composer-note">
            <Icon name="shield" size={13} /> LLM configurable · local o cloud · datos en tu equipo
          </div>
        </footer>
      </section>

      {sideOpen ? (
        <aside className="chat-side">
          <button
            className="side-collapse"
            onClick={toggleSide}
            title="Ocultar panel del agente"
            aria-label="Ocultar panel del agente"
          >
            <Icon name="chevron" size={15} className="chevron-right" />
          </button>
          <div className={`side-hero ${agent.kind === "custom" ? "is-custom" : ""}`}>
            <Avatar
              seed={agent.id}
              name={agent.name}
              role={agent.role}
              tags={agent.tags}
              size="lg"
            />
            <div className="side-hero-name">{agent.name}</div>
            <div className="side-hero-role">{agent.description || agent.role}</div>
            <div className="chips side-chips">
              <span className="chip chip-blue">{agent.kind === "custom" ? "custom .md" : "sistema"}</span>
              {agent.tags.slice(0, 2).map((tag) => (
                <span key={tag} className="chip">{tag}</span>
              ))}
            </div>
          </div>

          <div className="side-section">
            <div className="side-section-title">
              <Icon name="sliders" size={15} /> Configuración
            </div>
            <div className="side-row">
              <span>Modelo</span>
              <strong title={modelTitle}>
                {modelProvider ? `${modelProvider} · ${modelName}` : model}
              </strong>
            </div>
            <div className="side-row">
              <span>Creatividad</span>
              <strong>{TEMPERATURES.find((t) => t.value === temperature)?.label}</strong>
            </div>
            <div className="side-row">
              <span>Respuesta</span>
              <strong>{LENGTHS.find((l) => l.value === maxTokens)?.label}</strong>
            </div>
            <div className="side-row">
              <span>Tools</span>
              <strong>{tools.length || "ninguna"}</strong>
            </div>
            {agent.kind === "custom" && (
              <>
                <div className="side-row">
                  <span>Interacciones</span>
                  <strong>{interactions}</strong>
                </div>
                <div className="side-row">
                  <span>Conocimiento</span>
                  <strong>{knowledgeCount} aprendizajes</strong>
                </div>
              </>
            )}
            {tools.length > 0 && (
              <div className="chips">
                {tools.map((t) => (
                  <span key={t} className="chip">{t}</span>
                ))}
              </div>
            )}
          </div>

          <div className="side-section">
            <div className="side-section-title">
              <Icon name="clock" size={15} /> Rutinas
            </div>
            {routines.length === 0 ? (
              <p className="muted small">Sin rutinas programadas.</p>
            ) : (
              <ul className="routine-list">
                {routines.map((s) => (
                  <li key={s.schedule_id} className={`routine ${s.cancelled ? "is-paused" : ""}`}>
                    <span className="routine-icon">
                      <Icon name="clock" size={15} />
                    </span>
                    <span className="routine-body">
                      <strong>{s.tema.length > 42 ? `${s.tema.slice(0, 42)}…` : s.tema}</strong>
                      <span>{scheduleLabel(s)}</span>
                    </span>
                    <span className={`routine-dot ${s.cancelled ? "paused" : "active"}`} />
                  </li>
                ))}
              </ul>
            )}
            <button
              className="btn btn-ghost btn-sm side-link"
              onClick={() => {
                location.hash = "#/schedules";
              }}
            >
              Gestionar rutinas →
            </button>
          </div>

          <div className="side-section">
            <div className="side-section-title">
              <Icon name="file" size={15} /> Contexto
            </div>
            {agent.kind === "custom" && detail ? (
              <>
                <p className="muted small">
                  Rol, objetivo e instrucciones viven en{" "}
                  <code>agents_custom/{detail.agent_id}.md</code>
                </p>
                <details className="side-md-details">
                  <summary>Ver configuración .md</summary>
                  <pre className="side-md">{detail.md}</pre>
                </details>
                <button
                  className="btn btn-ghost btn-sm side-link"
                  onClick={() => {
                    location.hash = `#/agents?agente=${encodeURIComponent(detail.agent_id)}`;
                  }}
                >
                  <Icon name="edit" size={14} /> Editar configuración
                </button>
              </>
            ) : (
              <p className="muted small">
                {agent.goal || agent.role}. Definido como plantilla del sistema.
              </p>
            )}
          </div>

          <div className="side-foot">
            <span className="dot dot-green" />
            <span className="muted small">Disponible · local</span>
          </div>
        </aside>
      ) : (
        <button
          className="chat-side-rail"
          onClick={toggleSide}
          title="Mostrar panel del agente"
          aria-label="Mostrar panel del agente"
        >
          <Avatar
            seed={agent.id}
            name={agent.name}
            role={agent.role}
            tags={agent.tags}
            size="sm"
          />
          <span className="rail-label">Asistente</span>
          <Icon name="chevron" size={15} className="chevron-left" />
        </button>
      )}
    </div>
  );
}
