import logging
import time

from sqlalchemy.exc import OperationalError

from .jobs import process_one


def main():
    logging.basicConfig(level=logging.INFO)
    logging.info("TALLYVRO worker started")
    while True:
        try:
            if not process_one():
                time.sleep(0.5)
        except OperationalError:
            logging.warning("Database unavailable. Retrying in five seconds.")
            time.sleep(5)


if __name__ == "__main__":
    main()
