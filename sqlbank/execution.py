"""
Dialect-aware SQL execution.

The Phase 2.6 corpus is read-only. Every execution runs against a fresh database
instance loaded from the question's schema/sample data. SQLite is a development
fallback only; it is never represented as PostgreSQL/MySQL execution.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import re
import secrets
import sqlite3
import time
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from . import config


class ExecutionUnavailable(RuntimeError):
    pass


class QueryRejected(RuntimeError):
    pass


class QueryTimedOut(RuntimeError):
    pass


@dataclass
class ExecutionResult:
    engine: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool = False
    elapsed_ms: float = 0.0
    affected_rows: Optional[int] = None

    def public(self) -> dict:
        return asdict(self)


class SQLExecutionAdapter:
    dialect = ""
    is_native = False

    def available(self) -> bool:
        raise NotImplementedError

    def execute(self, schema_sql: str | None, sample_data_sql: str | None, user_sql: str) -> ExecutionResult:
        raise NotImplementedError

    def execute_reference(self, schema_sql: str | None, sample_data_sql: str | None, reference_sql: str) -> ExecutionResult:
        return self.execute(schema_sql, sample_data_sql, reference_sql)




def _has_multiple_sql_statements(sql: str) -> bool:
    """Conservatively detect multiple top-level SQL statements.

    This intentionally understands quotes/comments only well enough to avoid rejecting
    semicolons inside ordinary string literals and comments. A false positive is safer
    than allowing a second statement onto a shared native database connection.
    """
    statements = 0
    i = 0
    n = len(sql)
    quote = None
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if quote:
            if quote == "--":
                if ch == "\n":
                    quote = None
            elif quote == "/*":
                if ch == "*" and nxt == "/":
                    quote = None
                    i += 1
            elif ch == quote:
                if quote in ("'", '"', "`") and nxt == quote:
                    i += 1
                else:
                    quote = None
            i += 1
            continue
        if ch == "-" and nxt == "-":
            quote = "--"; i += 2; continue
        if ch == "/" and nxt == "*":
            quote = "/*"; i += 2; continue
        if ch in ("'", '"', "`"):
            quote = ch; i += 1; continue
        if ch == ";":
            statements += 1
            if statements > 1:
                return True
        i += 1
    return statements > 1


def _validate_sql_text(sql: str) -> str:
    if not isinstance(sql, str) or not sql.strip():
        raise QueryRejected("SQL query is empty.")
    if len(sql) > config.MAX_SQL_CHARS:
        raise QueryRejected(f"SQL query exceeds the {config.MAX_SQL_CHARS} character limit.")
    return sql.strip()


def _validate_user_statement(sql: str) -> str:
    """Validate the one statement a learner is allowed to submit."""
    sql = _validate_sql_text(sql)
    if _has_multiple_sql_statements(sql):
        raise QueryRejected("Submit one SQL statement at a time.")
    return sql


def _split_setup_script(sql: str | None) -> list[str]:
    """Split trusted corpus setup SQL without splitting literals or comments.

    Setup data frequently contains multiple INSERT statements.  PyMySQL
    deliberately disables multi-statement execution, so native MySQL setup
    must execute these one at a time.  Corpus scripts do not use stored
    procedures or custom delimiters, which makes semicolon splitting suitable.
    """
    if not sql or not sql.strip():
        return []
    sql = _repair_corpus_setup_sql(sql)
    parts: list[str] = []
    start = 0
    i = 0
    quote = None
    while i < len(sql):
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ""
        if quote:
            if quote == "--":
                if ch == "\n":
                    quote = None
            elif quote == "/*":
                if ch == "*" and nxt == "/":
                    quote = None
                    i += 1
            elif ch == quote:
                # SQL escapes a quote in a string/identifier by doubling it.
                if quote in ("'", '"') and nxt == quote:
                    i += 1
                elif quote == "`" and nxt == "`":
                    i += 1
                else:
                    quote = None
            i += 1
            continue
        if ch == "-" and nxt == "-":
            quote = "--"; i += 2; continue
        if ch == "/" and nxt == "*":
            quote = "/*"; i += 2; continue
        if ch in ("'", '"', "`"):
            quote = ch; i += 1; continue
        if ch == ";":
            statement = sql[start:i].strip()
            if statement:
                parts.append(statement)
            start = i + 1
        i += 1
    statement = sql[start:].strip()
    if statement:
        parts.append(statement)
    return parts


def _repair_corpus_setup_sql(sql: str) -> str:
    """Repair known line-wrap artifacts in imported corpus setup SQL.

    A small number of historical dataset exports wrapped tokens at a fixed
    column boundary (for example ``V\\nALUES``).  Keeping the corpus immutable
    means the execution boundary is the right place to repair those artifacts;
    quoted sample values are intentionally left untouched.
    """
    sql = re.sub(r"\bV\s+ALUES\b", "VALUES", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bprice_per_nigh\s+t\b", "price_per_night", sql, flags=re.IGNORECASE)
    return sql


class SQLiteAdapter(SQLExecutionAdapter):
    dialect = "sqlite"
    is_native = True

    def available(self) -> bool:
        return True

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = None
        conn.execute("PRAGMA foreign_keys = ON")

        # Block SQLite capabilities that could escape the per-execution sandbox.
        denied = {
            getattr(sqlite3, "SQLITE_ATTACH", -1),
            getattr(sqlite3, "SQLITE_DETACH", -1),
        }
        def authorizer(action, arg1, arg2, dbname, source):
            if action in denied:
                return sqlite3.SQLITE_DENY
            # User SQL never needs to change connection-level PRAGMAs.
            if action == getattr(sqlite3, "SQLITE_PRAGMA", -999):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(authorizer)
        return conn

    def _run_with_limits(self, conn: sqlite3.Connection, sql: str):
        started = time.perf_counter()
        deadline = started + config.QUERY_TIMEOUT_MS / 1000.0
        instructions = 0
        def progress():
            nonlocal instructions
            instructions += 1000
            if instructions > config.MAX_ROWS_SCANNED:
                return 1
            if time.perf_counter() > deadline:
                return 1
            return 0
        conn.set_progress_handler(progress, 1000)
        try:
            cur = conn.execute(sql)
            elapsed = (time.perf_counter() - started) * 1000
            return cur, elapsed
        except sqlite3.OperationalError as exc:
            msg = str(exc)
            if "interrupted" in msg.lower():
                if instructions > config.MAX_ROWS_SCANNED:
                    raise QueryTimedOut(f"Query exceeded the configured scan limit ({config.MAX_ROWS_SCANNED} VM steps).") from exc
                raise QueryTimedOut(f"Query exceeded the {config.QUERY_TIMEOUT_MS} ms execution limit.") from exc
            raise
        finally:
            conn.set_progress_handler(None, 0)

    def execute(self, schema_sql: str | None, sample_data_sql: str | None, user_sql: str) -> ExecutionResult:
        user_sql = _validate_user_statement(user_sql)
        conn = self._connect()
        try:
            setup_start = time.perf_counter()
            if schema_sql:
                conn.executescript(_repair_corpus_setup_sql(schema_sql))
            if sample_data_sql:
                conn.executescript(_repair_corpus_setup_sql(sample_data_sql))
            if (time.perf_counter() - setup_start) * 1000 > config.SETUP_TIMEOUT_MS:
                raise QueryTimedOut("Database setup exceeded the configured limit.")
            try:
                cur, elapsed = self._run_with_limits(conn, user_sql)
            except sqlite3.ProgrammingError as exc:
                # sqlite3.execute rejects multiple statements, which is exactly what we want.
                raise QueryRejected("Submit one SQL statement at a time.") from exc
            if cur.description:
                cols = [d[0] for d in cur.description]
                rows = cur.fetchmany(config.MAX_ROWS_RETURNED + 1)
                truncated = len(rows) > config.MAX_ROWS_RETURNED
                if truncated:
                    rows = rows[:config.MAX_ROWS_RETURNED]
                return ExecutionResult(
                    engine="sqlite",
                    columns=cols,
                    rows=[list(r) for r in rows],
                    row_count=len(rows),
                    truncated=truncated,
                    elapsed_ms=round(elapsed, 2),
                    affected_rows=None,
                )
            return ExecutionResult(
                engine="sqlite",
                columns=[],
                rows=[],
                row_count=0,
                truncated=False,
                elapsed_ms=round(elapsed, 2),
                affected_rows=cur.rowcount if cur.rowcount >= 0 else None,
            )
        except sqlite3.Error as exc:
            raise QueryRejected(f"SQL execution error: {exc}") from exc
        finally:
            conn.close()


class PostgreSQLAdapter(SQLExecutionAdapter):
    dialect = "postgresql"
    is_native = True

    def __init__(self):
        self._psycopg = None
        try:
            import psycopg  # type: ignore
            self._psycopg = psycopg
        except Exception:
            self._psycopg = None

    def available(self) -> bool:
        return bool(self._psycopg and config.POSTGRES_DSN)

    def _connect(self):
        if not self.available():
            raise ExecutionUnavailable("PostgreSQL runtime is not configured.")
        try:
            return self._psycopg.connect(
                config.POSTGRES_DSN,
                autocommit=False,
                connect_timeout=max(1, int(config.QUERY_TIMEOUT_MS / 1000)),
            )
        except Exception as exc:
            raise ExecutionUnavailable(f"PostgreSQL connection failed: {exc}") from exc

    def execute(self, schema_sql: str | None, sample_data_sql: str | None, user_sql: str) -> ExecutionResult:
        user_sql = _validate_user_statement(user_sql)
        conn = self._connect()
        started = time.perf_counter()
        try:
            with conn.cursor() as cur:
                # Everything runs inside one scratch transaction and is rolled back before
                # the connection closes, so user DDL/DML cannot persist into the configured DB.
                # PostgreSQL does not allow bind placeholders in SET syntax:
                # psycopg would send ``$1`` and PostgreSQL reports a syntax
                # error.  These values are application integers, so embedding
                # the validated integer is safe here.
                setup_timeout = max(1, int(config.SETUP_TIMEOUT_MS))
                query_timeout = max(1, int(config.QUERY_TIMEOUT_MS))
                cur.execute(f"SET LOCAL statement_timeout = {setup_timeout}")
                cur.execute(f"SET LOCAL idle_in_transaction_session_timeout = {setup_timeout}")
                if schema_sql:
                    cur.execute(_repair_corpus_setup_sql(schema_sql))
                if sample_data_sql:
                    cur.execute(_repair_corpus_setup_sql(sample_data_sql))
                cur.execute(f"SET LOCAL statement_timeout = {query_timeout}")
                cur.execute(user_sql)
                elapsed = (time.perf_counter() - started) * 1000
                if cur.description:
                    columns = [str(d.name) for d in cur.description]
                    rows = cur.fetchmany(config.MAX_ROWS_RETURNED + 1)
                    truncated = len(rows) > config.MAX_ROWS_RETURNED
                    if truncated:
                        rows = rows[:config.MAX_ROWS_RETURNED]
                    return ExecutionResult(
                        engine="postgresql",
                        columns=columns,
                        rows=[list(r) for r in rows],
                        row_count=len(rows),
                        truncated=truncated,
                        elapsed_ms=round(elapsed, 2),
                        affected_rows=None,
                    )
                return ExecutionResult(
                    engine="postgresql",
                    columns=[],
                    rows=[],
                    row_count=0,
                    elapsed_ms=round(elapsed, 2),
                    affected_rows=cur.rowcount if cur.rowcount >= 0 else None,
                )
        except Exception as exc:
            message = str(exc)
            lowered = message.lower()
            if "statement timeout" in lowered or "canceling statement due to statement timeout" in lowered:
                raise QueryTimedOut(f"Query exceeded the {config.QUERY_TIMEOUT_MS} ms execution limit.") from exc
            if self._psycopg and isinstance(exc, self._psycopg.errors.SyntaxError):
                raise QueryRejected(f"SQL execution error: {message}") from exc
            if self._psycopg and isinstance(exc, self._psycopg.Error):
                raise QueryRejected(f"SQL execution error: {message}") from exc
            raise ExecutionUnavailable(f"PostgreSQL execution failed: {message}") from exc
        finally:
            try:
                conn.rollback()
            finally:
                conn.close()


class MySQLAdapter(SQLExecutionAdapter):
    dialect = "mysql"
    is_native = True

    def __init__(self):
        self._driver = None
        self._driver_name = None
        try:
            import pymysql  # type: ignore
            self._driver = pymysql
            self._driver_name = "pymysql"
        except Exception:
            self._driver = None

    def available(self) -> bool:
        return bool(self._driver and config.MYSQL_DSN)

    def _connection_options(self, database: str | None = None) -> dict[str, Any]:
        """Translate a ``mysql://`` URL into the PyMySQL connect arguments."""
        dsn = urlparse(config.MYSQL_DSN)
        if dsn.scheme not in {"mysql", "mysql+pymysql"} or not dsn.hostname:
            raise ExecutionUnavailable(
                "SQLBANK_MYSQL_DSN must be a mysql://user:password@host:port/database URL."
            )
        options: dict[str, Any] = {
            "host": dsn.hostname,
            "port": dsn.port or 3306,
            "user": unquote(dsn.username or ""),
            "password": unquote(dsn.password or ""),
            "autocommit": False,
        }
        query = parse_qs(dsn.query, keep_blank_values=True)
        for key in ("charset", "unix_socket", "ssl_ca", "ssl_cert", "ssl_key"):
            if query.get(key):
                options[key] = query[key][-1]
        for key in ("connect_timeout", "read_timeout", "write_timeout"):
            if query.get(key):
                try:
                    options[key] = int(query[key][-1])
                except ValueError as exc:
                    raise ExecutionUnavailable(f"Invalid {key} in SQLBANK_MYSQL_DSN.") from exc
        if database is not None:
            options["database"] = database
        return options

    def _connect(self, database: str | None = None):
        if not self.available():
            raise ExecutionUnavailable("MySQL runtime is not configured.")
        try:
            return self._driver.connect(**self._connection_options(database))
        except Exception as exc:
            raise ExecutionUnavailable(f"MySQL connection failed: {exc}") from exc

    @staticmethod
    def _quote_identifier(identifier: str) -> str:
        return "`" + identifier.replace("`", "``") + "`"

    def _scratch_database_name(self) -> str:
        prefix = config.MYSQL_SCRATCH_PREFIX
        if not re.fullmatch(r"[A-Za-z0-9_]+", prefix):
            raise ExecutionUnavailable("SQLBANK_MYSQL_SCRATCH_PREFIX may contain only letters, digits, and underscores.")
        # MySQL identifiers are capped at 64 characters.
        suffix = secrets.token_hex(12)
        return (prefix[:64 - len(suffix)] + suffix)[:64]

    @staticmethod
    def _execute_script(cur, sql: str | None) -> None:
        for statement in _split_setup_script(sql):
            cur.execute(statement)

    def _is_driver_error(self, exc: Exception) -> bool:
        error = getattr(self._driver, "MySQLError", None)
        return bool(error and isinstance(exc, error))

    @staticmethod
    def _is_timeout(exc: Exception) -> bool:
        code = exc.args[0] if getattr(exc, "args", None) else None
        return code in {1317, 3024} or "maximum statement execution time" in str(exc).lower()

    def execute(self, schema_sql: str | None, sample_data_sql: str | None, user_sql: str) -> ExecutionResult:
        user_sql = _validate_user_statement(user_sql)
        admin = self._connect()
        scratch_name = self._scratch_database_name()
        scratch = None
        started = time.perf_counter()
        try:
            with admin.cursor() as cur:
                cur.execute(f"CREATE DATABASE {self._quote_identifier(scratch_name)}")
            scratch = self._connect(scratch_name)
            with scratch.cursor() as cur:
                # MySQL's MAX_EXECUTION_TIME is measured in milliseconds and
                # applies to SELECT statements, the queries learners run here.
                cur.execute("SET SESSION MAX_EXECUTION_TIME = %s", (config.SETUP_TIMEOUT_MS,))
                self._execute_script(cur, schema_sql)
                self._execute_script(cur, sample_data_sql)
                cur.execute("SET SESSION MAX_EXECUTION_TIME = %s", (config.QUERY_TIMEOUT_MS,))
                cur.execute(user_sql)
                elapsed = (time.perf_counter() - started) * 1000
                if cur.description:
                    columns = [str(d[0]) for d in cur.description]
                    rows = cur.fetchmany(config.MAX_ROWS_RETURNED + 1)
                    truncated = len(rows) > config.MAX_ROWS_RETURNED
                    if truncated:
                        rows = rows[:config.MAX_ROWS_RETURNED]
                    return ExecutionResult(
                        engine="mysql", columns=columns, rows=[list(r) for r in rows],
                        row_count=len(rows), truncated=truncated, elapsed_ms=round(elapsed, 2),
                    )
                return ExecutionResult(
                    engine="mysql", columns=[], rows=[], row_count=0,
                    elapsed_ms=round(elapsed, 2),
                    affected_rows=cur.rowcount if cur.rowcount >= 0 else None,
                )
        except Exception as exc:
            if self._is_timeout(exc):
                raise QueryTimedOut(f"Query exceeded the {config.QUERY_TIMEOUT_MS} ms execution limit.") from exc
            if self._is_driver_error(exc):
                raise QueryRejected(f"SQL execution error: {exc}") from exc
            if isinstance(exc, (QueryRejected, QueryTimedOut, ExecutionUnavailable)):
                raise
            raise ExecutionUnavailable(f"MySQL execution failed: {exc}") from exc
        finally:
            if scratch is not None:
                try:
                    scratch.close()
                except Exception:
                    pass
            try:
                with admin.cursor() as cur:
                    cur.execute(f"DROP DATABASE IF EXISTS {self._quote_identifier(scratch_name)}")
            finally:
                admin.close()

def build_adapters() -> dict[str, SQLExecutionAdapter]:
    adapters: dict[str, SQLExecutionAdapter] = {
        "sqlite": SQLiteAdapter(),
        "postgresql": PostgreSQLAdapter(),
        "mysql": MySQLAdapter(),
    }
    return adapters
