"""Arnés de orquestación y medición del caso de uso «Reservas Peluquería».

No forma parte de la app de reservas ni del núcleo de Harmonia: usa la API
pública local (HTTP + WebSocket) para lanzar flujos multi-agente y registrar
evidencia (eventos, tiempos y resultados) en archivos JSON.

Uso:
    python eval_runner.py crew --pipeline full --tema-file brief.txt \
        --config-file config.json --out-dir salida --timeout 900
    python eval_runner.py mention --source custom:gestor-reservas \
        --targets custom:desarrollador --message-file pedido.txt --out salida.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import websockets
import yaml

BASE_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8000/ws"
FINAL_STATES = {"completed", "failed", "cancelled"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def configure_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


async def _run_crew(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    tema = Path(args.tema_file).read_text(encoding="utf-8") if args.tema_file else args.tema
    if not tema:
        raise SystemExit("Falta --tema o --tema-file")
    if args.config_file:
        config_path = Path(args.config_file)
        raw_config = config_path.read_text(encoding="utf-8")
        if config_path.suffix.lower() in {".yaml", ".yml"}:
            config = yaml.safe_load(raw_config) or {}
        else:
            config = json.loads(raw_config)
    else:
        config = {}
    if args.max_tokens_override:
        config.setdefault("metadata", {})["nota"] = "ejecucion manual"

    client_id = f"eval-{uuid.uuid4().hex[:10]}"
    events: list[dict] = []
    subscribed = asyncio.Event()

    async with websockets.connect(f"{WS_URL}/{client_id}", max_size=20_000_000) as ws:
        await ws.send(json.dumps({"action": "subscribe", "topics": ["*"]}))

        async def receiver() -> None:
            async for raw in ws:
                try:
                    data = json.loads(raw)
                except Exception:
                    data = {"type": "raw", "raw": str(raw)}
                if data.get("type") == "subscribed":
                    subscribed.set()
                    continue
                if data.get("type") == "event":
                    data["_recv_monotonic"] = time.perf_counter()
                    data["_recv_utc"] = utc_now()
                    events.append(data)

        recv_task = asyncio.create_task(receiver())
        try:
            await asyncio.wait_for(subscribed.wait(), timeout=10)
        except asyncio.TimeoutError:
            recv_task.cancel()
            raise SystemExit("No se pudo suscribir al WebSocket")

        started_wall = time.perf_counter()
        started_utc = utc_now()
        job: dict = {}
        timed_out = False
        submit_error = None
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=httpx.Timeout(60.0, connect=5.0)) as client:
            try:
                resp = await client.post(
                    "/pool/submit",
                    json={"tema": tema, "pipeline": args.pipeline, "config": config},
                )
                if resp.status_code >= 400:
                    submit_error = f"HTTP {resp.status_code}: {resp.text[:800]}"
                else:
                    job = resp.json()
                    job_id = job["job_id"]
                    while True:
                        if time.perf_counter() - started_wall > args.timeout:
                            timed_out = True
                            break
                        await asyncio.sleep(1.0)
                        poll = await client.get(f"/pool/jobs/{job_id}")
                        if poll.status_code == 200:
                            job = poll.json()
                            if job.get("status") in FINAL_STATES:
                                break
                    if timed_out:
                        try:
                            await client.delete(f"/pool/jobs/{job_id}")
                        except Exception:
                            pass
            except Exception as exc:  # red caída, timeout de submit, etc.
                submit_error = f"{type(exc).__name__}: {exc}"

        elapsed_wall = time.perf_counter() - started_wall
        finished_utc = utc_now()
        await asyncio.sleep(1.5)
        recv_task.cancel()
        try:
            await recv_task
        except (asyncio.CancelledError, Exception):
            pass

    topic_counts = Counter(ev.get("topic") for ev in events)
    crew_id = next(
        (ev.get("payload", {}).get("crew_id") for ev in events if ev.get("topic") == "crew.started"),
        None,
    )
    summary = {
        "tipo": "crew",
        "pipeline": args.pipeline,
        "client_id": client_id,
        "job_id": job.get("job_id"),
        "crew_id": crew_id,
        "status": "timeout" if timed_out else (job.get("status") or "submit_error"),
        "submit_error": submit_error,
        "job_duration_seconds": job.get("duration_seconds"),
        "elapsed_wall_seconds": round(elapsed_wall, 2),
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "event_counts": dict(topic_counts),
        "event_count": len(events),
        "error": job.get("error"),
    }

    (out_dir / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "completed" else 1


async def _run_mention(args: argparse.Namespace) -> int:
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    message = Path(args.message_file).read_text(encoding="utf-8") if args.message_file else args.message
    targets = [t.strip() for t in (args.targets or "").split(",") if t.strip()]
    payload = {
        "agent_id": args.source,
        "message": message,
        "mentions": targets,
        "model": "reasoning",
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
    }
    record: dict = {
        "tipo": "mention",
        "source": args.source,
        "targets": targets,
        "message": message,
        "started_utc": utc_now(),
    }
    started = time.perf_counter()
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=httpx.Timeout(args.timeout, connect=5.0)) as client:
        try:
            resp = await client.post("/agents/chat", json=payload)
            record["http_status"] = resp.status_code
            try:
                record["response"] = resp.json()
            except Exception:
                record["response_text"] = resp.text[:4000]
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
    record["elapsed_wall_seconds"] = round(time.perf_counter() - started, 2)
    record["finished_utc"] = utc_now()

    replies = (record.get("response") or {}).get("direct_replies") or []
    record["resumen"] = [
        {
            "agent_id": r.get("agent_id"),
            "agent_name": r.get("agent_name"),
            "duration_seconds": r.get("duration_seconds"),
            "reply_chars": len(r.get("reply") or ""),
            "error": r.get("error"),
            "model": r.get("model"),
        }
        for r in replies
    ]
    out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items() if k != "message"}, ensure_ascii=False, indent=2))
    return 0 if record.get("http_status") == 200 and not record.get("error") else 1


def main() -> int:
    configure_stdout()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    crew = sub.add_parser("crew", help="Ejecuta un crew/pipeline vía pool y captura eventos")
    crew.add_argument("--pipeline", required=True)
    crew.add_argument("--tema", default="")
    crew.add_argument("--tema-file", default="")
    crew.add_argument("--config-file", default="")
    crew.add_argument("--out-dir", required=True)
    crew.add_argument("--timeout", type=int, default=900)
    crew.add_argument("--max-tokens-override", action="store_true")

    mention = sub.add_parser("mention", help="Ejecuta una llamada directa con @menciones")
    mention.add_argument("--source", required=True)
    mention.add_argument("--targets", required=True, help="IDs separados por coma")
    mention.add_argument("--message", default="")
    mention.add_argument("--message-file", default="")
    mention.add_argument("--out", required=True)
    mention.add_argument("--max-tokens", type=int, default=1800)
    mention.add_argument("--temperature", type=float, default=0.2)
    mention.add_argument("--timeout", type=int, default=300)

    args = parser.parse_args()
    if args.cmd == "crew":
        return asyncio.run(_run_crew(args))
    return asyncio.run(_run_mention(args))


if __name__ == "__main__":
    raise SystemExit(main())
