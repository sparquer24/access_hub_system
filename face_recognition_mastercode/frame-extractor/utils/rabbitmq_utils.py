import os
import time
import random
import pika  # type: ignore
from utils.logger import setup_logger

logger = setup_logger("RabbitMQUtils")


def _credentials():
    """RabbitMQ login from RABBITMQ_USER / RABBITMQ_PASSWORD (set by docker-compose)."""
    user = os.getenv("RABBITMQ_USER")
    password = os.getenv("RABBITMQ_PASSWORD")
    if not user or not password:
        raise RuntimeError("RABBITMQ_USER and RABBITMQ_PASSWORD must be set")
    return pika.PlainCredentials(user, password)


def connect_to_rabbitmq(host, port, queue_names, retries=10, delay=5):
    for attempt in range(1, retries + 1):
        try:
            logger.info(f"Attempt {attempt}/{retries}: connecting to RabbitMQ at {host}:{port}")
            connection = pika.BlockingConnection(pika.ConnectionParameters(
                host=host, port=port, credentials=_credentials()))
            channel = connection.channel()
            for queue in queue_names:
                channel.queue_declare(queue=queue, durable=True)
            logger.info("Connected to RabbitMQ successfully")
            return connection, channel
        except (pika.exceptions.AMQPConnectionError, OSError) as e:
            logger.warning(f"Connection failed (attempt {attempt}/{retries}): {e}")
            if attempt == retries:
                raise
            time.sleep(delay + random.uniform(0, 2))
