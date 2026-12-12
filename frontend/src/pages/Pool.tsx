import { useEffect, useState } from "react";
import { api } from "../api";
import type { PoolJob, PoolStats } from "../types";
import {
  Card,
  EmptyState,
  ErrorBanner,
  StatusPill,
  formatDuration,
  relativeTime,
} from "../ui";

export function Pool() {
  const [stats, setStats] = useState<PoolStats | null>(null);
  const [jobs, setJobs] = useState<PoolJob[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const load = async () => {
    try {
      const [s, j] = await Promise.all([
        api.poolStats(),
        api.poolJobs(status || undefined),
      ]);
      setStats(s);
      setJobs(j);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    load();
    const t = window.setInterval(load, 4000);
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  const cancel = async (jobId: string) => {
    if (!confirm(`¿Cancelar job ${jobId}?`)) return;
    try {
      await api.cancelJob(jobId);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const by = stats?.by_status ?? {};

  return (
    <div className="page">
      <h2>Pool de ejecución</h2>
      <ErrorBanner error={error} />

      <div className="cards">
        <Card title="Concurrencia máx." value={stats?.max_concurrent ?? "—"} hint="CREW_POOL_MAX_CONCURRENT" />
        <Card title="En cola" value={stats?.queue_size ?? 0} accent="amber" />
        <Card title="En ejecución" value={by.running ?? 0} accent="blue" />
        <Card title="Completados" value={by.completed ?? 0} accent="green" />
        <Card title="Fallidos" value={by.failed ?? 0} accent={(by.failed ?? 0) > 0 ? "red" : undefined} />
        <Card title="Cancelados" value={by.cancelled ?? 0} />
      </div>

      <section className="panel">
        <div className="panel-header">
          <h3>Jobs</h3>
          <div className="toolbar">
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {["", "pending", "running", "completed", "failed", "cancelled"].map((s) => (
                <option key={s} value={s}>
                  {s || "todos"}
                </option>
              ))}
            </select>
            <button className="btn" onClick={load}>Actualizar</button>
          </div>
        </div>

        {jobs.length === 0 ? (
          <EmptyState>No hay jobs en el pool. Lanza un crew desde Crews o Dashboard.</EmptyState>
        ) : (
          <table className="table clickable">
            <thead>
              <tr>
                <th>Job</th>
                <th>Tema</th>
                <th>Pipeline</th>
                <th>Prio</th>
                <th>Estado</th>
                <th>Duración</th>
                <th>Encolado</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.job_id}>
                  <td>
                    <button className="link" onClick={() => setExpanded(expanded === j.job_id ? null : j.job_id)}>
                      <code>{j.job_id}</code>
                    </button>
                  </td>
                  <td className="clamp">{j.tema}</td>
                  <td>{j.pipeline}</td>
                  <td>{j.priority}</td>
                  <td><StatusPill status={j.status} /></td>
                  <td>{formatDuration(j.duration_seconds)}</td>
                  <td>{relativeTime(j.created_at)}</td>
                  <td>
                    {["pending", "running"].includes(j.status) && (
                      <button className="btn btn-danger btn-sm" onClick={() => cancel(j.job_id)}>
                        Cancelar
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {expanded && (
          <pre className="result-block">
            {JSON.stringify(jobs.find((j) => j.job_id === expanded) ?? {}, null, 2)}
          </pre>
        )}
      </section>
    </div>
  );
}
