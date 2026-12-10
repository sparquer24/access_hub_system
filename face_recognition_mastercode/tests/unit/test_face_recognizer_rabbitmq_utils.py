"""Unit tests for face-recognizer/utils/rabbitmq_utils.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pika
import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

from utils.rabbitmq_utils import connect_to_rabbitmq


@pytest.fixture
def mock_pika(monkeypatch):
    channel = MagicMock()
    connection = MagicMock()
    connection.channel.return_value = channel
    monkeypatch.setattr(pika, "BlockingConnection", MagicMock(return_value=connection))
    return connection, channel


class TestConnectToRabbitMQ:
    def test_returns_connection_and_channel(self, mock_pika):
        connection, channel = mock_pika
        result = connect_to_rabbitmq("localhost", 5672, [])
        assert result == (connection, channel)

    def test_passes_host_and_port_to_connection_parameters(self, monkeypatch):
        channel = MagicMock()
        connection = MagicMock()
        connection.channel.return_value = channel
        mock_conn = MagicMock(return_value=connection)
        monkeypatch.setattr(pika, "BlockingConnection", mock_conn)

        connect_to_rabbitmq("myhost", 1234, [])

        params = mock_conn.call_args[0][0]
        assert params.host == "myhost"
        assert params.port == 1234

    def test_empty_queue_configs_makes_no_declare_calls(self, mock_pika):
        _, channel = mock_pika
        connect_to_rabbitmq("localhost", 5672, [])
        channel.queue_declare.assert_not_called()
        channel.exchange_declare.assert_not_called()


class TestSimpleQueueType:
    def test_simple_queue_declared_as_durable(self, mock_pika):
        _, channel = mock_pika
        connect_to_rabbitmq("localhost", 5672, [{"type": "simple", "name": "my_queue"}])
        channel.queue_declare.assert_called_once_with(queue="my_queue", durable=True)

    def test_multiple_simple_queues_all_declared(self, mock_pika):
        _, channel = mock_pika
        configs = [
            {"type": "simple", "name": "queue_a"},
            {"type": "simple", "name": "queue_b"},
            {"type": "simple", "name": "queue_c"},
        ]
        connect_to_rabbitmq("localhost", 5672, configs)
        assert channel.queue_declare.call_count == 3
        channel.queue_declare.assert_any_call(queue="queue_a", durable=True)
        channel.queue_declare.assert_any_call(queue="queue_b", durable=True)
        channel.queue_declare.assert_any_call(queue="queue_c", durable=True)

    def test_simple_type_does_not_call_exchange_declare(self, mock_pika):
        _, channel = mock_pika
        connect_to_rabbitmq("localhost", 5672, [{"type": "simple", "name": "q"}])
        channel.exchange_declare.assert_not_called()


class TestDirectExchangeType:
    def test_exchange_declared_with_direct_type_and_durable(self, mock_pika):
        _, channel = mock_pika
        configs = [{"type": "direct_exchange", "name": "stream", "exchange": "stream_ex", "routing_key": []}]
        connect_to_rabbitmq("localhost", 5672, configs)
        channel.exchange_declare.assert_called_once_with(
            exchange="stream_ex",
            exchange_type="direct",
            durable=True,
        )

    def test_queue_declared_per_cam_id(self, mock_pika):
        _, channel = mock_pika
        configs = [{
            "type": "direct_exchange",
            "name": "stream",
            "exchange": "stream_ex",
            "routing_key": ["cam_001", "cam_002"],
        }]
        connect_to_rabbitmq("localhost", 5672, configs)
        channel.queue_declare.assert_any_call(queue="stream_cam_001", durable=True)
        channel.queue_declare.assert_any_call(queue="stream_cam_002", durable=True)

    def test_queue_name_pattern_is_name_underscore_cam_id(self, mock_pika):
        _, channel = mock_pika
        configs = [{
            "type": "direct_exchange",
            "name": "live_stream",
            "exchange": "ex",
            "routing_key": ["cam_001"],
        }]
        connect_to_rabbitmq("localhost", 5672, configs)
        channel.queue_declare.assert_called_once_with(queue="live_stream_cam_001", durable=True)

    def test_queue_bound_per_cam_id(self, mock_pika):
        _, channel = mock_pika
        configs = [{
            "type": "direct_exchange",
            "name": "stream",
            "exchange": "stream_ex",
            "routing_key": ["cam_001", "cam_002"],
        }]
        connect_to_rabbitmq("localhost", 5672, configs)
        channel.queue_bind.assert_any_call(
            exchange="stream_ex", queue="stream_cam_001", routing_key="cam_001"
        )
        channel.queue_bind.assert_any_call(
            exchange="stream_ex", queue="stream_cam_002", routing_key="cam_002"
        )

    def test_no_queue_or_bind_calls_when_routing_key_is_empty(self, mock_pika):
        _, channel = mock_pika
        configs = [{"type": "direct_exchange", "name": "stream", "exchange": "ex", "routing_key": []}]
        connect_to_rabbitmq("localhost", 5672, configs)
        channel.queue_declare.assert_not_called()
        channel.queue_bind.assert_not_called()


class TestMixedQueueConfigs:
    def test_simple_and_direct_exchange_processed_together(self, mock_pika):
        _, channel = mock_pika
        configs = [
            {"type": "simple", "name": "input_queue"},
            {
                "type": "direct_exchange",
                "name": "stream",
                "exchange": "stream_ex",
                "routing_key": ["cam_001"],
            },
        ]
        connect_to_rabbitmq("localhost", 5672, configs)

        channel.queue_declare.assert_any_call(queue="input_queue", durable=True)
        channel.queue_declare.assert_any_call(queue="stream_cam_001", durable=True)
        channel.exchange_declare.assert_called_once_with(
            exchange="stream_ex", exchange_type="direct", durable=True
        )


class TestRetryBehavior:
    def test_retries_on_connection_error(self, monkeypatch):
        channel = MagicMock()
        connection = MagicMock()
        connection.channel.return_value = channel
        mock_conn = MagicMock(side_effect=[
            pika.exceptions.AMQPConnectionError,
            pika.exceptions.AMQPConnectionError,
            connection,
        ])
        monkeypatch.setattr(pika, "BlockingConnection", mock_conn)

        with patch("time.sleep"):
            result = connect_to_rabbitmq("localhost", 5672, [], retries=3)

        assert result == (connection, channel)
        assert mock_conn.call_count == 3

    def test_raises_generic_exception_after_all_retries_exhausted(self, monkeypatch):
        monkeypatch.setattr(
            pika, "BlockingConnection",
            MagicMock(side_effect=pika.exceptions.AMQPConnectionError),
        )
        with patch("time.sleep"):
            with pytest.raises(Exception, match="Could not connect to RabbitMQ"):
                connect_to_rabbitmq("localhost", 5672, [], retries=3)

    def test_sleep_called_between_retries_not_after_last(self, monkeypatch):
        monkeypatch.setattr(
            pika, "BlockingConnection",
            MagicMock(side_effect=pika.exceptions.AMQPConnectionError),
        )
        with patch("time.sleep") as mock_sleep:
            with pytest.raises(Exception):
                connect_to_rabbitmq("localhost", 5672, [], retries=3, delay=5)

        assert mock_sleep.call_count == 2

    def test_sleep_uses_configured_delay(self, monkeypatch):
        monkeypatch.setattr(
            pika, "BlockingConnection",
            MagicMock(side_effect=pika.exceptions.AMQPConnectionError),
        )
        with patch("time.sleep") as mock_sleep:
            with pytest.raises(Exception):
                connect_to_rabbitmq("localhost", 5672, [], retries=2, delay=7)

        # The configured delay plus 0-2 s of jitter, so replicas don't retry in lockstep
        waited = mock_sleep.call_args.args[0]
        assert 7 <= waited <= 9
