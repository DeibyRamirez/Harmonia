import { useState } from "react";
import type { WsEvent } from "../types";
import { EmptyState, relativeTime } from "../ui";

export function Live({
  events,
  connected,
  clear,
}: {
  events: WsEvent[];
  connected: boolean;
  clear: () => void;
}) {
  const [filter, setFilter] = useState("");

  const visible = events.filter((e) => {
    if (!filter) return true;
    const needle = filter.toLowerCase();
    return (
      (e.topic ?? "").toLowerCase().includes(needle) ||
      JSON.stringify(e.payload ?? {}).toLowerCase().includes(needle) ||
      (e.correlation_id ?? "").toLowerCase().includes(needle)
    );
  });

  return (
    <div className="page">
      <div className="panel-header">
        <h2>Eventos en vivo</h2>
        <div className="toolbar">
          <span className={`chip ${connected ? "chip-green" : "chip-red"}`}>
            {connected ? "WS conectado" : "WS desconectado"}
          </span>
          <input
            className="search"
            placeholder="Filtrar topic / payload / crew..."
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <button className="btn" onClick={clear}>Limpiar</button>
        </div>
      </div>

      {visible.length === 0 ? (
        <EmptyState>
          Sin eventos. Ejecuta un crew y verás aquí la secuencia completa (crew, task, agent, tool).
        </EmptyState>
      ) : (
        <ul className="live-list">
          {visible.map((ev, idx) => (
            <li key={`${ev.event_id ?? idx}-${idx}`} className="live-item">
              <div className="live-head">
                <span className="event-topic">{ev.topic}</span>
                {ev.correlation_id && (
                  <span className="chip chip-purple">crew {ev.correlation_id}</span>
                )}
                <span className="event-time">{relativeTime(ev.timestamp)}</span>
              </div>
              <details>
                <summary>payload</summary>
                <pre className="result-block small">
                  {JSON.stringify(ev.payload ?? {}, null, 2)}
                </pre>
              </details>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
