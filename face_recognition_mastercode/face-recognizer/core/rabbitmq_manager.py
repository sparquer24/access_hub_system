from utils.rabbitmq_utils import connect_to_rabbitmq
from utils.logger import setup_logger

logger = setup_logger("RabbitMQManager")

class RabbitMQManager:
    """Manages RabbitMQ connections and queue configurations"""
    
    def __init__(self, host, port, input_queue, stream_queue, alert_queue):
        self.host = host
        self.port = port
        self.input_queue = input_queue
        self.stream_queue = stream_queue
        self.alert_queue = alert_queue

        queue_configs = [
            {
                'type': 'simple',
                'name': input_queue
            },
            {
                'type': 'simple',
                'name': alert_queue
            }
        ]
        
        self.connection, self.channel = connect_to_rabbitmq(host, port, queue_configs)
    
    def get_channel(self):
        return self.channel