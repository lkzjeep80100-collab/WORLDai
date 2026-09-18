from __future__ import annotations

from pathlib import Path
import json
import sqlite3
import sys


MEMORY_ROOT = Path(__file__).resolve().parents[1]
SRC = MEMORY_ROOT / "src"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memory_engine import (
    MEMORY_DOMAINS,
    MEMORY_LAYERS,
    MemoryRecord,
)
from storage import MemoryStorage


class SQLiteMemoryStorage(MemoryStorage):
    """
    SQLite persistence adapter for CORE Memory.

    SQLite is an implementation detail. CORE Memory itself remains
    storage-independent.
    """

    DB_VERSION = 1

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row

        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")

        self._initialize()

    def _initialize(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,

                domain TEXT NOT NULL,
                layer TEXT NOT NULL,

                title TEXT NOT NULL,
                value_json TEXT NOT NULL,

                status TEXT NOT NULL,
                confidence REAL NOT NULL,

                source_type TEXT NOT NULL,

                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                supersedes TEXT NULL,

                tags_json TEXT NOT NULL DEFAULT '[]',

                FOREIGN KEY (supersedes)
                    REFERENCES memories(id)
                    ON DELETE RESTRICT
            );

            CREATE INDEX IF NOT EXISTS idx_memories_domain
                ON memories(domain);

            CREATE INDEX IF NOT EXISTS idx_memories_layer
                ON memories(layer);

            CREATE INDEX IF NOT EXISTS idx_memories_status
                ON memories(status);

            CREATE INDEX IF NOT EXISTS idx_memories_supersedes
                ON memories(supersedes);

            CREATE INDEX IF NOT EXISTS idx_memories_updated
                ON memories(updated_at);
            """
        )

        self.conn.execute(
            """
            INSERT INTO metadata(key, value)
            VALUES('db_version', ?)
            ON CONFLICT(key) DO NOTHING
            """,
            (str(self.DB_VERSION),),
        )

        self.conn.execute(
            """
            INSERT INTO metadata(key, value)
            VALUES('entity', 'CORE')
            ON CONFLICT(key) DO NOTHING
            """
        )

        self.conn.execute(
            """
            INSERT INTO metadata(key, value)
            VALUES('system', 'WorldAI')
            ON CONFLICT(key) DO NOTHING
            """
        )

        self.conn.commit()

    def _validate_record(self, record: MemoryRecord) -> None:
        if record.domain not in MEMORY_DOMAINS:
            raise ValueError(f"Invalid memory domain: {record.domain}")

        if record.layer not in MEMORY_LAYERS:
            raise ValueError(f"Invalid memory layer: {record.layer}")

        if not 0.0 <= record.confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")

    @staticmethod
    def _decode(row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=row["id"],
            domain=row["domain"],
            layer=row["layer"],
            title=row["title"],
            value=json.loads(row["value_json"]),
            status=row["status"],
            confidence=float(row["confidence"]),
            source_type=row["source_type"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            supersedes=row["supersedes"],
            tags=tuple(json.loads(row["tags_json"])),
        )

    def save(self, record: MemoryRecord) -> None:
        self._validate_record(record)

        value_json = json.dumps(
            record.value,
            ensure_ascii=False,
            separators=(",", ":"),
        )

        tags_json = json.dumps(
            list(record.tags),
            ensure_ascii=False,
            separators=(",", ":"),
        )

        with self.conn:
            if record.supersedes is not None:
                previous = self.conn.execute(
                    "SELECT id FROM memories WHERE id = ?",
                    (record.supersedes,),
                ).fetchone()

                if previous is None:
                    raise ValueError(
                        f"Cannot supersede unknown memory: "
                        f"{record.supersedes}"
                    )

            self.conn.execute(
                """
                INSERT INTO memories(
                    id,
                    domain,
                    layer,
                    title,
                    value_json,
                    status,
                    confidence,
                    source_type,
                    created_at,
                    updated_at,
                    supersedes,
                    tags_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.domain,
                    record.layer,
                    record.title,
                    value_json,
                    record.status,
                    record.confidence,
                    record.source_type,
                    record.created_at,
                    record.updated_at,
                    record.supersedes,
                    tags_json,
                ),
            )

            # Preserve history rather than deleting the previous state.
            if record.supersedes is not None:
                self.conn.execute(
                    """
                    UPDATE memories
                    SET status = 'superseded',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        record.updated_at,
                        record.supersedes,
                    ),
                )

    def get(self, record_id: str) -> MemoryRecord | None:
        row = self.conn.execute(
            "SELECT * FROM memories WHERE id = ?",
            (record_id,),
        ).fetchone()

        return None if row is None else self._decode(row)

    def search(
        self,
        *,
        domain: str | None = None,
        layer: str | None = None,
        status: str | None = "current",
        limit: int = 100,
    ) -> list[MemoryRecord]:

        if limit < 1:
            raise ValueError("limit must be >= 1")

        clauses: list[str] = []
        params: list[object] = []

        if domain is not None:
            if domain not in MEMORY_DOMAINS:
                raise ValueError(f"Invalid memory domain: {domain}")

            clauses.append("domain = ?")
            params.append(domain)

        if layer is not None:
            if layer not in MEMORY_LAYERS:
                raise ValueError(f"Invalid memory layer: {layer}")

            clauses.append("layer = ?")
            params.append(layer)

        if status is not None:
            clauses.append("status = ?")
            params.append(status)

        query = "SELECT * FROM memories"

        if clauses:
            query += " WHERE " + " AND ".join(clauses)

        query += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)

        rows = self.conn.execute(query, params).fetchall()

        return [self._decode(row) for row in rows]

    def history(self, record_id: str) -> list[MemoryRecord]:
        """
        Follow the supersedes chain backwards.

        Returns newest -> oldest.
        """

        result: list[MemoryRecord] = []
        seen: set[str] = set()

        current = self.get(record_id)

        while current is not None:
            if current.id in seen:
                raise RuntimeError("Memory history cycle detected")

            seen.add(current.id)
            result.append(current)

            if current.supersedes is None:
                break

            current = self.get(current.supersedes)

        return result

    def count(self) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS total FROM memories"
        ).fetchone()

        return int(row["total"])

    def close(self) -> None:
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
