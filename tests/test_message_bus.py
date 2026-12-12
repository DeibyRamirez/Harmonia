"""Tests para Message Bus."""
import pytest
import asyncio
from src.core.message_bus import (
    MessageBus,
    message_bus,
    Event,
    Topics,
)


class TestMessageBusSingleton:
    """Tests para singleton."""

    def test_message_bus_singleton(self):
        bus1 = MessageBus()
        bus2 = MessageBus()
        assert bus1 is bus2

    def test_global_instance(self):
        assert message_bus is not None
        assert isinstance(message_bus, MessageBus)


class TestEvent:
    """Tests para Event dataclass."""

    def test_event_creation(self):
        event = Event(topic="test.topic", payload={"key": "value"})
        assert event.topic == "test.topic"
        assert event.payload == {"key": "value"}
        assert event.event_id is not None
        assert len(event.event_id) == 8
        assert event.timestamp is not None

    def test_event_with_optional_fields(self):
        event = Event(
            topic="test.topic",
            payload={},
            source="test_source",
            correlation_id="corr_123",
        )
        assert event.source == "test_source"
        assert event.correlation_id == "corr_123"


class TestSubscription:
    """Tests para suscripción y publicación."""

    @pytest.fixture(autouse=True)
    def clear_bus(self):
        """Limpia bus antes y después de cada test."""
        message_bus.clear_topic("test.topic")
        message_bus.clear_topic("test.other")
        message_bus.clear_history()
        yield
        message_bus.clear_topic("test.topic")
        message_bus.clear_topic("test.other")
        message_bus.clear_history()

    def test_subscribe_sync(self):
        received = []

        def handler(event):
            received.append(event)

        message_bus.subscribe("test.topic", handler)
        assert message_bus.get_subscriber_count("test.topic") == 1

        # Publicar
        message_bus.publish_sync("test.topic", {"data": "hello"})

        assert len(received) == 1
        assert received[0].topic == "test.topic"
        assert received[0].payload == {"data": "hello"}

    def test_subscribe_multiple_handlers(self):
        received1 = []
        received2 = []

        def handler1(event):
            received1.append(event)

        def handler2(event):
            received2.append(event)

        message_bus.subscribe("test.topic", handler1)
        message_bus.subscribe("test.topic", handler2)

        message_bus.publish_sync("test.topic", {"data": "multi"})

        assert len(received1) == 1
        assert len(received2) == 1

    def test_unsubscribe(self):
        received = []

        def handler(event):
            received.append(event)

        message_bus.subscribe("test.topic", handler)
        message_bus.unsubscribe("test.topic", handler)

        message_bus.publish_sync("test.topic", {"data": "test"})
        assert len(received) == 0

    def test_clear_topic(self):
        def handler(event):
            pass

        message_bus.subscribe("test.topic", handler)
        message_bus.subscribe("test.topic", handler)
        assert message_bus.get_subscriber_count("test.topic") == 2

        count = message_bus.clear_topic("test.topic")
        assert count == 2
        assert message_bus.get_subscriber_count("test.topic") == 0

    @pytest.mark.asyncio
    async def test_subscribe_async(self):
        received = []

        async def handler(event):
            received.append(event)
            await asyncio.sleep(0.01)  # Simular trabajo async

        message_bus.subscribe_async("test.topic", handler)

        await message_bus.publish("test.topic", {"async": True})

        assert len(received) == 1
        assert received[0].payload == {"async": True}

    @pytest.mark.asyncio
    async def test_publish_mixed_sync_async(self):
        sync_received = []
        async_received = []

        def sync_handler(event):
            sync_received.append(event)

        async def async_handler(event):
            async_received.append(event)

        message_bus.subscribe("test.topic", sync_handler)
        message_bus.subscribe_async("test.topic", async_handler)

        results = await message_bus.publish("test.topic", {"mixed": True})

        assert len(sync_received) == 1
        assert len(async_received) == 1
        assert len(results) == 2  # Ambos handlers retornan algo

    @pytest.mark.asyncio
    async def test_publish_sync_dispatches_async_when_loop_bound(self):
        """publish_sync (worker thread) debe despachar handlers async al loop."""
        received = []

        async def async_handler(event):
            received.append(event)

        message_bus.subscribe_async("test.sync.dispatch", async_handler)
        message_bus.bind_loop(asyncio.get_running_loop())

        try:
            message_bus.publish_sync("test.sync.dispatch", {"from": "sync"})
            for _ in range(20):
                if received:
                    break
                await asyncio.sleep(0.05)
            assert len(received) == 1
            assert received[0].payload == {"from": "sync"}
        finally:
            message_bus.unsubscribe_async("test.sync.dispatch", async_handler)

    @pytest.mark.asyncio
    async def test_async_handler_error_handling(self):
        received = []

        async def failing_handler(event):
            raise ValueError("Handler error")

        async def good_handler(event):
            received.append(event)

        message_bus.subscribe_async("test.topic", failing_handler)
        message_bus.subscribe_async("test.topic", good_handler)

        # No debe lanzar excepción, error se captura
        results = await message_bus.publish("test.topic", {"test": True})

        assert len(received) == 1
        assert len(results) == 2
        assert isinstance(results[0], ValueError)  # Error del primer handler
        assert results[1] is None  # Resultado del segundo handler (None)


class TestHistory:
    """Tests para historial de eventos."""

    @pytest.fixture(autouse=True)
    def clear_history(self):
        message_bus.clear_history()
        yield
        message_bus.clear_history()

    def test_history_records_events(self):
        message_bus.publish_sync("test.topic", {"msg": 1})
        message_bus.publish_sync("test.topic", {"msg": 2})
        message_bus.publish_sync("other.topic", {"msg": 3})

        history = message_bus.get_history()
        assert len(history) == 3

        # Filtrar por topic
        topic_history = message_bus.get_history(topic="test.topic")
        assert len(topic_history) == 2
        assert topic_history[0].payload == {"msg": 1}
        assert topic_history[1].payload == {"msg": 2}

    def test_history_limit(self):
        for i in range(10):
            message_bus.publish_sync("test.topic", {"i": i})

        history = message_bus.get_history(limit=5)
        assert len(history) == 5
        # Últimos 5
        assert history[0].payload == {"i": 5}

    def test_clear_history(self):
        message_bus.publish_sync("test.topic", {"msg": 1})
        message_bus.clear_history()
        assert len(message_bus.get_history()) == 0


class TestTopics:
    """Tests para constants de topics."""

    def test_topics_exist(self):
        assert hasattr(Topics, "CREW_STARTED")
        assert hasattr(Topics, "CREW_COMPLETED")
        assert hasattr(Topics, "AGENT_STARTED")
        assert hasattr(Topics, "TASK_COMPLETED")
        assert hasattr(Topics, "MCP_CONNECTED")

    def test_topic_values_are_strings(self):
        for attr in dir(Topics):
            if not attr.startswith("_"):
                value = getattr(Topics, attr)
                assert isinstance(value, str)
                assert "." in value  # Formato "category.action"


class TestLifecycle:
    """Tests para lifecycle del bus."""

    @pytest.mark.asyncio
    async def test_start_stop_preserves_subscriptions(self):
        """stop() no debe borrar el wiring (métricas/WS sobreviven restarts)."""
        bus = MessageBus()
        await bus.start()
        assert bus.is_running is True

        received = []

        def handler(event):
            received.append(event)

        bus.subscribe("lifecycle.test", handler)

        await bus.stop()
        assert bus.is_running is False

        # Tras stop, el handler sigue registrado y se puede publicar
        await bus.publish("lifecycle.test", {"x": 1})
        assert len(received) == 1
        bus.unsubscribe("lifecycle.test", handler)