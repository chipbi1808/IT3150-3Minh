"""Small durable resource store for the single-user demo."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(value):
    return digest(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    )


def uid():
    return uuid4().hex


class WebError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


class Store:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.root.mkdir(parents=True, exist_ok=True)
        self.root = self.root.resolve()
        with self.transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS resources (id TEXT PRIMARY KEY, kind TEXT NOT NULL, data TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS intents (scope TEXT, key TEXT, hash TEXT, resource TEXT, PRIMARY KEY(scope,key))"
            )

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.root / "web.sqlite3", timeout=15)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def path(self, relative):
        path = self.root / relative
        if not path.resolve().is_relative_to(self.root) or path == self.root:
            raise WebError("INVALID_ARTIFACT_PATH", 409)
        # Refuse symlinked artifacts, even when their target happens to be inside root.
        if any(p.is_symlink() for p in [path, *path.parents] if p != self.root.parent):
            raise WebError("INVALID_ARTIFACT_PATH", 409)
        return path

    def get(self, db, identity, kind):
        row = db.execute(
            "SELECT data FROM resources WHERE id=? AND kind=?", (identity, kind)
        ).fetchone()
        if row is None:
            raise WebError("NOT_FOUND", 404)
        return json.loads(row[0])

    def save(self, db, kind, value):
        db.execute(
            "INSERT INTO resources VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (value["id"], kind, json.dumps(value, ensure_ascii=False, allow_nan=False)),
        )

    def delete(self, db, identity, kind):
        db.execute("DELETE FROM resources WHERE id=? AND kind=?", (identity, kind))

    def delete_intents_for_scopes(self, db, scopes):
        if not scopes:
            return
        placeholders = ",".join("?" for _ in scopes)
        db.execute(f"DELETE FROM intents WHERE scope IN ({placeholders})", tuple(scopes))

    def delete_intents_for_resources(self, db, resource_ids):
        if not resource_ids:
            return
        ids = list(resource_ids)
        for index in range(0, len(ids), 500):
            batch = ids[index : index + 500]
            placeholders = ",".join("?" for _ in batch)
            db.execute(
                f"DELETE FROM intents WHERE resource IN ({placeholders})",
                tuple(batch),
            )

    def list(self, db, kind):
        return [
            json.loads(row[0])
            for row in db.execute(
                "SELECT data FROM resources WHERE kind=? ORDER BY rowid DESC", (kind,)
            )
        ]

    def replay(self, db, scope, key, request_hash):
        if not key or len(key) > 128 or any(ord(c) < 33 or ord(c) > 126 for c in key):
            raise WebError("IDEMPOTENCY_KEY_REQUIRED", 422)
        row = db.execute(
            "SELECT hash,resource FROM intents WHERE scope=? AND key=?", (scope, key)
        ).fetchone()
        if row and row[0] != request_hash:
            raise WebError("IDEMPOTENCY_KEY_REUSED", 422)
        return row[1] if row else None

    def claim(self, db, scope, key, request_hash, resource):
        db.execute(
            "INSERT INTO intents VALUES (?,?,?,?)", (scope, key, request_hash, resource)
        )
