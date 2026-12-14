"""Additional LLM guidance. None inherits the default, empty explicitly disables it."""
from __future__ import annotations

import sqlite3

from . import settings


def _v5(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == '5'


def override(conn: sqlite3.Connection, project_id: int) -> str | None:
    if _v5(conn):
        row = conn.execute('SELECT value FROM instructions WHERE project_id=?',(project_id,)).fetchone()
    else:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (f'instructions:{project_id}',)).fetchone()
    return row[0] if row else None


def read(conn: sqlite3.Connection, project_id: int) -> str:
    custom = override(conn,project_id)
    return custom if custom is not None else settings.get('llm_instructions') or ''


def save(conn: sqlite3.Connection, project_id: int, value: str | None) -> None:
    if not conn.execute('SELECT 1 FROM translation_projects WHERE id=?',(project_id,)).fetchone():
        raise ValueError('Unknown project')
    if _v5(conn):
        table, field, key = 'instructions','project_id',project_id
    else:
        table, field, key = 'meta','key',f'instructions:{project_id}'
    if value is None:
        conn.execute(f'DELETE FROM {table} WHERE {field}=?',(key,))
    else:
        conn.execute(f'INSERT INTO {table}({field},value) VALUES (?,?) '
                     f'ON CONFLICT({field}) DO UPDATE SET value=excluded.value',(key,value.strip()))


def append(prompt: str, guidance: str) -> str:
    return prompt + '\n\n' + guidance if guidance else prompt
