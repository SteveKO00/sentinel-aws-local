import logging
import signal
from threading import Event

from .config import Settings
from .worker import Worker


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = Settings.from_env()
    stop = Event()

    def shutdown(signum, frame):
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    clients = [settings.client(name) for name in ("sqs", "s3", "dynamodb")]
    try:
        Worker(settings, *clients).run(stop)
    finally:
        for client in clients:
            client.close()


if __name__ == "__main__":
    main()
