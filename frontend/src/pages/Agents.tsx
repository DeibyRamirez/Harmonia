import { useEffect, useState } from "react";
import { api } from "../api";
import type { AgentType, ChatAgent, CustomAgentDetail, PoolJob } from "../types";
import {
  Avatar,
  EmptyState,
  ErrorBanner,
  Spinner,
  StatusPill,
  relativeTime,
} from "../ui";
import { Icon } from "../icons";
import { useLlmProfiles } from "../useLlmProfiles";

const MODELS = ["fast", "reasoning", "code"];

const CONTEXT_PLACEHOLDER = `Ej: Quiero un agente experto en análisis de datos para mi negocio.
Debe leer exports de ventas, detectar tendencias, explicar métricas en lenguaje
claro y proponer acciones concretas. Responde en español, con tablas cuando aporten.`;

function openChat(agentId: string) {
  location.hash = `#/chat/${encodeURIComponent(agentId)}`;
}

/** Reemplaza (o añade) la línea `tools:` del frontmatter YAML. */
function setFrontmatterTools(md: string, tools: string[]): string {
  const lines = md.split(/\r?\n/);
  if (lines[0]?.trim() !== "---") return md;
  const end = lines.findIndex((line, index) => index > 0 && line.trim() === "---");
  if (end < 0) return md;
  const front = lines.slice(1, end);
  const value = `tools: [${tools.join(", ")}]`;
  const index = front.findIndex((line) => /^tools\s*:/.test(line));
  if (index >= 0) front[index] = value;
  else front.push(value);
  return ["---", ...front, "---", ...lines.slice(end + 1)].join("\n");
}

export function Agents() {
  const [custom, setCustom] = useState<ChatAgent[]>([]);
  const [types, setTypes] = useState<Record<string, AgentType>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Formulario de creación
  const [name, setName] = useState("");
  const [context, setContext] = useState("");
  const [model, setModel] = useState("reasoning");
  const [useAi, setUseAi] = useState(true);
  const [creating, setCreating] = useState(false);

  // Editor del .md
  const [selected, setSelected] = useState<CustomAgentDetail | null>(null);
  const [mdDraft, setMdDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [consolidating, setConsolidating] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [toolCatalog, setToolCatalog] = useState<Array<Record<string, string>>>([]);
  const llmProfiles = useLlmProfiles();

  // Ejecutar tarea en el pool (crew de 1 agente)
  const [taskText, setTaskText] = useState("");
  const [taskModel, setTaskModel] = useState("reasoning");
  const [taskUseTools, setTaskUseTools] = useState(false);
  const [taskBusy, setTaskBusy] = useState(false);
  const [taskJob, setTaskJob] = useState<PoolJob | null>(null);
  const [taskJobAgent, setTaskJobAgent] = useState<string | null>(null);

  // Pipeline multi-agente con varios .md
  const [pipelineSteps, setPipelineSteps] = useState<
    Array<{ agent_id: string; task: string; model: string }>
  >([]);
  const [pipelineBusy, setPipelineBusy] = useState(false);
  const [pipelineJob, setPipelineJob] = useState<PoolJob | null>(null);

  const load = async () => {
    const [c, t] = await Promise.allSettled([api.customAgents(), api.agentTypes()]);
    if (c.status === "fulfilled") setCustom(c.value);
    if (t.status === "fulfilled") setTypes(t.value);
    const failed = [c, t].find((r) => r.status === "rejected");
    setError(
      failed && failed.status === "rejected"
        ? failed.reason instanceof Error
          ? failed.reason.message
          : String(failed.reason)
        : null
    );
  };

  useEffect(() => {
    load();
    api
      .tools()
      .then((catalog) =>
        setToolCatalog(
          [...catalog].sort((a, b) => {
            if (a.category === b.category) return a.name.localeCompare(b.name);
            if (a.category === "integrations") return -1;
            if (b.category === "integrations") return 1;
            return a.category.localeCompare(b.category);
          })
        )
      )
      .catch(() => undefined);
    // Si llegamos con ?agente=<id> seleccionamos ese .md
    const params = new URLSearchParams(location.hash.split("?")[1] ?? "");
    const preselect = params.get("agente");
    if (preselect) {
      api
        .customAgent(preselect)
        .then((d) => {
          setSelected(d);
          setMdDraft(d.md);
        })
        .catch(() => undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (selected) setTaskModel(selected.model);
  }, [selected?.agent_id, selected?.model]);

  useEffect(() => {
    if (!taskJob || !taskJobAgent) return;
    if (selected?.agent_id !== taskJobAgent) return;
    if (!["pending", "running"].includes(taskJob.status)) return;

    let alive = true;
    const timer = window.setInterval(async () => {
      try {
        const job = await api.poolJob(taskJob.job_id);
        if (!alive) return;
        setTaskJob(job);
        if (["completed", "failed", "cancelled"].includes(job.status)) {
          window.clearInterval(timer);
          const updated = await api.customAgent(taskJobAgent);
          if (!alive) return;
          setSelected((current) =>
            current?.agent_id === taskJobAgent ? updated : current
          );
          setMdDraft(updated.md);
          setNotice(
            job.status === "completed"
              ? `Tarea completada. El perfil .md de ${updated.name} se actualizó.`
              : `La tarea terminó con estado ${job.status}. Revisa el detalle en Pool.`
          );
          window.dispatchEvent(new Event("agentes:changed"));
          await load();
        }
      } catch {
        /* reintenta en el siguiente tick */
      }
    }, 5000);

    return () => {
      alive = false;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskJob?.job_id, taskJob?.status, taskJobAgent, selected?.agent_id]);

  useEffect(() => {
    if (!pipelineJob) return;
    if (!["pending", "running"].includes(pipelineJob.status)) return;

    let alive = true;
    const timer = window.setInterval(async () => {
      try {
        const job = await api.poolJob(pipelineJob.job_id);
        if (!alive) return;
        setPipelineJob(job);
        if (["completed", "failed", "cancelled"].includes(job.status)) {
          window.clearInterval(timer);
          setNotice(
            job.status === "completed"
              ? "Pipeline completado. Los perfiles .md de los agentes se actualizaron."
              : `El pipeline terminó con estado ${job.status}. Revisa el detalle en Pool.`
          );
          await load();
          window.dispatchEvent(new Event("agentes:changed"));
        }
      } catch {
        /* reintenta en el siguiente tick */
      }
    }, 5000);

    return () => {
      alive = false;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pipelineJob?.job_id, pipelineJob?.status]);

  const openDetail = async (agentId: string) => {
    setLoadingDetail(true);
    setError(null);
    setTaskJob(null);
    setTaskJobAgent(null);
    setTaskText("");
    try {
      const d = await api.customAgent(agentId);
      setSelected(d);
      setMdDraft(d.md);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingDetail(false);
    }
  };

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !context.trim() || creating) return;
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await api.createCustomAgent({
        name: name.trim(),
        context: context.trim(),
        model,
        use_ai: useAi,
      });
      setSelected(created);
      setMdDraft(created.md);
      setNotice(
        `Agente «${created.name}» creado. Configuración guardada en agents_custom/${created.agent_id}.md`
      );
      setName("");
      setContext("");
      window.dispatchEvent(new Event("agentes:changed"));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setCreating(false);
    }
  };

  const save = async () => {
    if (!selected || saving) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await api.updateCustomAgent(selected.agent_id, mdDraft);
      setSelected(saved);
      setMdDraft(saved.md);
      setNotice(`Cambios guardados en ${saved.agent_id}.md`);
      window.dispatchEvent(new Event("agentes:changed"));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const toggleTool = (name: string) => {
    if (!selected) return;
    const next = new Set(selected.tools);
    if (next.has(name)) next.delete(name);
    else next.add(name);
    const tools = Array.from(next);
    setMdDraft((current) => setFrontmatterTools(current, tools));
    setSelected((current) => (current ? { ...current, tools } : current));
    setNotice("Tools actualizadas en el editor. Guarda el .md para aplicarlas.");
  };

  const consolidate = async () => {
    if (!selected || consolidating) return;
    setConsolidating(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.consolidateAgent(selected.agent_id, selected.model);
      setSelected(updated);
      setMdDraft(updated.md);
      setNotice(
        `Conocimiento consolidado: ${updated.knowledge_count} aprendizajes guardados en el .md.`
      );
      window.dispatchEvent(new Event("agentes:changed"));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setConsolidating(false);
    }
  };

  const exportMd = () => {
    if (!selected) return;
    const blob = new Blob([mdDraft], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${selected.agent_id}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setNotice(`Perfil exportado: ${selected.agent_id}.md`);
  };

  const runTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !taskText.trim() || taskBusy) return;
    setTaskBusy(true);
    setError(null);
    setNotice(null);
    setTaskJob(null);
    setTaskJobAgent(selected.agent_id);
    try {
      const config: Record<string, unknown> = {
        custom_agent_id: selected.id,
        custom_model: taskModel,
        verbose: false,
      };
      if (!taskUseTools) config.custom_tools = [];

      const job = await api.poolSubmit({
        tema: taskText.trim(),
        pipeline: "custom_agent",
        config,
      });
      setTaskJob(job);
      setNotice(
        `Tarea encolada (job ${job.job_id}). Cuando termine, su perfil .md se actualizará automáticamente.`
      );
      setTaskText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setTaskBusy(false);
    }
  };

  const addPipelineStep = () => {
    setPipelineSteps((current) => [
      ...current,
      {
        agent_id: custom[0]?.id ?? "",
        task: "",
        model: "reasoning",
      },
    ]);
    setNotice(null);
  };

  const updatePipelineStep = (
    index: number,
    patch: Partial<{ agent_id: string; task: string; model: string }>
  ) => {
    setPipelineSteps((current) =>
      current.map((step, i) => (i === index ? { ...step, ...patch } : step))
    );
    setNotice(null);
  };

  const removePipelineStep = (index: number) => {
    setPipelineSteps((current) => current.filter((_, i) => i !== index));
  };

  const runPipeline = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pipelineBusy) return;
    const steps = pipelineSteps.filter(
      (step) => step.agent_id && step.task.trim()
    );
    if (steps.length === 0) {
      setError("Añade al menos un paso con agente y tarea.");
      return;
    }
    setPipelineBusy(true);
    setError(null);
    setNotice(null);
    setPipelineJob(null);
    try {
      const job = await api.poolSubmit({
        tema: steps.map((step) => step.task.trim()).join("\n\n"),
        pipeline: "custom_pipeline",
        config: {
          custom_pipeline: steps.map((step) => ({
            agent_id: step.agent_id,
            task: step.task.trim(),
            model: step.model,
          })),
          verbose: false,
        },
      });
      setPipelineJob(job);
      setNotice(
        `Pipeline encolado (job ${job.job_id}). Cada paso recibe el resultado del anterior.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setPipelineBusy(false);
    }
  };

  const remove = async (agent: ChatAgent) => {
    if (!confirm(`¿Eliminar el agente «${agent.name}» y su conversación?`)) return;
    try {
      await api.deleteCustomAgent(agent.agent_id);
      if (selected?.agent_id === agent.agent_id) {
        setSelected(null);
        setMdDraft("");
      }
      setNotice(`Agente «${agent.name}» eliminado.`);
      window.dispatchEvent(new Event("agentes:changed"));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const builtinEntries = Object.entries(types);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>Agentes</h2>
          <p className="page-sub">
            Crea agentes a partir de un contexto. El sistema diseña su rol, objetivo e
            instrucciones y los guarda como archivo <code>.md</code>.
          </p>
        </div>
        <button className="btn" onClick={() => openChat("builtin:investigador")}>
          <Icon name="chat" size={16} /> Ir al chat
        </button>
      </header>

      <ErrorBanner error={error} />
      {notice && <div className="notice notice-blue">{notice}</div>}

      <div className="agents-layout">
        <section className="panel agent-create-panel">
          <div className="panel-title-row">
            <h3>
              <Icon name="sparkles" size={17} /> Crear agente
            </h3>
            <span className="chip">desde contexto</span>
          </div>

          <form className="run-form" onSubmit={create}>
            <label className="field">
              <span>Nombre</span>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ej: Analista de datos"
                maxLength={80}
                required
              />
            </label>

            <label className="field">
              <span>Contexto y objetivo</span>
              <textarea
                value={context}
                onChange={(e) => setContext(e.target.value)}
                placeholder={CONTEXT_PLACEHOLDER}
                rows={7}
                maxLength={8000}
                required
              />
            </label>

            <label className="field">
              <span>Modelo base</span>
              <select value={model} onChange={(e) => setModel(e.target.value)}>
                {MODELS.map((m) => (
                  <option key={m} value={m}>
                    {m}
                    {llmProfiles[m] ? ` · ${llmProfiles[m].model}` : ""}
                  </option>
                ))}
              </select>
            </label>

            <label className="check">
              <input
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
              />
              <span>Diseñar el rol con la IA local (recomendado)</span>
            </label>

            <button className="btn btn-primary" disabled={creating || !name.trim() || !context.trim()}>
              {creating ? <Spinner /> : <Icon name="sparkles" size={16} />}
              {creating ? "Diseñando agente…" : "Crear agente"}
            </button>

            {creating && (
              <div className="notice notice-blue small">
                El modelo local está redactando rol, goal, backstory e instrucciones.
                En CPU puede tardar <strong>1–2 minutos</strong>. No cierres esta pestaña.
              </div>
            )}

            <p className="muted small">
              Se genera <code>agents_custom/&lt;slug&gt;.md</code> con frontmatter YAML.
              Si el modelo falla, se usa una plantilla válida y editable.
            </p>
          </form>
        </section>

        <div className="agents-main">
          {selected && (
            <section className="panel md-panel">
              <div className="panel-header">
                <div>
                  <h3>
                    <Icon name="file" size={16} /> {selected.agent_id}.md
                  </h3>
                  <p className="muted small">
                    Edita el documento y guarda: el rol del chat se lee del frontmatter.
                  </p>
                </div>
                <div className="toolbar">
                  <button className="btn btn-sm" onClick={() => openChat(selected.id)}>
                    <Icon name="chat" size={15} /> Chatear
                  </button>
                  <button className="btn btn-sm" onClick={exportMd}>
                    <Icon name="file" size={15} /> Exportar .md
                  </button>
                  <button
                    className="btn btn-sm"
                    onClick={consolidate}
                    disabled={consolidating || selected.interactions === 0}
                    title="Destila la bitácora en # Conocimiento con el LLM"
                  >
                    {consolidating ? <Spinner /> : <Icon name="sparkles" size={15} />}
                    Consolidar
                  </button>
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={save}
                    disabled={saving || mdDraft === selected.md}
                  >
                    {saving ? <Spinner /> : <Icon name="check" size={15} />} Guardar
                  </button>
                </div>
              </div>

              <div className="md-meta">
                <Avatar
                  seed={selected.id}
                  name={selected.name}
                  role={selected.role}
                  tags={selected.tags}
                  size="sm"
                />
                <strong>{selected.role}</strong>
                <span className="chip chip-blue">{selected.model}</span>
                <span className="chip">interacciones: {selected.interactions}</span>
                <span className="chip chip-green">
                  {selected.knowledge_count} aprendizajes
                </span>
                <span className={`chip ${selected.auto_learn ? "chip-green" : ""}`}>
                  {selected.auto_learn ? "auto-aprendizaje" : "aprendizaje manual"}
                </span>
                {selected.last_used && (
                  <span className="muted small">última: {relativeTime(selected.last_used)}</span>
                )}
                {selected.tags.map((tag) => (
                  <span key={tag} className="chip">{tag}</span>
                ))}
                <button
                  className="link md-delete"
                  onClick={() => remove(selected)}
                >
                  <Icon name="trash" size={14} /> Eliminar
                </button>
              </div>

              {toolCatalog.length > 0 && (
                <details className="md-tools">
                  <summary>
                    Tools del agente ({selected.tools.length})
                    <span className="muted small">
                      {" "}
                      · locales e integraciones
                    </span>
                  </summary>
                  <div className="tool-picker">
                    {toolCatalog.map((tool) => {
                      const active = selected.tools.includes(tool.name);
                      return (
                        <label
                          key={tool.name}
                          className={`tool-toggle ${active ? "active" : ""}`}
                          title={tool.description || tool.name}
                        >
                          <input
                            type="checkbox"
                            checked={active}
                            onChange={() => toggleTool(tool.name)}
                          />
                          <span>{tool.name}</span>
                          {tool.category === "integrations" && (
                            <span className="tool-category">integración</span>
                          )}
                        </label>
                      );
                    })}
                  </div>
                  <p className="muted small">
                    Las tools de integración necesitan un token en{" "}
                    <strong>Servicios</strong>. Guarda el `.md` antes de ejecutar
                    el crew.
                  </p>
                </details>
              )}

              <textarea
                className="md-editor"
                value={mdDraft}
                onChange={(e) => setMdDraft(e.target.value)}
                spellCheck={false}
                rows={22}
              />
            </section>
          )}

          {selected && (
            <section className="panel agent-task-panel">
              <div className="panel-header">
                <div>
                  <h3>
                    <Icon name="send" size={16} /> Ejecutar tarea con {selected.name}
                  </h3>
                  <p className="muted small">
                    Crew de 1 agente con su perfil <code>.md</code>. Al terminar, el
                    resultado se registra en su bitácora y contadores.
                  </p>
                </div>
                <span className="chip chip-blue">custom_agent</span>
              </div>

              <form className="run-form" onSubmit={runTask}>
                <label className="field">
                  <span>Tarea / objetivo</span>
                  <textarea
                    rows={4}
                    value={taskText}
                    onChange={(e) => setTaskText(e.target.value)}
                    placeholder={`Ej: Prepara el acta de la última reunión y extrae decisiones, responsables y fechas.`}
                    required
                  />
                </label>

                <div className="form-row form-row-end">
                  <label className="field">
                    <span>Modelo</span>
                    <select
                      value={taskModel}
                      onChange={(e) => setTaskModel(e.target.value)}
                    >
                      {["fast", "reasoning", "code"].map((m) => (
                        <option key={m} value={m}>
                          {m}
                          {llmProfiles[m] ? ` · ${llmProfiles[m].model}` : ""}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="check">
                    <input
                      type="checkbox"
                      checked={taskUseTools}
                      disabled={selected.tools.length === 0}
                      onChange={(e) => setTaskUseTools(e.target.checked)}
                    />
                    <span>Usar tools del perfil ({selected.tools.length})</span>
                  </label>

                  <button
                    className="btn btn-primary"
                    disabled={taskBusy || !taskText.trim()}
                  >
                    {taskBusy ? <Spinner /> : <Icon name="send" size={15} />}
                    Ejecutar en pool
                  </button>
                </div>

                {selected.tools.length > 0 && !taskUseTools && (
                  <p className="muted small">
                    Tools desactivadas por defecto: con modelos 3B el formato ReAct
                    puede fallar. Actívalas si tu modelo las soporta.
                  </p>
                )}

                {taskJob && (
                  <div
                    className={
                      taskJob.status === "failed" ? "error-banner" : "notice notice-blue"
                    }
                  >
                    Job <code>{taskJob.job_id}</code>{" "}
                    <StatusPill status={taskJob.status} />{" "}
                    <button
                      type="button"
                      className="link"
                      onClick={() => {
                        location.hash = "#/pool";
                      }}
                    >
                      Ver en Pool →
                    </button>
                  </div>
                )}

                {taskJob?.status === "completed" && taskJob.result && (
                  <pre className="result-block small">
                    {JSON.stringify(taskJob.result, null, 2)}
                  </pre>
                )}
              </form>
            </section>
          )}

          <section className="panel">
            <div className="panel-header">
              <div>
                <h3>
                  <Icon name="crews" size={17} /> Pipeline multi-agente
                </h3>
                <p className="muted small">
                  Encadena varios agentes `.md`: cada paso recibe el contexto del
                  anterior. Se ejecuta en el pool y actualiza los perfiles.
                </p>
              </div>
              <span className="chip chip-purple">custom_pipeline</span>
            </div>

            <form className="run-form" onSubmit={runPipeline}>
              {pipelineSteps.length === 0 ? (
                <EmptyState>
                  Añade pasos con <strong>Añadir paso</strong> para encadenar tus
                  agentes. Ejemplo: analista → redactor → revisor.
                </EmptyState>
              ) : (
                <div className="pipeline-steps">
                  {pipelineSteps.map((step, index) => (
                    <div className="pipeline-step" key={index}>
                      <span className="pipeline-index">{index + 1}</span>
                      <label className="field">
                        <span>Agente</span>
                        <select
                          value={step.agent_id}
                          onChange={(e) =>
                            updatePipelineStep(index, {
                              agent_id: e.target.value,
                            })
                          }
                        >
                          <option value="">Elegir agente…</option>
                          {custom.map((agent) => (
                            <option key={agent.id} value={agent.id}>
                              {agent.name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="field">
                        <span>Modelo</span>
                        <select
                          value={step.model}
                          onChange={(e) =>
                            updatePipelineStep(index, { model: e.target.value })
                          }
                        >
                          {MODELS.map((m) => (
                            <option key={m} value={m}>
                              {m}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="field grow">
                        <span>Tarea del paso</span>
                        <textarea
                          rows={2}
                          value={step.task}
                          onChange={(e) =>
                            updatePipelineStep(index, { task: e.target.value })
                          }
                          placeholder="Ej: Extrae decisiones y responsables del acta."
                          required
                        />
                      </label>
                      <button
                        type="button"
                        className="icon-btn danger"
                        title="Quitar paso"
                        onClick={() => removePipelineStep(index)}
                      >
                        <Icon name="trash" size={15} />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="form-row">
                <button
                  type="button"
                  className="btn"
                  onClick={addPipelineStep}
                  disabled={custom.length === 0}
                >
                  <Icon name="plus" size={14} /> Añadir paso
                </button>
                <button
                  className="btn btn-primary"
                  disabled={pipelineBusy || pipelineSteps.length === 0}
                >
                  {pipelineBusy ? <Spinner /> : <Icon name="send" size={15} />}
                  Ejecutar pipeline
                </button>
              </div>

              {pipelineJob && (
                <div
                  className={
                    pipelineJob.status === "failed"
                      ? "error-banner"
                      : "notice notice-blue"
                  }
                >
                  Job <code>{pipelineJob.job_id}</code>{" "}
                  <StatusPill status={pipelineJob.status} />{" "}
                  <button
                    type="button"
                    className="link"
                    onClick={() => {
                      location.hash = "#/pool";
                    }}
                  >
                    Ver en Pool →
                  </button>
                </div>
              )}

              {pipelineJob?.status === "completed" && pipelineJob.result && (
                <pre className="result-block small">
                  {JSON.stringify(pipelineJob.result, null, 2)}
                </pre>
              )}
            </form>
          </section>

          <section className="panel">
            <div className="panel-header">
              <h3>
                <Icon name="bot" size={17} /> Mis agentes ({custom.length})
              </h3>
              <button className="btn btn-sm" onClick={load}>
                <Icon name="refresh" size={14} /> Actualizar
              </button>
            </div>

            {loadingDetail && <Spinner />}

            {custom.length === 0 ? (
              <EmptyState>
                Todavía no creaste agentes. Usa el formulario de la izquierda y cuéntanos
                qué necesitas: el sistema arma su configuración.
              </EmptyState>
            ) : (
              <div className="agent-list">
                {custom.map((a) => (
                  <article
                    key={a.id}
                    className={`agent-list-item ${selected?.agent_id === a.agent_id ? "active" : ""}`}
                  >
                    <Avatar seed={a.id} name={a.name} role={a.role} tags={a.tags} size="md" />
                    <div className="agent-list-body">
                      <div className="agent-list-title">
                        <strong>{a.name}</strong>
                        <span className="chip chip-blue">{a.model}</span>
                      </div>
                      <p className="muted small">{a.role}</p>
                      <p className="agent-goal">{a.goal || "Sin goal definido"}</p>
                      <div className="chips">
                        {a.tags.map((tag) => (
                          <span key={tag} className="chip">{tag}</span>
                        ))}
                        {a.tools.length > 0 && (
                          <span className="chip chip-green">{a.tools.length} tools</span>
                        )}
                        <span className="chip">{(a.interactions ?? 0)} interacciones</span>
                        <span className="chip chip-purple">
                          {a.knowledge_count ?? 0} aprendizajes
                        </span>
                        {a.last_used && (
                          <span className="chip">última: {relativeTime(a.last_used)}</span>
                        )}
                      </div>
                    </div>
                    <div className="agent-list-actions">
                      <button className="icon-btn" title="Chatear" onClick={() => openChat(a.id)}>
                        <Icon name="chat" size={16} />
                      </button>
                      <button className="icon-btn" title="Ver .md" onClick={() => openDetail(a.agent_id)}>
                        <Icon name="file" size={16} />
                      </button>
                      <button className="icon-btn danger" title="Eliminar" onClick={() => remove(a)}>
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-header">
              <h3>
                <Icon name="agents" size={17} /> Plantillas del sistema
              </h3>
              <span className="muted small">{builtinEntries.length} disponibles</span>
            </div>
            <div className="builtin-grid">
              {builtinEntries.map(([key, t]) => (
                <article key={key} className="builtin-card">
                  <Avatar seed={`builtin:${key}`} name={t.name} role={t.role} tags={t.tags} size="sm" />
                  <div>
                    <strong>{t.role}</strong>
                    <p className="muted small">{t.description}</p>
                    <div className="chips">
                      <span className="chip">{t.default_model}</span>
                      {t.tags.slice(0, 2).map((tag) => (
                        <span key={tag} className="chip">{tag}</span>
                      ))}
                    </div>
                  </div>
                  <button className="icon-btn" title="Chatear" onClick={() => openChat(`builtin:${key}`)}>
                    <Icon name="chat" size={16} />
                  </button>
                </article>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
