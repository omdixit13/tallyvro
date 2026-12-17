from sqlalchemy import create_engine, text

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True, hide_parameters=True,
                       connect_args={"options": "-c timezone=UTC"})


def q(conn, sql, **params):
    return conn.execute(text(sql), params)


def one(conn, sql, **params):
    row = q(conn, sql, **params).mappings().one_or_none()
    return dict(row) if row is not None else None


def all_rows(conn, sql, **params):
    return [dict(row) for row in q(conn, sql, **params).mappings()]
