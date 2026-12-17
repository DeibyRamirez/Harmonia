export type CrewStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

export interface CrewExecutionSummary {
  crew_id: string;
  tema: string;
  status: CrewStatus;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
}

export interface CrewExecutionDetail {
  crew_id: string;
  tema: string;
  config: unknown;
  status: CrewStatus;
  result: string | null;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  agents: Array<{
    id: string;
    name: string;
    role: string | null;
    task: string | null;
    status: string;
    input: unknown;
    output: unknown;
    error: string | null;
    duration_seconds: number | null;
    tokens: number | null;
    model: string | null;
  }>;
}

export interface SystemStats {
  total_crews?: number;
  completed_crews?: number;
  failed_crews?: number;
  avg_duration_seconds?: number;
  total_agent_executions?: number;
  total_tool_calls?: number;
  mcp_servers?: number;
  mcp_connected?: number;
  pool?: PoolStats;
  scheduler_running?: boolean;
  scheduled_jobs?: number;
  live?: { crews_active: number; agents_active: number };
}

export interface PoolStats {
  max_concurrent: number;
  total_jobs: number;
  queue_size: number;
  by_status: Record<string, number>;
}

export interface PoolJob {
  job_id: string;
  tema: string;
  pipeline: string;
  priority: number;
  status: CrewStatus;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  result?: Record<string, unknown> | null;
}

export interface Schedule {
  schedule_id: string;
  tema: string;
  pipeline: string;
  run_at: string;
  interval_seconds: number | null;
  cron: string | null;
  priority: number;
  max_retries: number;
  retry_backoff_seconds: number;
  last_job_id: string | null;
  runs: number;
  attempts: number;
  cancelled: boolean;
  completed: boolean;
  created_at: string;
}

export interface AgentType {
  key: string;
  name: string;
  role: string;
  description: string;
  tags: string[];
  default_model: string;
  default_tools: string[];
}

export interface AgentInstance {
  instance_id: string;
  agent_type: string;
  role: string;
  model: string;
  tools: string[];
  config: Record<string, unknown>;
}

// ============================================
// Agentes personalizados (.md) + chat
// ============================================
export type AgentActivityStatus =
  | "idle"
  | "typing"
  | "waiting"
  | "done"
  | "error";

export interface ChatAgent {
  id: string;
  agent_id: string;
  kind: "custom" | "builtin";
  name: string;
  role: string;
  description?: string;
  goal?: string;
  model: string;
  tools: string[];
  tags: string[];
  auto_learn?: boolean;
  interactions?: number;
  tasks_completed?: number;
  last_used?: string | null;
  last_channel?: string | null;
  knowledge_updated_at?: string | null;
  knowledge_count?: number;
  updated_at?: string | null;
}

export interface CustomAgentDetail extends ChatAgent {
  kind: "custom";
  md: string;
  body: string;
}

export interface TextBlock {
  type: "text";
  text: string;
}

export interface ImageBlockData {
  type: "image";
  url: string;
  mime?: string;
  alt?: string;
  caption?: string;
  width?: number;
  height?: number;
  size_bytes?: number;
}

export interface VideoBlockData {
  type: "video";
  url: string;
  mime?: string;
  alt?: string;
  caption?: string;
  poster?: string;
  width?: number;
  height?: number;
  duration_seconds?: number;
  size_bytes?: number;
}

export interface AudioBlockData {
  type: "audio";
  url: string;
  mime?: string;
  alt?: string;
  caption?: string;
  duration_seconds?: number;
  size_bytes?: number;
}

export type ContentBlock =
  | TextBlock
  | ImageBlockData
  | VideoBlockData
  | AudioBlockData;

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
  content_blocks?: ContentBlock[];
  modality?: string | null;
  timestamp?: string | null;
  model?: string | null;
  duration_seconds?: number | null;
  agent_id?: string | null;
  agent_name?: string | null;
  direct_call?: boolean;
  from_agent?: string | null;
  from_agent_name?: string | null;
  channel?: string | null;
  call_id?: string | null;
}

export interface DirectReply {
  agent_id: string;
  agent_name: string;
  reply: string;
  content_blocks?: ContentBlock[];
  modality?: string | null;
  model?: string | null;
  model_selection?: string | null;
  duration_seconds?: number | null;
  error?: string | null;
  call_id?: string | null;
}

export interface ChatResponse {
  reply: string;
  content_blocks?: ContentBlock[];
  modality?: string | null;
  model: string;
  model_selection?: string | null;
  agent_id: string;
  duration_seconds: number;
  messages: ChatMessage[];
  direct_replies?: DirectReply[];
  activity_updated: boolean;
}

export interface ChatProgress {
  id?: string | null;
  agent_id: string;
  kind?: string | null;
  model?: string | null;
  active: boolean;
  status: string;
  attempt: number;
  max_attempts: number;
  elapsed_seconds: number;
  idle_seconds: number;
  chunks: number;
  chars_received: number;
  reasoning_chars: number;
  warning?: string | null;
  error?: string | null;
}

// ============================================
// Configuración de proveedores LLM
// ============================================
export interface LlmProfile {
  slot: string;
  provider: string;
  model: string;
  effective_model: string;
  base_url: string;
  temperature: number;
  max_tokens: number;
  timeout: number;
  api_key_set: boolean;
  api_key_hint: string | null;
}

export interface LlmProviderPreset {
  id: string;
  label: string;
  base_url: string;
  requires_key: boolean;
  help: string;
  models: string[];
}

export interface LlmConfigResponse {
  profiles: Record<string, LlmProfile>;
  connections: Record<string, LlmConnection>;
  providers: LlmProviderPreset[];
  config_path: string;
  connections_path?: string;
}

export interface LlmConnection {
  provider: string;
  label: string;
  base_url: string;
  requires_key: boolean;
  api_key_set: boolean;
  api_key_hint: string | null;
  image_endpoint?: string;
  video_endpoint?: string;
}

export interface CatalogModel {
  id: string;
  provider: string;
  model: string;
  label: string;
  kind?: "chat" | "image" | "video" | "audio" | "embedding" | string;
  effective_model?: string;
  source: string;
  slot?: string;
  api_key_set?: boolean;
}

export interface CatalogProviderGroup {
  id: string;
  label: string;
  models: CatalogModel[];
}

export interface ModelCatalog {
  slots: CatalogModel[];
  providers: CatalogProviderGroup[];
  generated_at: number;
}

export interface LlmTestResponse {
  ok: boolean;
  slot: string;
  provider: string;
  model: string;
  latency_seconds: number;
  reply: string;
}

// ============================================
// MCP (servidores y tools externas)
// ============================================
export type McpTransport = "stdio" | "http" | "sse";

export interface McpServer {
  name: string;
  command: string;
  args: string[];
  env: Record<string, string>;
  headers: Record<string, string>;
  transport: McpTransport;
  url: string | null;
  enabled: boolean;
  auto_start: boolean;
  timeout: number;
  connected: boolean;
  tools_count: number;
  last_error: string | null;
}

export interface McpRuntimeInfo {
  node: string | null;
  node_version: string | null;
  npx: string | null;
  ready: boolean;
  platform: string;
  servers_path: string;
  protocol_version?: string;
}

export interface McpTool {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  server: string;
  full_name: string;
  category?: string;
  crewai_tool_name?: string;
}

export interface McpToolCallResponse {
  server: string;
  tool: string;
  result: unknown;
}

// ============================================
// Conexiones a servicios externos
// ============================================
export interface ServiceConnection {
  id: string;
  service: string;
  label: string;
  description: string;
  base_url: string;
  auth_type: string;
  auth_header: string;
  requires_key: boolean;
  test_path: string;
  test_params: Record<string, string>;
  tools: string[];
  help: string;
  enabled: boolean;
  api_key_set: boolean;
  api_key_hint: string | null;
  headers: Record<string, string>;
  updated_at: string | null;
}

export interface ServiceConnectionsResponse {
  connections: Record<string, ServiceConnection>;
  services: Array<Record<string, unknown>>;
  path: string;
}

export interface ServiceTestResponse {
  ok: boolean;
  status_code: number | null;
  latency_seconds: number;
  preview?: string;
  error?: string;
}

export interface PipelineInfo {
  name: string;
  steps: number;
  agents: string[];
  tasks: string[];
}

export interface TaskSpec {
  name: string;
  description: string;
  expected_output: string;
  agent_role: string;
  agent_name: string | null;
  context_tasks: string[];
  priority: string;
  timeout_seconds: number;
  output_format: string;
  output_file: string | null;
  tags: string[];
}

export interface WsEvent {
  type: "event" | "welcome" | "subscribed" | "pong" | "status" | "error";
  topic?: string;
  payload?: Record<string, unknown>;
  event_id?: string;
  correlation_id?: string | null;
  timestamp?: string;
  client_id?: string;
  message?: string;
}
