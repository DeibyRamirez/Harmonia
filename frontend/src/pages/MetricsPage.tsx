import { useEffect, useState } from "react";
import { api } from "../api";
import type { SystemStats } from "../types";
import { Card, EmptyState, ErrorBanner } from "../ui";

interface MetricRow {
  metric: string;
  labels: string;
  value: string;
}

function parseMetrics(text: string): MetricRow[] {
  const rows: MetricRow[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    // nombre{labels} valor | nombre valor
    const m = line.match(/^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([0-9eE+.\-]+)$/);
    if (!m) continue;
    rows.push({ metric: m[1], labels: m[2] ?? "", value: m[3] });
  }
  return rows;
}

export function MetricsPage() {
  const [rows, setRows] = useState<MetricRow[]>([]);
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [text, s] = await Promise.all([api.metricsText(), api.stats()]);
        if (!alive) return;
        setRows(parseMetrics(text));
        setStats(s);
        setError(null);
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : String(err));
      }
    };
    load();
    const t = window.setInterval(load, 5000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  const visible = rows.filter(
    (r) => !filter || r.metric.includes(filter) || r.labels.includes(filter)
  );

  const total = (name: string) =>
    rows
      .filter((r) => r.metric === name)
      .reduce((acc, r) => acc + Number(r.value), 0);

  const crewsCompleted = rows
    .filter(
      (r) => r.metric === "sistema_crews_total" && r.labels.includes('status="completed"')
    )
    .reduce((acc, r) => acc + Number(r.value), 0);

  return (
    <div className="page">
      <h2>Métricas</h2>
      <p className="muted">
        Exposition de Prometheus en <code>/metrics</code> · actualización cada 5s.
      </p>
      <ErrorBanner error={error} />

      <div className="cards">
        <Card title="Tokens totales" value={total("sistema_llm_tokens_total")} accent="blue" />
        <Card
          title="Crews completados (proceso)"
          value={crewsCompleted || stats?.completed_crews || 0}
          accent="green"
        />
        <Card title="Llamadas a tools" value={total("sistema_tool_calls_total")} />
        <Card title="Llamadas MCP" value={total("sistema_mcp_calls_total")} />
      </div>

      <section className="panel">
        <div className="panel-header">
          <h3>Series</h3>
          <input
            className="search"
            placeholder="Filtrar por métrica o labels..."
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </div>
        {visible.length === 0 ? (
          <EmptyState>Sin métricas para este filtro.</EmptyState>
        ) : (
          <table className="table compact">
            <thead>
              <tr>
                <th>Métrica</th>
                <th>Labels</th>
                <th className="right">Valor</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((r, idx) => (
                <tr key={`${r.metric}-${r.labels}-${idx}`}>
                  <td><code>{r.metric}</code></td>
                  <td className="small muted">{r.labels || "—"}</td>
                  <td className="right mono">{r.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
