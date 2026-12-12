import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { useWebSocket } from "./useWebSocket";
import { Dashboard } from "./pages/Dashboard";
import { Crews } from "./pages/Crews";
import { Pool } from "./pages/Pool";
import { Schedules } from "./pages/Schedules";
import { Agents } from "./pages/Agents";
import { Tasks } from "./pages/Tasks";
import { MetricsPage } from "./pages/MetricsPage";
import { Live } from "./pages/Live";
import { Chat } from "./pages/Chat";
import { Connections } from "./pages/Connections";
import { Mcp } from "./pages/Mcp";
import { Settings } from "./pages/Settings";
import { Icon } from "./icons";
import type { IconName } from "./icons";
import { Avatar } from "./ui";
import type { AgentActivityStatus, ChatAgent } from "./types";
import { getProfileName } from "./profile";
import harmoniaIcon from "./assets/harmonia-icon.png";

const TABS: Array<{ key: string; label: string; icon: IconName }> = [
  { key: "chat", label: "Chat", icon: "chat" },
  { key: "dashboard", label: "Dashboard", icon: "dashboard" },
  { key: "crews", label: "Crews", icon: "crews" },
  { key: "pool", label: "Pool", icon: "pool" },
  { key: "schedules", label: "Rutinas", icon: "clock" },
  { key: "agents", label: "Agentes", icon: "agents" },
  { key: "tasks", label: "Tareas", icon: "tasks" },
  { key: "metrics", label: "Métricas", icon: "metrics" },
  { key: "mcp", label: "MCP", icon: "server" },
  { key: "connections", label: "Servicios", icon: "plug" },
  { key: "live", label: "En vivo", icon: "live" },
  { key: "settings", label: "Configuración", icon: "sliders" },
];

type TabKey =
  | "chat"
  | "dashboard"
  | "crews"
  | "pool"
  | "schedules"
  | "agents"
  | "tasks"
  | "metrics"
  | "mcp"
  | "connections"
  | "live"
  | "settings";

interface Route {
  tab: TabKey;
  agentId: string | null;
}

interface AgentActivity {
  status: AgentActivityStatus;
  at: number;
}

function readRoute(): Route {
  const raw = location.hash.replace(/^#\/?/, "").split("?")[0];
  const [key, ...rest] = raw.split("/");
  const tab = (TABS.find((t) => t.key === key)?.key ?? "chat") as TabKey;
  const idPart = rest.join("/");
  let agentId: string | null = null;
  if (idPart) {
    try {
      agentId = decodeURIComponent(idPart);
    } catch {
      agentId = idPart;
    }
  }
  return { tab, agentId };
}

function readLastAgent(): string | null {
  try {
    return localStorage.getItem("sistema_agentes.last_agent");
  } catch {
    return null;
  }
}

export default function App() {
  const [route, setRoute] = useState<Route>(readRoute());
  const [agents, setAgents] = useState<ChatAgent[]>([]);
  const [health, setHealth] = useState<string>("...");
  const [search, setSearch] = useState("");
  const [lastAgent, setLastAgent] = useState<string | null>(readLastAgent);
  const [profileOpen, setProfileOpen] = useState(false);
  const [profileName, setProfileName] = useState(getProfileName);
  const [agentActivity, setAgentActivity] = useState<Record<string, AgentActivity>>({});
  const activityTimers = useRef<Record<string, number>>({});
  const { connected, events, clear } = useWebSocket();

  const markAgentActivity = useCallback(
    (id: string, status: AgentActivityStatus) => {
      if (!id) return;
      const at = Date.now();
      setAgentActivity((prev) => ({ ...prev, [id]: { status, at } }));
      if (activityTimers.current[id]) {
        window.clearTimeout(activityTimers.current[id]);
        delete activityTimers.current[id];
      }
      if (status === "done" || status === "error") {
        activityTimers.current[id] = window.setTimeout(() => {
          setAgentActivity((prev) =>
            prev[id]?.at === at ? { ...prev, [id]: { ...prev[id], status: "idle" } } : prev
          );
          delete activityTimers.current[id];
        }, 5000);
      }
    },
    []
  );

  useEffect(
    () => () => {
      Object.values(activityTimers.current).forEach((timer) =>
        window.clearTimeout(timer)
      );
    },
    []
  );

  // Refleja en el sidebar las llamadas directas aunque la petición HTTP
  // se haya iniciado desde otra pestaña o proceso.
  useEffect(() => {
    const latest = events[0];
    if (!latest) return;
    const payload = (latest.payload ?? {}) as Record<string, unknown>;
    const from = typeof payload.from === "string" ? payload.from : "";
    const to = typeof payload.to === "string" ? payload.to : "";
    if (latest.topic === "agent.call.started") {
      if (from) markAgentActivity(from, "waiting");
      if (to) markAgentActivity(to, "typing");
    } else if (latest.topic === "agent.call.completed") {
      if (from) markAgentActivity(from, "done");
      if (to) markAgentActivity(to, "done");
    } else if (latest.topic === "agent.call.failed") {
      if (from) markAgentActivity(from, "error");
      if (to) markAgentActivity(to, "error");
    }
  }, [events, markAgentActivity]);

  useEffect(() => {
    const onHash = () => {
      setRoute(readRoute());
      setProfileOpen(false);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    const onProfile = () => setProfileName(getProfileName());
    window.addEventListener("profile:changed", onProfile);
    return () => window.removeEventListener("profile:changed", onProfile);
  }, []);

  useEffect(() => {
    if (!profileOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setProfileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [profileOpen]);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const h = await api.health();
        if (alive) setHealth(h.status);
      } catch {
        if (alive) setHealth("offline");
      }
    };
    poll();
    const t = window.setInterval(poll, 20000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  const loadAgents = async () => {
    const [c, t] = await Promise.allSettled([api.customAgents(), api.agentTypes()]);
    const custom: ChatAgent[] =
      c.status === "fulfilled"
        ? c.value.map((a) => ({ ...a, kind: "custom" as const }))
        : [];
    const builtin: ChatAgent[] =
      t.status === "fulfilled"
        ? Object.entries(t.value).map(([key, v]) => ({
            id: `builtin:${key}`,
            agent_id: key,
            kind: "builtin" as const,
            name: v.role,
            role: v.role,
            description: v.description,
            goal: v.description,
            model: v.default_model,
            tools: v.default_tools,
            tags: v.tags,
          }))
        : [];
    setAgents([...custom, ...builtin]);
  };

  useEffect(() => {
    loadAgents();
    const t = window.setInterval(loadAgents, 20000);
    const onChanged = () => loadAgents();
    window.addEventListener("agentes:changed", onChanged);
    return () => {
      window.clearInterval(t);
      window.removeEventListener("agentes:changed", onChanged);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const resolvedAgentId = useMemo(() => {
    if (route.agentId && agents.some((a) => a.id === route.agentId)) {
      return route.agentId;
    }
    if (lastAgent && agents.some((a) => a.id === lastAgent)) return lastAgent;
    return agents[0]?.id ?? null;
  }, [route.agentId, agents, lastAgent]);

  const filteredAgents = useMemo(() => {
    const q = search.trim().toLowerCase();
    const matches = q
      ? agents.filter((a) =>
          `${a.name} ${a.role} ${a.description ?? ""} ${a.tags.join(" ")}`
            .toLowerCase()
            .includes(q)
        )
      : [...agents];
    // El último agente con actividad sube al principio; el resto conserva
    // el orden original hasta que interactúe.
    return matches.sort(
      (a, b) =>
        (agentActivity[b.id]?.at ?? 0) - (agentActivity[a.id]?.at ?? 0)
    );
  }, [agents, search, agentActivity]);

  const navigate = (tab: TabKey, agentId?: string) => {
    const nextHash = agentId
      ? `#/${tab}/${encodeURIComponent(agentId)}`
      : `#/${tab}`;
    if (location.hash !== nextHash) location.hash = nextHash;
    setRoute({ tab, agentId: agentId ?? null });
  };

  const selectAgent = (id: string) => {
    try {
      localStorage.setItem("sistema_agentes.last_agent", id);
    } catch {
      /* almacenamiento no disponible */
    }
    setLastAgent(id);
    markAgentActivity(id, "idle");
    navigate("chat", id);
  };

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <img className="brand-mark" src={harmoniaIcon} alt="" aria-hidden="true" />
          <div>
            <div className="brand-title">Harmonia</div>
            <div className="brand-sub">[ SISTEMA AGENTES // LOCAL ]</div>
          </div>
        </div>

        <label className="sidebar-search">
          <Icon name="search" size={15} />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar asistentes"
            aria-label="Buscar asistentes"
          />
        </label>

        <div className="side-section-head">
          <span className="section-label">Asistentes</span>
          <button
            className="icon-btn sm"
            title="Crear agente"
            onClick={() => navigate("agents")}
          >
            <Icon name="plus" size={15} />
          </button>
        </div>

        <div className="assistants">
          {filteredAgents.map((a) => {
            const activity = agentActivity[a.id];
            const status =
              activity && activity.status !== "idle" ? activity.status : null;
            const statusLabel =
              status === "typing"
                ? "escribiendo…"
                : status === "waiting"
                  ? "esperando respuesta…"
                  : status === "done"
                    ? "terminó"
                    : status === "error"
                      ? "error"
                      : null;
            return (
              <button
                key={a.id}
                className={`assistant-item ${
                  route.tab === "chat" && resolvedAgentId === a.id ? "active" : ""
                } ${status ? `agent-${status}` : ""}`}
                onClick={() => selectAgent(a.id)}
                title={`${a.name} · ${a.role}`}
              >
                <Avatar seed={a.id} name={a.name} role={a.role} tags={a.tags} size="md" />
                <span className="assistant-body">
                  <span className="assistant-top">
                    <strong>{a.name}</strong>
                    {a.kind === "custom" && <span className="mini-tag">md</span>}
                  </span>
                  {statusLabel ? (
                    <span className={`assistant-preview agent-activity is-${status}`}>
                      <span className={`agent-status-dot ${status}`} />
                      {statusLabel}
                    </span>
                  ) : (
                    <span className="assistant-preview">{a.description || a.role}</span>
                  )}
                </span>
              </button>
            );
          })}
          {filteredAgents.length === 0 && (
            <div className="assistant-empty muted small">Sin resultados</div>
          )}
        </div>

        <div className="sidebar-footer">
          <div className="status-line">
            <span
              className={`dot ${
                health === "healthy"
                  ? "dot-green"
                  : health === "degraded"
                  ? "dot-amber"
                  : "dot-red"
              }`}
            />
            <span className="status-text">
              API // {health === "healthy" ? "ONLINE" : health.toUpperCase()}
            </span>
            <span
              className={`status-bars ${
                health === "healthy" ? "on" : "off"
              }`}
              aria-hidden="true"
            />
          </div>
          <div className="status-line">
            <span className={`dot ${connected ? "dot-green" : "dot-red"}`} />
            <span className="status-text">
              WS // {connected ? "CONNECTED" : "OFFLINE"}
            </span>
            <span
              className={`status-bars ${connected ? "on" : "off"}`}
              aria-hidden="true"
            />
          </div>

          <button
            className={`profile-trigger ${profileOpen ? "open" : ""}`}
            onClick={() => setProfileOpen((open) => !open)}
            aria-expanded={profileOpen}
            aria-haspopup="menu"
            title="Menú del sistema"
          >
            <Avatar seed="local-user" name={profileName} size="sm" />
            <span className="profile-trigger-text">
              <strong>{profileName}</strong>
              <span>Sistema y configuración</span>
            </span>
            <Icon
              name="chevron"
              size={15}
              className={`profile-chevron ${profileOpen ? "open" : ""}`}
            />
          </button>

          {profileOpen && (
            <>
              <div
                className="profile-backdrop"
                onClick={() => setProfileOpen(false)}
              />
              <div className="profile-menu" role="menu">
                <div className="profile-menu-head">
                  <Avatar seed="local-user" name={profileName} size="md" />
                  <div>
                    <strong>{profileName}</strong>
                    <span>127.0.0.1 · local</span>
                  </div>
                  <span className="chip chip-green">conectado</span>
                </div>

                <div className="profile-menu-label">Sistema</div>
                <div className="profile-menu-nav">
                  {TABS.filter((t) => t.key !== "chat").map((t) => (
                    <button
                      key={t.key}
                      role="menuitem"
                      className={`profile-menu-item ${
                        route.tab === t.key ? "active" : ""
                      }`}
                      onClick={() => {
                        navigate(t.key as TabKey);
                        setProfileOpen(false);
                      }}
                    >
                      <span className="profile-menu-icon">
                        <Icon name={t.icon} size={16} />
                      </span>
                      {t.label}
                      {t.key === "live" && events.length > 0 && (
                        <span className="nav-badge">
                          {events.length > 99 ? "99+" : events.length}
                        </span>
                      )}
                      {t.key === "live" && (
                        <span className={`live-dot ${connected ? "on" : "off"}`} />
                      )}
                    </button>
                  ))}
                </div>

                <div className="profile-menu-footer">
                  <span className={`dot ${connected ? "dot-green" : "dot-red"}`} />
                  <span className="muted small">
                    {connected ? "WebSocket conectado" : "WebSocket desconectado"}
                  </span>
                </div>
              </div>
            </>
          )}
        </div>
      </aside>

      <main className={`main ${route.tab === "chat" ? "main-chat" : ""}`}>
        {route.tab === "chat" && (
          <Chat
            agentId={resolvedAgentId}
            agents={agents}
            onSelectAgent={selectAgent}
            onCreateAgent={() => navigate("agents")}
            onAgentActivity={markAgentActivity}
          />
        )}
        {route.tab === "dashboard" && <Dashboard events={events} />}
        {route.tab === "crews" && <Crews />}
        {route.tab === "pool" && <Pool />}
        {route.tab === "schedules" && <Schedules />}
        {route.tab === "agents" && <Agents />}
        {route.tab === "tasks" && <Tasks />}
        {route.tab === "metrics" && <MetricsPage />}
        {route.tab === "mcp" && <Mcp />}
        {route.tab === "connections" && <Connections />}
        {route.tab === "live" && <Live events={events} connected={connected} clear={clear} />}
        {route.tab === "settings" && <Settings />}
      </main>
    </div>
  );
}
