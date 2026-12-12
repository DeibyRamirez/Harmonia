import { useEffect, useState } from "react";
import { api } from "../api";
import type { CrewExecutionSummary, PipelineInfo, SystemStats, WsEvent } from "../types";
import { RunCrewForm } from "../components/RunCrewForm";
import { Card, EmptyState, StatusPill, formatDuration, relativeTime, ErrorBanner } from "../ui";

export function Dashboard({ events }: { events: WsEvent[] }) {
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [executions, setExecutions] = useState<CrewExecutionSummary[]>([]);
  const [pipelines, setPipelines] = useState<Record<string, PipelineInfo>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      const [s, e, p] = await Promise.allSettled([
        api.stats(),
        api.executions({ limit: 10 }),
        api.pipelines(),
      ]);
      if (!alive) return;
      if (s.status === "fulfilled") setStats(s.value);
      if (e.status === "fulfilled") setExecutions(e.value.crews);
      if (p.status === "fulfilled") setPipelines(p.value);
      const failed = [s, e, p].find((r) => r.status === "rejected");
      setError(
        failed && failed.status === "rejected"
          ? failed.reason instanceof Error
            ? failed.reason.message
            : String(failed.reason)
          : null
      );
    };
    load();
    const t = window.setInterval(load, 5000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  const live = stats?.live;
  const pool = stats?.pool;

  return (
    <div className="page">
      <h2>Dashboard</h2>
      <ErrorBanner error={error} />

      <div className="cards">
        <Card title="Crews activos" value={live?.crews_active ?? 0} accent="green" hint="gauge en vivo" />
        <Card title="Agentes activos" value={live?.agents_active ?? 0} accent="blue" hint="gauge en vivo" />
        <Card
          title="Pool"
          value={`${pool?.queue_size ?? 0} en cola`}
          hint={`${pool?.max_concurrent ?? "?"} concurrentes · ${pool?.by_status?.completed ?? 0} completados`}
        />
        <Card
          title="Scheduler"
          value={stats?.scheduler_running ? "activo" : "detenido"}
          accent={stats?.scheduler_running ? "green" : "amber"}
          hint={`${stats?.scheduled_jobs ?? 0} programaciones`}
        />
        <Card title="Crews totales" value={stats?.total_crews ?? 0} hint={`${stats?.completed_crews ?? 0} completados`} />
        <Card
          title="Fallidos"
          value={stats?.failed_crews ?? 0}
          accent={(stats?.failed_crews ?? 0) > 0 ? "red" : undefined}
          hint={`media ${formatDuration(stats?.avg_duration_seconds)}`}
        />
      </div>

      <div className="two-col">
        <section className="panel">
          <h3>Ejecutar crew</h3>
          <RunCrewForm pipelines={pipelines} />
        </section>

        <section className="panel">
          <h3>Eventos en vivo</h3>
          {events.length === 0 ? (
            <EmptyState>Sin eventos aún. Los eventos de crews aparecerán aquí.</EmptyState>
          ) : (
            <ul className="event-feed">
              {events.slice(0, 8).map((ev, idx) => (
                <li key={`${ev.event_id ?? idx}`} className="event-line">
                  <span className="event-topic">{ev.topic}</span>
                  <span className="event-meta">
                    {ev.correlation_id ? `crew ${ev.correlation_id}` : ""}
                  </span>
                  <span className="event-time">{relativeTime(ev.timestamp)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="panel">
        <h3>Últimas ejecuciones</h3>
        {executions.length === 0 ? (
          <EmptyState>No hay ejecuciones registradas.</EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Crew</th>
                <th>Tema</th>
                <th>Estado</th>
                <th>Duración</th>
                <th>Inicio</th>
              </tr>
            </thead>
            <tbody>
              {executions.map((e) => (
                <tr key={e.crew_id}>
                  <td><code>{e.crew_id}</code></td>
                  <td className="clamp">{e.tema}</td>
                  <td><StatusPill status={e.status} /></td>
                  <td>{formatDuration(e.duration_seconds)}</td>
                  <td>{relativeTime(e.started_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
