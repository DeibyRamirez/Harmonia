import type {
  AgentInstance,
  AgentType,
  ChatAgent,
  ChatMessage,
  ChatProgress,
  ChatResponse,
  CrewExecutionDetail,
  CrewExecutionSummary,
  CustomAgentDetail,
  LlmConfigResponse,
  LlmTestResponse,
  McpRuntimeInfo,
  McpServer,
  McpTool,
  McpToolCallResponse,
  ModelCatalog,
  ServiceConnectionsResponse,
  ServiceTestResponse,
  PipelineInfo,
  PoolJob,
  PoolStats,
  Schedule,
  SystemStats,
  TaskSpec,
} from "./types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

const post = (url: string, body: unknown) =>
  fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const api = {
  // System
  health: () =>
    fetch("/health").then((r) =>
      json<{ status: string; ollama?: Record<string, { status: string }>; database?: unknown }>(r)
    ),
  stats: () => fetch("/stats").then((r) => json<SystemStats>(r)),
  metricsText: () => fetch("/metrics").then((r) => r.text()),

  // Crews
  executions: (params?: { status?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    qs.set("limit", String(params?.limit ?? 50));
    qs.set("offset", String(params?.offset ?? 0));
    return fetch(`/crews/executions?${qs}`).then((r) =>
      json<{ crews: CrewExecutionSummary[]; total: number }>(r)
    );
  },
  execution: (crewId: string) =>
    fetch(`/crews/executions/${crewId}`).then((r) => json<CrewExecutionDetail>(r)),
  deleteExecution: (crewId: string) =>
    fetch(`/crews/executions/${crewId}`, { method: "DELETE" }).then((r) =>
      json<{ crew_id: string; status: string }>(r)
    ),

  // Pool
  poolSubmit: (body: {
    tema: string;
    pipeline: string;
    priority?: number;
    config?: Record<string, unknown>;
  }) => post("/pool/submit", body).then((r) => json<PoolJob>(r)),
  poolJobs: (status?: string) => {
    const qs = new URLSearchParams({ limit: "100" });
    if (status) qs.set("status", status);
    return fetch(`/pool/jobs?${qs}`).then((r) => json<PoolJob[]>(r));
  },
  poolStats: () => fetch("/pool/stats").then((r) => json<PoolStats>(r)),
  poolJob: (jobId: string) =>
    fetch(`/pool/jobs/${jobId}`).then((r) => json<PoolJob>(r)),
  cancelJob: (jobId: string) =>
    fetch(`/pool/jobs/${jobId}`, { method: "DELETE" }).then((r) =>
      json<{ job_id: string; status: string }>(r)
    ),

  // Schedules
  schedules: () => fetch("/schedules").then((r) => json<Schedule[]>(r)),
  createSchedule: (body: Record<string, unknown>) =>
    post("/schedules", body).then((r) => json<Schedule>(r)),
  cancelSchedule: (id: string) =>
    fetch(`/schedules/${id}`, { method: "DELETE" }).then((r) =>
      json<{ schedule_id: string; status: string }>(r)
    ),

  // Agents
  agentTypes: () =>
    fetch("/agents/types").then((r) => json<Record<string, AgentType>>(r)),
  agentInstances: () =>
    fetch("/agents/instances").then((r) =>
      json<{ agents: AgentInstance[]; total: number }>(r)
    ),
  createAgent: (body: Record<string, unknown>) =>
    post("/agents/instances", body).then((r) => json<AgentInstance>(r)),

  // Custom agents (.md) + chat
  customAgents: () =>
    fetch("/agents/custom").then((r) => json<ChatAgent[]>(r)),
  createCustomAgent: (body: {
    name: string;
    context: string;
    model?: string;
    use_ai?: boolean;
  }) => post("/agents/custom", body).then((r) => json<CustomAgentDetail>(r)),
  customAgent: (agentId: string) =>
    fetch(`/agents/custom/${encodeURIComponent(agentId)}`).then((r) =>
      json<CustomAgentDetail>(r)
    ),
  updateCustomAgent: (agentId: string, md: string) =>
    fetch(`/agents/custom/${encodeURIComponent(agentId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ md }),
    }).then((r) => json<CustomAgentDetail>(r)),
  deleteCustomAgent: (agentId: string) =>
    fetch(`/agents/custom/${encodeURIComponent(agentId)}`, {
      method: "DELETE",
    }).then((r) => json<{ agent_id: string; status: string }>(r)),
  consolidateAgent: (agentId: string, model?: string) =>
    post(`/agents/custom/${encodeURIComponent(agentId)}/consolidate`, {
      model: model ?? null,
    }).then((r) => json<CustomAgentDetail>(r)),

  // LLM providers (local + cloud)
  llmConfig: () => fetch("/llm/config").then((r) => json<LlmConfigResponse>(r)),
  llmModels: (force = false) =>
    fetch(`/llm/models${force ? "?force=true" : ""}`).then((r) =>
      json<ModelCatalog>(r)
    ),
  updateLlmConfig: (body: {
    profiles?: Record<string, Record<string, unknown>>;
    connections?: Record<string, Record<string, unknown>>;
  }) =>
    fetch("/llm/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<LlmConfigResponse>(r)),
  testLlm: (body: Record<string, unknown>) =>
    post("/llm/test", body).then((r) => json<LlmTestResponse>(r)),
  resetLlmConfig: () =>
    post("/llm/reset", {}).then((r) => json<LlmConfigResponse>(r)),

  chatHistory: (agentId: string) =>
    fetch(`/agents/chat/${encodeURIComponent(agentId)}`).then((r) =>
      json<ChatMessage[]>(r)
    ),
  chatProgress: (agentId: string) =>
    fetch(`/agents/chat/progress/${encodeURIComponent(agentId)}`).then((r) =>
      json<ChatProgress>(r)
    ),
  sendChat: (body: {
    agent_id: string;
    message: string;
    model?: string;
    temperature?: number;
    max_tokens?: number;
    mentions?: string[];
    media_size?: string;
    media_count?: number;
    media_duration?: number;
  }) => post("/agents/chat", body).then((r) => json<ChatResponse>(r)),
  clearChat: (agentId: string) =>
    fetch(`/agents/chat/${encodeURIComponent(agentId)}`, {
      method: "DELETE",
    }).then((r) => json<{ agent_id: string; cleared: boolean }>(r)),

  // MCP (servidores y tools externas)
  mcpRuntime: () =>
    fetch("/mcp/runtime").then((r) => json<McpRuntimeInfo>(r)),
  mcpServers: () => fetch("/mcp/servers").then((r) => json<McpServer[]>(r)),
  mcpCreateServer: (body: Record<string, unknown>) =>
    post("/mcp/servers", body).then((r) => json<McpServer>(r)),
  mcpUpdateServer: (name: string, body: Record<string, unknown>) =>
    fetch(`/mcp/servers/${encodeURIComponent(name)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<McpServer>(r)),
  mcpDeleteServer: (name: string) =>
    fetch(`/mcp/servers/${encodeURIComponent(name)}`, {
      method: "DELETE",
    }).then((r) => json<{ message: string }>(r)),
  mcpStartServer: (name: string) =>
    post(`/mcp/servers/${encodeURIComponent(name)}/start`, {}).then((r) =>
      json<{ message: string; connected: boolean; tools_count: number }>(r)
    ),
  mcpStopServer: (name: string) =>
    post(`/mcp/servers/${encodeURIComponent(name)}/stop`, {}).then((r) =>
      json<{ message: string; connected: boolean }>(r)
    ),
  mcpRestartServer: (name: string) =>
    post(`/mcp/servers/${encodeURIComponent(name)}/restart`, {}).then((r) =>
      json<{ message: string; connected: boolean; tools_count: number }>(r)
    ),
  mcpTools: () => fetch("/mcp/tools/flat").then((r) => json<McpTool[]>(r)),
  mcpDiscover: (server?: string, force = false) => {
    const qs = new URLSearchParams();
    if (server) qs.set("server", server);
    if (force) qs.set("force", "true");
    return post(`/mcp/discover?${qs}`, {}).then((r) =>
      json<Record<string, unknown>>(r)
    );
  },
  mcpCallTool: (body: { server: string; tool: string; arguments: Record<string, unknown> }) =>
    post("/mcp/tools/call", body).then((r) => json<McpToolCallResponse>(r)),

  // Conexiones a servicios externos
  serviceConnections: () =>
    fetch("/connections").then((r) => json<ServiceConnectionsResponse>(r)),
  updateServiceConnection: (service: string, body: Record<string, unknown>) =>
    fetch(`/connections/${encodeURIComponent(service)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<ServiceConnectionsResponse>(r)),
  resetServiceConnection: (service: string) =>
    fetch(`/connections/${encodeURIComponent(service)}`, {
      method: "DELETE",
    }).then((r) => json<ServiceConnectionsResponse>(r)),
  testServiceConnection: (service: string) =>
    post(`/connections/${encodeURIComponent(service)}/test`, {}).then((r) =>
      json<ServiceTestResponse>(r)
    ),

  // Tasks
  pipelines: () =>
    fetch("/tasks/pipelines").then((r) => json<Record<string, PipelineInfo>>(r)),
  taskSpecs: () =>
    fetch("/tasks/specs").then((r) => json<Record<string, TaskSpec>>(r)),

  // Tools
  tools: () => fetch("/tools").then((r) => json<Array<Record<string, string>>>(r)),
};
