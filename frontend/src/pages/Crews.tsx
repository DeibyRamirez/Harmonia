import { useEffect, useState } from "react";
import { api } from "../api";
import type {
  CrewExecutionDetail,
  CrewExecutionSummary,
  PipelineInfo,
} from "../types";
import { RunCrewForm } from "../components/RunCrewForm";
import {
  EmptyState,
  ErrorBanner,
  Spinner,
  StatusPill,
  formatDate,
  formatDuration,
} from "../ui";

const STATUS_OPTIONS = ["", "running", "pending", "completed", "failed"];

export function Crews() {
  const [pipelines, setPipelines] = useState<Record<string, PipelineInfo>>({});
  const [executions, setExecutions] = useState<CrewExecutionSummary[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<CrewExecutionDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const load = async () => {
    const [e, p] = await Promise.allSettled([
      api.executions({ status: status || undefined, limit: 100 }),
      Object.keys(pipelines).length ? Promise.resolve(pipelines) : api.pipelines(),
    ]);
    if (e.status === "fulfilled") setExecutions(e.value.crews);
    if (p.status === "fulfilled") setPipelines(p.value);
    const failed = [e, p].find((r) => r.status === "rejected");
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
    const t = window.setInterval(load, 5000);
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  const openDetail = async (crewId: string) => {
    setLoadingDetail(true);
    setError(null);
    try {
      setSelected(await api.execution(crewId));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingDetail(false);
    }
  };

  const remove = async (crewId: string) => {
    if (!confirm(`¿Archivar (soft delete) la ejecución ${crewId}?`)) return;
    try {
      await api.deleteExecution(crewId);
      setSelected(null);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="page">
      <h2>Crews</h2>
      <ErrorBanner error={error} />

      <section className="panel">
        <h3>Nueva ejecución</h3>
        <RunCrewForm pipelines={pipelines} onSubmitted={load} />
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>Historial</h3>
          <div className="toolbar">
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s || "todos los estados"}
                </option>
              ))}
            </select>
            <button className="btn" onClick={load}>Actualizar</button>
          </div>
        </div>

        {executions.length === 0 ? (
          <EmptyState>No hay ejecuciones para este filtro.</EmptyState>
        ) : (
          <table className="table clickable">
            <thead>
              <tr>
                <th>Crew</th>
                <th>Tema</th>
                <th>Estado</th>
                <th>Duración</th>
                <th>Iniciado</th>
                <th>Completado</th>
              </tr>
            </thead>
            <tbody>
              {executions.map((e) => (
                <tr key={e.crew_id} onClick={() => openDetail(e.crew_id)}>
                  <td><code>{e.crew_id}</code></td>
                  <td className="clamp">{e.tema}</td>
                  <td><StatusPill status={e.status} /></td>
                  <td>{formatDuration(e.duration_seconds)}</td>
                  <td>{formatDate(e.started_at)}</td>
                  <td>{formatDate(e.completed_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {(selected || loadingDetail) && (
        <div className="drawer-backdrop" onClick={() => setSelected(null)}>
          <aside className="drawer" onClick={(e) => e.stopPropagation()}>
            {loadingDetail || !selected ? (
              <Spinner />
            ) : (
              <>
                <div className="drawer-header">
                  <h3>{selected.tema}</h3>
                  <button className="btn btn-ghost" onClick={() => setSelected(null)}>✕</button>
                </div>
                <div className="drawer-meta">
                  <StatusPill status={selected.status} />
                  <span><code>{selected.crew_id}</code></span>
                  <span>{formatDuration(selected.duration_seconds)}</span>
                </div>

                {selected.error && <div className="error-banner">{selected.error}</div>}

                <h4>Agentes</h4>
                {selected.agents.length === 0 ? (
                  <EmptyState>Sin agentes registrados en esta ejecución.</EmptyState>
                ) : (
                  <table className="table compact">
                    <thead>
                      <tr>
                        <th>Agente</th>
                        <th>Estado</th>
                        <th>Duración</th>
                        <th>Tokens</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.agents.map((a) => (
                        <tr key={a.id}>
                          <td>{a.role ?? a.name}</td>
                          <td><StatusPill status={a.status} /></td>
                          <td>{formatDuration(a.duration_seconds)}</td>
                          <td>{a.tokens ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                <h4>Resultado</h4>
                <pre className="result-block">{selected.result ?? "—"}</pre>

                <details>
                  <summary>Config</summary>
                  <pre className="result-block">{JSON.stringify(selected.config, null, 2)}</pre>
                </details>

                <div className="drawer-actions">
                  <button className="btn btn-danger" onClick={() => remove(selected.crew_id)}>
                    Archivar ejecución
                  </button>
                </div>
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
