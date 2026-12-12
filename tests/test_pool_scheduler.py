"""Tests para CrewPool, CrewScheduler y MetricsCollector (Fase 2)."""
import asyncio
import threading
import uuid
from datetime import datetime, timedelta

import pytest

from src.core.crew_pool import CrewJob, CrewPool, JobStatus
from src.core.scheduler import (
    CrewScheduler,
    cron_matches,
    next_cron_time,
    parse_cron,
)
from src.core.metrics import MetricsCollector
from src.core.message_bus import message_bus, Topics


# ============================================
# Fixtures de reset (singletons)
# ============================================
def _reset_pool_singleton():
    CrewPool._instance = None
    CrewPool._initialized = False


def _reset_scheduler_singleton():
    CrewScheduler._instance = None
    CrewScheduler._initialized = False


def _cleanup_pool_workers(pool: CrewPool) -> None:
    """Cancela y drena workers del pool para evitar warnings al cerrar el loop."""
    workers = list(pool._workers)
    pool._workers.clear()
    if not workers:
        return
    loop = workers[0].get_loop()
    if loop is None or loop.is_closed() or loop.is_running():
        for w in workers:
            w.cancel()
        return
    for w in workers:
        w.cancel()
    try:
        loop.run_until_complete(asyncio.gather(*workers, return_exceptions=True))
    except Exception:
        pass


@pytest.fixture
def fresh_pool():
    """Crea un pool limpio con runner inyectado (sin Ollama)."""
    _reset_pool_singleton()

    calls = []

    def fake_runner(tema: str, pipeline: str, config: dict) -> dict:
        calls.append({"tema": tema, "pipeline": pipeline, "config": config})
        return {"crew_id": f"fake_{len(calls)}", "resultado": f"done:{tema}"}

    pool = CrewPool(max_concurrent=2, runner=fake_runner)
    pool._test_calls = calls  # type: ignore[attr-defined]
    yield pool
    # Teardown (wait=True para que no queden threads vivos colgando pytest)
    if pool._executor is not None:
        pool._executor.shutdown(wait=True, cancel_futures=True)
    _cleanup_pool_workers(pool)
    _reset_pool_singleton()


@pytest.fixture
def failing_pool():
    """Pool cuyo runner siempre falla."""
    _reset_pool_singleton()

    def failing_runner(tema: str, pipeline: str, config: dict) -> dict:
        raise RuntimeError("boom")

    pool = CrewPool(max_concurrent=1, runner=failing_runner)
    yield pool
    if pool._executor is not None:
        pool._executor.shutdown(wait=True, cancel_futures=True)
    _cleanup_pool_workers(pool)
    _reset_pool_singleton()


async def _wait_until(predicate, attempts: int = 100, delay: float = 0.1) -> bool:
    for _ in range(attempts):
        if predicate():
            return True
        await asyncio.sleep(delay)
    return False


# ============================================
# CrewPool Tests
# ============================================
class TestCrewPool:
    @pytest.mark.asyncio
    async def test_submit_returns_pending_job(self, fresh_pool):
        job = await fresh_pool.submit("Tema A")
        assert isinstance(job, CrewJob)
        assert job.tema == "Tema A"
        assert job.pipeline == "standard"
        assert job.status in (JobStatus.PENDING, JobStatus.RUNNING)
        await fresh_pool.wait(job.job_id, timeout=5)

    @pytest.mark.asyncio
    async def test_wait_returns_completed_result(self, fresh_pool):
        job = await fresh_pool.submit("Tema B", pipeline="research_only", config={"x": 1})
        done = await fresh_pool.wait(job.job_id, timeout=10)

        assert done.status == JobStatus.COMPLETED
        assert done.result["resultado"] == "done:Tema B"
        assert done.started_at is not None
        assert done.completed_at is not None
        assert done.duration_seconds is not None
        assert fresh_pool._test_calls[0]["pipeline"] == "research_only"  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_runner_failure_marks_job_failed(self, failing_pool):
        job = await failing_pool.submit("Tema C")
        done = await failing_pool.wait(job.job_id, timeout=10)

        assert done.status == JobStatus.FAILED
        assert "boom" in (done.error or "")

    @pytest.mark.asyncio
    async def test_concurrency_limit_respected(self, fresh_pool):
        """Con max_concurrent=2, nunca debe haber más de 2 runners activos."""
        active = {"now": 0, "max": 0}
        lock = threading.Lock()

        def counting_runner(tema: str, pipeline: str, config: dict) -> dict:
            with lock:
                active["now"] += 1
                active["max"] = max(active["max"], active["now"])
            try:
                import time

                time.sleep(0.15)
                return {"resultado": f"done:{tema}"}
            finally:
                with lock:
                    active["now"] -= 1

        fresh_pool._runner = counting_runner
        jobs = [await fresh_pool.submit(f"T{i}") for i in range(4)]
        results = await asyncio.gather(*(fresh_pool.wait(j.job_id, timeout=20) for j in jobs))

        assert all(r.status == JobStatus.COMPLETED for r in results)
        assert active["max"] == 2  # ambos workers ocupados, nunca 3+

    @pytest.mark.asyncio
    async def test_priority_order(self, fresh_pool):
        """Mayor priority debe ejecutarse antes en la cola."""
        fresh_pool.max_concurrent = 1
        fresh_pool._workers.clear()  # se crean con max_concurrent=1 en el próximo submit

        started = threading.Event()
        release = threading.Event()
        order: list[str] = []

        def blocking_runner(tema: str, pipeline: str, config: dict) -> dict:
            order.append(tema)
            if tema == "blocker":
                started.set()
                release.wait(timeout=15)
            return {"resultado": tema}

        fresh_pool._runner = blocking_runner

        # Bloquear el único worker
        blocker = await fresh_pool.submit("blocker")
        assert await _wait_until(started.is_set, attempts=100, delay=0.05)

        # Encolar baja y alta prioridad mientras el worker está ocupado
        low = await fresh_pool.submit("low", priority=0)
        high = await fresh_pool.submit("high", priority=10)

        release.set()
        await fresh_pool.wait(blocker.job_id, timeout=15)
        await fresh_pool.wait(high.job_id, timeout=15)
        await fresh_pool.wait(low.job_id, timeout=15)

        # El orden real de ejecución debe respetar prioridad (mayor primero)
        assert order == ["blocker", "high", "low"]

    @pytest.mark.asyncio
    async def test_cancel_pending_job(self, fresh_pool):
        """Cancelar un job en cola no debe ejecutarlo."""
        fresh_pool.max_concurrent = 1
        fresh_pool._workers.clear()  # se crean con max_concurrent=1 en el próximo submit

        slow_started = threading.Event()
        release = threading.Event()

        def slow_runner(tema: str, pipeline: str, config: dict) -> dict:
            slow_started.set()
            release.wait(timeout=15)
            return {"resultado": "slow"}

        fresh_pool._runner = slow_runner

        job1 = await fresh_pool.submit("slow")
        assert await _wait_until(slow_started.is_set, attempts=100, delay=0.05)

        job2 = await fresh_pool.submit("queued")
        assert fresh_pool.cancel(job2.job_id) is True
        assert fresh_pool.get(job2.job_id).status == JobStatus.CANCELLED

        release.set()
        await fresh_pool.wait(job1.job_id, timeout=15)

        # El job cancelado nunca llegó a ejecutarse
        await asyncio.sleep(0.2)
        assert fresh_pool.get(job2.job_id).started_at is None

    @pytest.mark.asyncio
    async def test_list_jobs_and_stats(self, fresh_pool):
        j1 = await fresh_pool.submit("T1")
        j2 = await fresh_pool.submit("T2")
        await fresh_pool.wait(j1.job_id, timeout=10)
        await fresh_pool.wait(j2.job_id, timeout=10)

        jobs = fresh_pool.list_jobs(limit=10)
        assert len(jobs) == 2

        completed = fresh_pool.list_jobs(status=JobStatus.COMPLETED, limit=10)
        assert len(completed) == 2

        stats = fresh_pool.stats()
        assert stats["total_jobs"] == 2
        assert stats["by_status"]["completed"] == 2
        assert "queue_size" in stats

    @pytest.mark.asyncio
    async def test_get_unknown_job_returns_none(self, fresh_pool):
        assert fresh_pool.get("noexiste") is None


# ============================================
# Cron Parser Tests
# ============================================
class TestCronParser:
    def test_parse_wildcards(self):
        c = parse_cron("* * * * *")
        assert len(c["minute"]) == 60
        assert len(c["hour"]) == 24

    def test_parse_steps_and_lists(self):
        c = parse_cron("*/15 9-18 * * 1-5")
        assert c["minute"] == {0, 15, 30, 45}
        assert c["hour"] == set(range(9, 19))
        assert c["weekday"] == {1, 2, 3, 4, 5}

    def test_parse_invalid(self):
        with pytest.raises(ValueError):
            parse_cron("* * *")  # 3 campos
        with pytest.raises(ValueError):
            parse_cron("61 * * * *")  # minuto fuera de rango

    def test_cron_matches(self):
        # 2026-01-05 es lunes -> cron weekday 1
        dt = datetime(2026, 1, 5, 9, 30)
        assert cron_matches("30 9 * * 1", dt) is True
        assert cron_matches("30 9 * * 2", dt) is False
        assert cron_matches("*/15 9 * * *", dt) is True

    def test_next_cron_time(self):
        base = datetime(2026, 1, 1, 10, 7)  # jueves
        nxt = next_cron_time("0 9 * * *", base)
        assert nxt == datetime(2026, 1, 2, 9, 0)

        nxt2 = next_cron_time("*/15 * * * *", base)
        assert nxt2 == datetime(2026, 1, 1, 10, 15)


# ============================================
# CrewScheduler Tests
# ============================================
def _make_scheduler(pool: CrewPool) -> CrewScheduler:
    """Crea scheduler limpio. Llamar DENTRO del test async (requiere loop)."""
    _reset_scheduler_singleton()
    scheduler = CrewScheduler(pool=pool, poll_seconds=0.05)
    scheduler.start()
    return scheduler


class TestCrewScheduler:
    @pytest.mark.asyncio
    async def test_schedule_in_fires_job(self, fresh_pool):
        scheduler = _make_scheduler(fresh_pool)
        entry = scheduler.schedule_in(0.1, "Tema S", pipeline="research_only")

        fired = await _wait_until(lambda: entry.runs > 0)
        assert fired, "El scheduler no disparó el job"

        assert entry.runs == 1
        assert entry.last_job_id is not None
        job = fresh_pool.get(entry.last_job_id)
        assert job is not None and job.tema == "Tema S"
        await fresh_pool.wait(job.job_id, timeout=10)

        # One-shot con éxito -> completed
        completed = await _wait_until(lambda: entry.completed)
        assert completed, "El one-shot no se marcó como completado"
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_recurrent_entry_reschedules(self, fresh_pool):
        scheduler = _make_scheduler(fresh_pool)
        entry = scheduler.schedule_in(0.05, "Tema R", interval_seconds=5)

        fired = await _wait_until(lambda: entry.runs >= 1)
        assert fired, "El recurrente no disparó"

        if entry.last_job_id:
            await fresh_pool.wait(entry.last_job_id, timeout=10)

        # Tras éxito se reprograma y sigue activo
        rescheduled = await _wait_until(lambda: entry.run_at > datetime.utcnow())
        assert rescheduled
        assert entry.cancelled is False
        assert entry.completed is False
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_cancel_schedule(self, fresh_pool):
        scheduler = _make_scheduler(fresh_pool)
        entry = scheduler.schedule_in(3600, "Tema X")
        assert scheduler.cancel(entry.schedule_id) is True
        assert scheduler.cancel(entry.schedule_id) is False  # ya cancelada

        active = scheduler.list_scheduled()
        assert entry not in active
        all_entries = scheduler.list_scheduled(include_cancelled=True)
        assert entry in all_entries
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_invalid_interval_rejected(self, fresh_pool):
        scheduler = _make_scheduler(fresh_pool)
        with pytest.raises(ValueError):
            scheduler.schedule_in(1, "Tema", interval_seconds=2)
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_schedule_at_utc(self, fresh_pool):
        scheduler = _make_scheduler(fresh_pool)
        run_at = datetime.utcnow() + timedelta(seconds=0.1)
        entry = scheduler.schedule_at(run_at, "Tema AT")

        fired = await _wait_until(lambda: entry.runs >= 1)
        assert fired, "schedule_at no disparó"

        if entry.last_job_id:
            await fresh_pool.wait(entry.last_job_id, timeout=10)
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_schedule_cron_fields(self, fresh_pool):
        scheduler = _make_scheduler(fresh_pool)
        entry = scheduler.schedule_cron("0 9 * * 1-5", "Tema cron")

        assert entry.cron == "0 9 * * 1-5"
        assert entry.run_at > datetime.utcnow()
        assert entry.run_at.hour == 9
        assert entry.run_at.minute == 0
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_cron_fire_and_reschedule(self, fresh_pool):
        """Forzar el run_at al pasado y verificar disparo + reprogramación."""
        import heapq

        scheduler = _make_scheduler(fresh_pool)
        entry = scheduler.schedule_cron("*/5 * * * *", "Tema cron")

        # Forzar ejecución inmediata (re-registrar con run_at pasado)
        entry.run_at = datetime.utcnow() - timedelta(seconds=1)
        scheduler._heap.clear()
        scheduler._register(entry)

        fired = await _wait_until(lambda: entry.runs >= 1)
        assert fired, "El cron no disparó"

        job = fresh_pool.get(entry.last_job_id)
        assert job is not None
        await fresh_pool.wait(job.job_id, timeout=10)

        # Tras completar debe reprogramarse a una fecha futura
        rescheduled = await _wait_until(lambda: entry.run_at > datetime.utcnow())
        assert rescheduled, "El cron no se reprogramó"
        assert entry.completed is False
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_retry_with_backoff(self):
        """El primer intento falla; con max_retries=1 debe reintentar y completar."""
        _reset_pool_singleton()
        calls = {"n": 0}

        def flaky_runner(tema: str, pipeline: str, config: dict) -> dict:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("fallo transitorio")
            return {"resultado": "ok"}

        pool = CrewPool(max_concurrent=1, runner=flaky_runner)
        scheduler = _make_scheduler(pool)

        try:
            entry = scheduler.schedule_in(
                0.05, "Tema retry", max_retries=1, retry_backoff_seconds=1
            )

            retried = await _wait_until(lambda: entry.runs >= 2, attempts=200, delay=0.1)
            assert retried, "El scheduler no reintentó el job"
            assert entry.attempts == 1

            if entry.last_job_id:
                job = pool.get(entry.last_job_id)
                assert job is not None
                await pool.wait(job.job_id, timeout=10)

            completed = await _wait_until(lambda: entry.completed, attempts=100, delay=0.1)
            assert completed, "El one-shot no se completó tras retry"
        finally:
            await scheduler.stop()
            await pool.shutdown()
            _reset_pool_singleton()


# ============================================
# MetricsCollector Tests
# ============================================
class TestMetricsCollector:
    def test_singleton(self):
        assert MetricsCollector() is MetricsCollector()

    def test_setup_subscriptions_idempotent(self):
        metrics = MetricsCollector()
        metrics.setup_subscriptions()
        metrics.setup_subscriptions()  # no debe duplicar
        assert metrics._subscribed is True

    @pytest.mark.asyncio
    async def test_crew_events_update_metrics(self):
        metrics = MetricsCollector()
        metrics.setup_subscriptions()

        before_total = metrics.crews_total.labels(status="completed")._value.get()  # type: ignore[attr-defined]
        before_active = metrics.crews_active._value.get()  # type: ignore[attr-defined]

        await message_bus.publish(Topics.CREW_STARTED, {"crew_id": "c1", "tema": "x"})
        assert metrics.crews_active._value.get() == before_active + 1  # type: ignore[attr-defined]

        await message_bus.publish(
            Topics.CREW_COMPLETED,
            {"crew_id": "c1", "duration_seconds": 12.5, "result_preview": "ok"},
        )
        assert metrics.crews_total.labels(status="completed")._value.get() == before_total + 1  # type: ignore[attr-defined]
        assert metrics.crews_active._value.get() == before_active  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_tool_events_update_metrics(self):
        metrics = MetricsCollector()
        metrics.setup_subscriptions()

        before = metrics.tool_calls_total.labels(tool="read_file", status="success")._value.get()  # type: ignore[attr-defined]
        await message_bus.publish(Topics.TOOL_COMPLETED, {"tool": "read_file", "status": "success"})
        after = metrics.tool_calls_total.labels(tool="read_file", status="success")._value.get()  # type: ignore[attr-defined]
        assert after == before + 1

    @pytest.mark.asyncio
    async def test_tokens_event_updates_metrics(self):
        metrics = MetricsCollector()
        metrics.setup_subscriptions()

        before = metrics.llm_tokens_total.labels(kind="total")._value.get()  # type: ignore[attr-defined]
        await message_bus.publish(Topics.LLM_TOKENS_USED, {
            "crew_id": "c-tok",
            "total_tokens": 0,  # caso borde: no debe romper
            "prompt_tokens": 0,
            "completion_tokens": 0,
        })
        await message_bus.publish(Topics.LLM_TOKENS_USED, {
            "crew_id": "c-tok2",
            "total_tokens": 150,
            "prompt_tokens": 100,
            "completion_tokens": 50,
        })
        after = metrics.llm_tokens_total.labels(kind="total")._value.get()  # type: ignore[attr-defined]
        assert after == before + 150

    @pytest.mark.asyncio
    async def test_mcp_event_updates_metrics(self):
        metrics = MetricsCollector()
        metrics.setup_subscriptions()

        before = metrics.mcp_calls_total.labels(server="sqlite", status="success")._value.get()  # type: ignore[attr-defined]
        await message_bus.publish(Topics.MCP_TOOL_CALLED, {
            "server": "sqlite", "tool": "query", "status": "success",
        })
        after = metrics.mcp_calls_total.labels(server="sqlite", status="success")._value.get()  # type: ignore[attr-defined]
        assert after == before + 1

    def test_render_returns_prometheus_text(self):
        metrics = MetricsCollector()
        body = metrics.render()
        assert isinstance(body, bytes)
        text = body.decode("utf-8")
        assert "sistema_crews_total" in text
        assert "sistema_crew_duration_seconds" in text
        assert "sistema_llm_tokens_total" in text
        assert "sistema_mcp_calls_total" in text
        assert metrics.content_type.startswith("text/plain")

    def test_snapshot_has_gauges(self):
        metrics = MetricsCollector()
        snap = metrics.snapshot()
        assert "crews_active" in snap
        assert "agents_active" in snap
