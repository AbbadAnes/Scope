import time

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.session import engine


def init_db(retries: int = 10, delay_s: float = 2.0) -> None:
    last_error: Exception | None = None
    for _ in range(retries):
        try:
            with engine.begin() as conn:
                conn.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            last_error = exc
            time.sleep(delay_s)

    if last_error:
        raise last_error
