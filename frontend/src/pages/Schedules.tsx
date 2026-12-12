import { useEffect, useState } from "react";
import { api } from "../api";
import type { PipelineInfo, Schedule } from "../types";
import { EmptyState, ErrorBanner, Spinner, formatDate, relativeTime } from "../ui";

type Mode = "delay" | "cron";

const NO_TOOLS = Object.fromEntries(
  ["investigador", "redactor", "revisor_codigo", "planificador", "arquitecto", "tester"].map(
    (k) => [k, []]
  )
);

export function Schedules() {
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [pipelines, setPipelines] = useState<Record<string, PipelineInfo>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showCancelled, setShowCancelled] = useState(false);

  const [mode, setMode] = useState<Mode>("delay");
  const [tema, setTema] = useState("");
  const [pipeline, setPipeline] = useState("research_only");
  const [delay, setDelay] = useState(30);
  const [interval, setIntervalS] = useState(0);
  const [cron, setCron] = useState("0 9 * * 1-5");
  const [priority, setPriority] = useState(0);
  const [retries, setRetries] = useState(0);
  const [backoff, setBackoff] = useState(60);
  const [noTools, setNoTools] = useState(true);

  const load = async () => {
    const [s, p] = await Promise.allSettled([
      fetch(`/schedules?include_cancelled=${showCancelled}`).then((r) => {
        if (!r.ok) throw new Error(r.statusText);
        return r.json() as Promise<Schedule[]>;
      }),
      Object.keys(pipelines).length ? Promise.resolve(pipelines) : api.pipelines(),
    ]);
    if (s.status === "fulfilled") setSchedules(s.value);
    if (p.status === "fulfilled") setPipelines(p.value);
    const failed = [s, p].find((r) => r.status === "rejected");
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
    const t = window.setInterval(load, 8000);
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showCancelled]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tema.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const config: Record<string, unknown> = { verbose: false };
      if (noTools) config.agent_tools = NO_TOOLS;
      const body: Record<string, unknown> = {
        tema: tema.trim(),
        pipeline,
        priority,
        max_retries: retries,
        retry_backoff_seconds: backoff,
        config,
      };
      if (mode === "cron") {
        body.cron = cron.trim();
      } else {
        body.delay_seconds = delay;
        if (interval > 0) body.interval_seconds = interval;
      }
      await api.createSchedule(body);
      setTema("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async (id: string) => {
    if (!confirm(`¿Cancelar programación ${id}?`)) return;
    try {
      await api.cancelSchedule(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="page">
      <h2>Rutinas</h2>
      <p className="muted">
        Programaciones en <strong>UTC</strong>. Cron de 5 campos (min hora día mes día_semana, 0=Domingo).
        El siguiente run se agenda al completar el anterior (sin solapamiento en CPU).
      </p>
      <ErrorBanner error={error} />

      <section className="panel">
        <h3>Nueva programación</h3>
        <form onSubmit={create} className="run-form">
          <div className="form-row">
            <label className="field grow">
              <span>Tema</span>
              <input value={tema} onChange={(e) => setTema(e.target.value)} required placeholder="Reporte diario..." />
            </label>
            <label className="field">
              <span>Pipeline</span>
              <select value={pipeline} onChange={(e) => setPipeline(e.target.value)}>
                {Object.keys(pipelines).map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Tipo</span>
              <select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
                <option value="delay">Delay / intervalo</option>
                <option value="cron">Cron</option>
              </select>
            </label>
          </div>

          <div className="form-row">
            {mode === "cron" ? (
              <label className="field grow">
                <span>Expresión cron</span>
                <input value={cron} onChange={(e) => setCron(e.target.value)} placeholder="0 9 * * 1-5" />
              </label>
            ) : (
              <>
                <label className="field">
                  <span>Delay (s)</span>
                  <input type="number" min={1} value={delay} onChange={(e) => setDelay(Number(e.target.value))} />
                </label>
                <label className="field">
                  <span>Repetir cada (s, 0 = una vez)</span>
                  <input type="number" min={0} value={interval} onChange={(e) => setIntervalS(Number(e.target.value))} />
                </label>
              </>
            )}
            <label className="field">
              <span>Prioridad</span>
              <input type="number" min={-100} max={100} value={priority} onChange={(e) => setPriority(Number(e.target.value))} />
            </label>
            <label className="field">
              <span>Reintentos</span>
              <input type="number" min={0} max={10} value={retries} onChange={(e) => setRetries(Number(e.target.value))} />
            </label>
            <label className="field">
              <span>Backoff base (s)</span>
              <input type="number" min={5} value={backoff} onChange={(e) => setBackoff(Number(e.target.value))} />
            </label>
          </div>

          <div className="form-row form-row-end">
            <label className="check">
              <input type="checkbox" checked={noTools} onChange={(e) => setNoTools(e.target.checked)} />
              <span>Sin tools</span>
            </label>
            <button className="btn btn-primary" disabled={busy}>
              {busy ? <Spinner /> : "Programar"}
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>Programaciones</h3>
          <div className="toolbar">
            <label className="check">
              <input type="checkbox" checked={showCancelled} onChange={(e) => setShowCancelled(e.target.checked)} />
              <span>Incluir canceladas/completadas</span>
            </label>
            <button className="btn" onClick={load}>Actualizar</button>
          </div>
        </div>

        {schedules.length === 0 ? (
          <EmptyState>No hay programaciones activas.</EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Tema</th>
                <th>Pipeline</th>
                <th>Regla</th>
                <th>Próximo run</th>
                <th>Runs</th>
                <th>Reintentos</th>
                <th>Último job</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {schedules.map((s) => (
                <tr key={s.schedule_id}>
                  <td><code>{s.schedule_id}</code></td>
                  <td className="clamp">{s.tema}</td>
                  <td>{s.pipeline}</td>
                  <td>
                    {s.cron ? <code>{s.cron}</code> : s.interval_seconds ? `cada ${s.interval_seconds}s` : "una vez"}
                  </td>
                  <td>{s.cancelled || s.completed ? "—" : `${formatDate(s.run_at)} (${relativeTime(s.run_at)})`}</td>
                  <td>{s.runs}</td>
                  <td>{s.attempts}/{s.max_retries}</td>
                  <td>{s.last_job_id ? <code>{s.last_job_id}</code> : "—"}</td>
                  <td>
                    {!s.cancelled && (
                      <button className="btn btn-danger btn-sm" onClick={() => cancel(s.schedule_id)}>
                        Cancelar
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
