import { useState } from "react";
import { api } from "../api";
import type { PipelineInfo, PoolJob } from "../types";
import { ErrorBanner, Spinner } from "../ui";
import { useLlmProfiles } from "../useLlmProfiles";

const MODEL_KEYS = ["fast", "reasoning", "code"];

export function RunCrewForm({
  pipelines,
  onSubmitted,
}: {
  pipelines: Record<string, PipelineInfo>;
  onSubmitted?: (job: PoolJob) => void;
}) {
  const pipelineNames = Object.keys(pipelines);
  const ready = pipelineNames.length > 0;
  const [tema, setTema] = useState("");
  const [pipeline, setPipeline] = useState(pipelineNames[0] ?? "standard");
  const [model, setModel] = useState("reasoning");
  const [noTools, setNoTools] = useState(true);
  const [useMcp, setUseMcp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<PoolJob | null>(null);
  const llmProfiles = useLlmProfiles();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tema.trim()) return;
    setBusy(true);
    setError(null);
    setJob(null);
    try {
      const config: Record<string, unknown> = {
        verbose: false,
        use_mcp: useMcp,
      };
      if (noTools) {
        config.agent_tools = Object.fromEntries(
          ["investigador", "redactor", "revisor_codigo", "planificador", "arquitecto", "tester"].map(
            (k) => [k, []]
          )
        );
      }
      if (model) {
        config.agent_models = Object.fromEntries(
          ["investigador", "redactor", "revisor_codigo", "planificador", "arquitecto", "tester"].map(
            (k) => [k, model]
          )
        );
      }
      const created = await api.poolSubmit({ tema: tema.trim(), pipeline, config });
      setJob(created);
      setTema("");
      onSubmitted?.(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="run-form" onSubmit={submit}>
      <div className="form-row">
        <label className="field grow">
          <span>Tema / objetivo</span>
          <input
            value={tema}
            onChange={(e) => setTema(e.target.value)}
            placeholder="Ej: Diseña una API REST para gestión de tareas"
            required
          />
        </label>
        <label className="field">
          <span>Pipeline</span>
          <select value={pipeline} onChange={(e) => setPipeline(e.target.value)}>
            {pipelineNames.map((name) => (
              <option key={name} value={name}>
                {name} ({pipelines[name].steps} agentes)
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Modelo</span>
          <select value={model} onChange={(e) => setModel(e.target.value)}>
            {MODEL_KEYS.map((m) => (
              <option key={m} value={m}>
                {m}
                {llmProfiles[m] ? ` · ${llmProfiles[m].model}` : ""}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="form-row form-row-end">
        <label className="check">
          <input type="checkbox" checked={noTools} onChange={(e) => setNoTools(e.target.checked)} />
          <span>Sin tools (recomendado para 3B en CPU)</span>
        </label>
        <label className="check">
          <input type="checkbox" checked={useMcp} onChange={(e) => setUseMcp(e.target.checked)} />
          <span>Usar MCP</span>
        </label>
        <button className="btn btn-primary" disabled={busy || !ready}>
          {busy ? <Spinner /> : "Ejecutar crew"}
        </button>
      </div>

      {!ready && <div className="muted small">Cargando pipelines…</div>}
      <ErrorBanner error={error} />
      {job && (
        <div className="notice notice-blue">
          Job <code>{job.job_id}</code> encolado (priority {job.priority}) · sigue el progreso en
          la pestaña <strong>Pool</strong>.
        </div>
      )}
    </form>
  );
}
