"""Unit tests for frame-extractor/utils/rabbitmq_utils.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pika
import pytest

_fe_path = str(Path(__file__).parents[2] / "frame-extractor")
if _fe_path not in sys.path:
    sys.path.insert(0, _fe_path)

from utils.rabbitmq_utils import connect_to_rabbitmq


@pytest.fixture
def mock_pika(monkeypatch):
    """Patch pika.BlockingConnection with a working in-memory stub."""
    channel = MagicMock()
    connection = MagicMock()
    connection.channel.return_value = channel
    monkeypatch.setattr(pika, "BlockingConnection", MagicMock(return_value=connection))
    return connection, channel


class TestConnectToRabbitMQ:
    def test_returns_connection_and_channel(self, mock_pika):
        connection, channel = mock_pika
        result = connect_to_rabbitmq("localhost", 5672, ["q1"])
        assert result == (connection, channel)

    def test_declares_each_queue_as_durable(self, mock_pika):
        _, channel = mock_pika
        connect_to_rabbitmq("localhost", 5672, ["frames_queue", "alert_queue"])
        channel.queue_declare.assert_any_call(queue="frames_queue", durable=True)
        channel.queue_declare.assert_any_call(queue="alert_queue", durable=True)

    def test_declares_all_queues(self, mock_pika):
        _, channel = mock_pika
        queues = ["a", "b", "c"]
        connect_to_rabbitmq("localhost", 5672, queues)
        assert channel.queue_declare.call_count == len(queues)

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

    def test_raises_after_all_retries_exhausted(self, monkeypatch):
        monkeypatch.setattr(
            pika, "BlockingConnection",
            MagicMock(side_effect=pika.exceptions.AMQPConnectionError),
        )
        with patch("time.sleep"):
            with pytest.raises(pika.exceptions.AMQPConnectionError):
                connect_to_rabbitmq("localhost", 5672, [], retries=3)

    def test_sleep_called_between_retries_not_after_last(self, monkeypatch):
        monkeypatch.setattr(
            pika, "BlockingConnection",
            MagicMock(side_effect=pika.exceptions.AMQPConnectionError),
        )
        with patch("time.sleep") as mock_sleep:
            with pytest.raises(pika.exceptions.AMQPConnectionError):
                connect_to_rabbitmq("localhost", 5672, [], retries=3, delay=5)

        # 3 attempts → sleep after attempt 1 and 2 only, not after the final failure
        assert mock_sleep.call_count == 2
