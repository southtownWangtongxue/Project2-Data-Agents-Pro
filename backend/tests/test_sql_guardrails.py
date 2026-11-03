"""SQL 资源护栏测试：长度、超时、行数、输出字节。"""
import asyncio
import json

from app.agents import sql_coder
from app.harness.tools import data_tools


def _run(coro):
    return asyncio.run(coro)


def _ok(rows: list[dict]) -> dict:
    return {"success": True, "data": rows, "error": None}


def test_empty_and_too_long_query_are_rejected(monkeypatch):
    called = False

    async def _should_not_run(*args, **kwargs):
        nonlocal called
        called = True
        return _ok([])

    monkeypatch.setattr(data_tools, "execute_sql", _should_not_run)
    monkeypatch.setattr(data_tools, "get_engine", lambda: object())

    empty = json.loads(_run(data_tools.run_sql("   ", "test")))
    assert empty["success"] is False
    assert "不能为空" in empty["error"]

    too_long = json.loads(
        _run(data_tools.run_sql("x" * (data_tools.MAX_QUERY_CHARS + 1), "test"))
    )
    assert too_long["success"] is False
    assert "字符上限" in too_long["error"]
    assert called is False


def test_timeout_returns_actionable_error(monkeypatch):
    async def _slow(*args, **kwargs):
        await asyncio.sleep(0.2)
        return _ok([])

    monkeypatch.setattr(data_tools, "execute_sql", _slow)
    monkeypatch.setattr(data_tools, "get_engine", lambda: object())
    monkeypatch.setattr(data_tools, "SQL_TIMEOUT_SECONDS", 0.01)

    payload = json.loads(_run(data_tools.run_sql("select 1", "test")))
    assert payload["success"] is False
    assert "超时" in payload["error"]
    assert payload["truncated"] is False


def test_row_cap_marks_truncated(monkeypatch):
    rows = [{"id": i} for i in range(data_tools.MAX_ROWS + 1)]

    async def _many(engine, sql, *, max_rows=None):
        assert max_rows == data_tools.MAX_ROWS + 1
        return _ok(rows)

    monkeypatch.setattr(data_tools, "execute_sql", _many)
    monkeypatch.setattr(data_tools, "get_engine", lambda: object())

    payload = json.loads(_run(data_tools.run_sql("select * from t", "test")))
    assert payload["success"] is True
    assert payload["truncated"] is True
    assert payload["row_count"] == data_tools.MAX_ROWS + 1
    assert payload["returned_rows"] == data_tools.MAX_ROWS
    assert len(payload["rows"]) == data_tools.MAX_ROWS


def test_output_byte_cap_drops_rows(monkeypatch):
    rows = [{"text": "x" * 600} for _ in range(3)]

    async def _big(*args, **kwargs):
        return _ok(rows)

    monkeypatch.setattr(data_tools, "execute_sql", _big)
    monkeypatch.setattr(data_tools, "get_engine", lambda: object())
    monkeypatch.setattr(data_tools, "MAX_OUTPUT_BYTES", 1000)

    raw = _run(data_tools.run_sql("select * from t", "test"))
    payload = json.loads(raw)
    assert payload["success"] is True
    assert payload["truncated"] is True
    assert payload["returned_rows"] == len(payload["rows"])
    assert len(raw.encode("utf-8")) <= 1000


def test_normal_payload_keeps_compatible_fields(monkeypatch):
    async def _small(*args, **kwargs):
        return _ok([{"id": 1, "name": "a"}])

    monkeypatch.setattr(data_tools, "execute_sql", _small)
    monkeypatch.setattr(data_tools, "get_engine", lambda: object())

    payload = json.loads(_run(data_tools.run_sql("select 1", "test")))
    assert payload["success"] is True
    assert payload["truncated"] is False
    assert payload["columns"] == ["id", "name"]
    assert payload["rows"] == [{"id": 1, "name": "a"}]
    assert payload["error"] is None
    assert set(payload) == {
        "success", "sql", "row_count", "returned_rows", "truncated",
        "columns", "rows", "duration_ms", "error",
    }


def test_execute_sql_uses_bounded_fetch_and_pg_timeout():
    class _Result:
        returns_rows = True

        def keys(self):
            return ["id"]

        def fetchmany(self, size):
            assert size == 6
            return [(1,), (2,)]

    class _Conn:
        def __init__(self):
            self.driver_sql = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def exec_driver_sql(self, sql):
            self.driver_sql.append(sql)

        async def execute(self, stmt):
            return _Result()

        async def commit(self):
            return None

    class _Engine:
        class dialect:
            name = "postgresql"

        def __init__(self):
            self.conn = _Conn()

        def connect(self):
            return self.conn

    engine = _Engine()
    result = _run(sql_coder.execute_sql(engine, "select 1", max_rows=5))
    assert result["success"] is True
    assert result["data"] == [{"id": 1}, {"id": 2}]
    assert engine.conn.driver_sql == ["SET LOCAL statement_timeout = 60000"]
