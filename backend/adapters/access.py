"""One SQLAlchemy connection per transaction. Never keep one across an upstream call."""
from collections.abc import Iterator
from datetime import datetime
import os
from typing import Any
from fastapi import Request
from sqlalchemy import Connection, NestedTransaction,create_engine,text
from sqlalchemy.engine import URL
from adapters.private_files import private_text
from shared.core import Principal,require

def database_url() -> str | URL:
    if "MV_DB_PASSWORD_FILE" in os.environ:
        if "DATABASE_URL" in os.environ:
            raise ValueError("Ambiguous database settings")
        return URL.create("postgresql+psycopg",username="mandivoice",host="db",port=5432,
                          database="mandivoice",password=private_text("MV_DB_PASSWORD_FILE"))
    return os.environ["DATABASE_URL"]


# Pooled psycopg connections can outlive a schema upgrade or switch search paths.
# A server-prepared SELECT with an old row type fails with SQLSTATE 0A000, even
# after a successful decision. Keep bound parameters, but replan each statement.
engine=create_engine(database_url(), pool_size=5,max_overflow=2,pool_timeout=5,
                     pool_pre_ping=True,hide_parameters=True,connect_args={"prepare_threshold":None,"options":"-c timezone=UTC -c lock_timeout=4000 -c statement_timeout=12000"})

class Sql:
    def __init__(self,connection:Connection):
        self.conn=connection
    def one(self,sql:str,**params:Any)->dict[str,Any]|None:
        row=self.conn.execute(text(sql),params).mappings().first()
        return dict(row) if row is not None else None
    def all(self,sql:str,**params:Any)->list[dict[str,Any]]:
        return [dict(row) for row in self.conn.execute(text(sql),params).mappings()]
    def run(self,sql:str,**params:Any)->int:
        return self.conn.execute(text(sql),params).rowcount
    def savepoint(self) -> NestedTransaction:
        return self.conn.begin_nested()

    def now(self)->datetime:
        now:datetime=self.conn.execute(text("select clock_timestamp()")).scalar_one()
        return now

def database()->Iterator[Sql]:
    with engine.begin() as conn:
        yield Sql(conn)

def snapshot()->Iterator[Sql]:
    with engine.begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        yield Sql(conn)

def principal(request:Request)->Principal:
    from adapters.identity_http import authenticate, check_csrf
    token=request.cookies.get("mv_session","")
    require(token,"UNAUTHORIZED",401)
    with engine.begin() as conn:
        p=authenticate(Sql(conn),token)
    if request.method not in ("GET","HEAD","OPTIONS"):
        check_csrf(token,request.headers.get("x-csrf-token",""))
    return p
