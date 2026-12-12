import { useEffect, useState } from "react";
import { api } from "../api";
import type { PipelineInfo, TaskSpec } from "../types";
import { EmptyState, ErrorBanner } from "../ui";

export function Tasks() {
  const [pipelines, setPipelines] = useState<Record<string, PipelineInfo>>({});
  const [specs, setSpecs] = useState<Record<string, TaskSpec>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      const [p, s] = await Promise.allSettled([api.pipelines(), api.taskSpecs()]);
      if (p.status === "fulfilled") setPipelines(p.value);
      if (s.status === "fulfilled") setSpecs(s.value);
      const failed = [p, s].find((r) => r.status === "rejected");
      setError(
        failed && failed.status === "rejected"
          ? failed.reason instanceof Error
            ? failed.reason.message
            : String(failed.reason)
          : null
      );
    };
    load();
  }, []);

  return (
    <div className="page">
      <h2>Tareas y pipelines</h2>
      <ErrorBanner error={error} />

      <section className="panel">
        <h3>Pipelines</h3>
        {Object.keys(pipelines).length === 0 ? (
          <EmptyState>Sin pipelines.</EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Pipeline</th>
                <th>Pasos</th>
                <th>Agentes (orden)</th>
                <th>Tareas</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(pipelines).map(([name, p]) => (
                <tr key={name}>
                  <td><strong>{name}</strong></td>
                  <td>{p.steps}</td>
                  <td>{p.agents.join(" → ")}</td>
                  <td className="small">{p.tasks.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="panel">
        <h3>Task specs</h3>
        {Object.keys(specs).length === 0 ? (
          <EmptyState>Sin specs.</EmptyState>
        ) : (
          <div className="spec-list">
            {Object.entries(specs).map(([key, s]) => (
              <details key={key} className="spec-item">
                <summary>
                  <code>{key}</code>
                  <span className="muted small"> · {s.agent_role} · {s.priority}</span>
                </summary>
                <div className="spec-body">
                  <p><strong>Descripción:</strong> {s.description}</p>
                  <p><strong>Output esperado:</strong> {s.expected_output}</p>
                  <div className="chips">
                    <span className="chip chip-blue">{s.output_format}</span>
                    <span className="chip">timeout {s.timeout_seconds}s</span>
                    {s.context_tasks.map((c) => (
                      <span key={c} className="chip">contexto: {c}</span>
                    ))}
                    {s.tags.map((tag) => (
                      <span key={tag} className="chip">{tag}</span>
                    ))}
                  </div>
                </div>
              </details>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
