import { useCallback, useEffect, useRef, useState } from "react";
import type { WsEvent } from "./types";

const MAX_EVENTS = 400;

/**
 * WebSocket global con auto-reconexión.
 * Devuelve el estado de conexión y un feed de eventos (más reciente primero).
 */
export function useWebSocket() {
  const [connected, setConnected] = useState(false);
  const [events, setEvents] = useState<WsEvent[]>([]);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let stopped = false;
    let retryTimer: number | undefined;
    const clientId = `ui-${Math.random().toString(36).slice(2, 8)}`;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${proto}://${location.host}/ws/${clientId}`);
      socketRef.current = ws;

      ws.onopen = () => {
        setConnected(true);
        ws.send(JSON.stringify({ action: "subscribe", topics: ["*"] }));
      };

      ws.onmessage = (msg) => {
        try {
          const data = JSON.parse(msg.data) as WsEvent;
          if (data.type === "event") {
            setEvents((prev) => [data, ...prev].slice(0, MAX_EVENTS));
          }
        } catch {
          /* ignore malformed */
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!stopped) retryTimer = window.setTimeout(connect, 2500);
      };

      ws.onerror = () => ws.close();
    };

    connect();

    return () => {
      stopped = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      socketRef.current?.close();
    };
  }, []);

  const clear = useCallback(() => setEvents([]), []);

  return { connected, events, clear };
}
