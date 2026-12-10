import os
import pika  # type: ignore
import time
import random
from utils.logger import setup_logger

logger = setup_logger("RabbitMQUtils")


def _credentials():
    """RabbitMQ login from RABBITMQ_USER / RABBITMQ_PASSWORD (set by docker-compose)."""
    user = os.getenv("RABBITMQ_USER")
    password = os.getenv("RABBITMQ_PASSWORD")
    if not user or not password:
        raise RuntimeError("RABBITMQ_USER and RABBITMQ_PASSWORD must be set")
    return pika.PlainCredentials(user, password)


def connect_to_rabbitmq(host, port, queue_configs, retries=20, delay=10):
    for attempt in range(1, retries + 1):
        try:
            logger.info(f"Attempt {attempt}/{retries}: connecting to RabbitMQ at {host}:{port}")
            connection = pika.BlockingConnection(pika.ConnectionParameters(
                host=host, port=port, credentials=_credentials()))
            channel = connection.channel()

            # Process queue configurations
            for config in queue_configs:
                if config['type'] == 'simple':
                    # For queues with exchange_type as 'default'
                    channel.queue_declare(queue=config['name'], durable=True)

                elif config['type'] == 'direct_exchange':
                    # For queues with exchange_type as 'direct'
                    channel.exchange_declare(
                        exchange=config['exchange'],
                        exchange_type='direct',
                        durable=True
                    )
                    # Declare and bind ALL expected stream queues
                    for cam_id in config['routing_key']:
                        queue_name = f"{config['name']}_{cam_id}"
                        channel.queue_declare(queue=queue_name, durable=True)
                        channel.queue_bind(
                            exchange=config['exchange'],
                            queue=queue_name,
                            routing_key=cam_id
                        )

            logger.info("Connected to RabbitMQ successfully")
            return connection, channel
        except (pika.exceptions.AMQPConnectionError, OSError) as e:
            logger.warning(f"Connection failed (attempt {attempt}/{retries}): {e}")
            if attempt == retries:
                raise Exception("Could not connect to RabbitMQ after multiple attempts.")
            time.sleep(delay + random.uniform(0, 2))
