"""Single-process, synchronous SQLite storage for the local Sift graphs."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

from langgraph.checkpoint.base import (
    BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP, get_checkpoint_id,
    get_checkpoint_metadata,
)

from app.preferences import database, digest
from app.tasks import ReviewConflict

# Pending operations owned by an earlier server must never look like live work.
INSTANCE = str(uuid4())


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def store():
    with database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS checkpoints(
            graph TEXT, thread TEXT, ns TEXT, id TEXT, parent TEXT, kind TEXT, body BLOB,
            PRIMARY KEY(graph,thread,ns,id));
        CREATE TABLE IF NOT EXISTS writes(
            graph TEXT, thread TEXT, ns TEXT, id TEXT, task TEXT, idx INTEGER,
            channel TEXT, kind TEXT, body BLOB, path TEXT,
            PRIMARY KEY(graph,thread,ns,id,task,idx));
        CREATE TABLE IF NOT EXISTS cases(
            case_id TEXT PRIMARY KEY, title TEXT, status TEXT, version INTEGER,
            workflow_id TEXT UNIQUE, workspace_id TEXT, workflow_version INTEGER,
            workflow_status TEXT, created_at TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS companies(id TEXT PRIMARY KEY, version INTEGER, body TEXT);
        CREATE TABLE IF NOT EXISTS company_spaces(workspace_id TEXT PRIMARY KEY, company_id TEXT);
        CREATE TABLE IF NOT EXISTS case_indexes(owner TEXT PRIMARY KEY, workspace TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS case_companies(
            case_id TEXT PRIMARY KEY, company_id TEXT, company_name TEXT, company_version INTEGER);
        CREATE TABLE IF NOT EXISTS results(
            key TEXT PRIMARY KEY, owner TEXT, stage TEXT, body TEXT, updated_at TEXT, instance TEXT);
        CREATE TABLE IF NOT EXISTS decisions(
            id TEXT PRIMARY KEY, workflow_id TEXT, kind TEXT, basis TEXT,
            body TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS activity(
            id INTEGER PRIMARY KEY, owner TEXT, stage TEXT, event TEXT, created_at TEXT);
        """)
        yield db


def index_state(db, graph, tid, state):
    # Update the navigation index in the same transaction as the checkpoint.
    if "brief" not in state or "version" not in state:
        return
    stamp = now()
    if graph == "discovery":
        db.execute("""INSERT INTO cases(case_id,title,status,version,created_at,updated_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT(case_id) DO UPDATE SET
            title=excluded.title,status=excluded.status,version=excluded.version,
            updated_at=excluded.updated_at""",
            (tid, state["brief"]["problem"][:150], state["status"], state["version"], stamp, stamp))
        if company := state.get("company"):
            db.execute("INSERT OR IGNORE INTO case_companies VALUES(?,?,?,?)",
                       (tid, company["company_id"], company["name"], company["version"]))
    else:
        tasks = state["tasks"]
        status = ("finished" if state["finished"] else
                  "awaiting_review" if any(t["status"] == "proposed" for t in tasks) else
                  "awaiting_verification" if any(t["verification"] == "pending" for t in tasks)
                  else "processing")
        db.execute("""UPDATE cases SET workflow_id=?,workspace_id=?,workflow_version=?,
            workflow_status=?,updated_at=? WHERE case_id=?""",
            (tid, state["workspace"], state["version"], status, stamp, state["case_id"]))


class SQLiteSaver(BaseCheckpointSaver):
    """Full snapshots and pending writes for Sift's two synchronous StateGraphs."""

    def __init__(self, graph):
        super().__init__()
        self.graph = graph

    def key(self, config):
        c = config["configurable"]
        return self.graph, c["thread_id"], c.get("checkpoint_ns", "")

    @staticmethod
    def config(key, cid):
        return {"configurable": {"thread_id": key[1], "checkpoint_ns": key[2], "checkpoint_id": cid}}

    def put(self, config, checkpoint, metadata, new_versions):
        key = self.key(config)
        cid = checkpoint["id"]
        data = self.serde.dumps_typed([checkpoint, get_checkpoint_metadata(config, metadata)])
        with store() as db:
            db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?,?,?,?)",
                       (*key, cid, get_checkpoint_id(config), *data))
            index_state(db, self.graph, key[1], checkpoint["channel_values"])
        return self.config(key, cid)

    def put_writes(self, config, writes, task_id, task_path=""):
        key = self.key(config)
        with store() as db:
            for pos, (channel, value) in enumerate(writes):
                idx = WRITES_IDX_MAP.get(channel, pos)
                mode = "REPLACE" if idx < 0 else "IGNORE"
                db.execute(f"INSERT OR {mode} INTO writes VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (*key, get_checkpoint_id(config), task_id, idx, channel,
                            *self.serde.dumps_typed(value), task_path))

    def get_tuple(self, config):
        key = self.key(config)
        cid = get_checkpoint_id(config)
        with store() as db:
            row = db.execute("""SELECT id,parent,kind,body FROM checkpoints
                WHERE graph=? AND thread=? AND ns=? AND (? IS NULL OR id=?)
                ORDER BY id DESC LIMIT 1""", (*key, cid, cid)).fetchone()
            if row is None:
                return None
            cid, parent, kind, data = row
            checkpoint, metadata = self.serde.loads_typed((kind, data))
            writes = [(task, channel, self.serde.loads_typed((tag, body)))
                      for task, channel, tag, body in db.execute(
                          """SELECT task,channel,kind,body FROM writes
                          WHERE graph=? AND thread=? AND ns=? AND id=? ORDER BY path,task,idx""",
                          (*key, cid))]
        return CheckpointTuple(self.config(key, cid), checkpoint, metadata,
                               self.config(key, parent) if parent else None, writes)

    def list(self, config, *, filter=None, before=None, limit=None):
        with store() as db:
            rows = db.execute("""SELECT thread,ns,id FROM checkpoints WHERE graph=?
                ORDER BY id DESC""", (self.graph,)).fetchall()
        for tid, ns, cid in rows:
            key = (self.graph, tid, ns)
            if config and key != self.key(config):
                continue
            if before and cid >= get_checkpoint_id(before):
                continue
            if limit == 0:
                break
            item = self.get_tuple(self.config(key, cid))
            if all(item.metadata.get(k) == v for k, v in (filter or {}).items()):
                yield item
                if limit is not None:
                    limit -= 1


def cases():
    with store() as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT cases.*, cc.company_id, cc.company_name, cc.company_version,
            EXISTS(SELECT 1 FROM results WHERE (owner=cases.case_id OR owner=cases.workflow_id)
                   AND body IS NULL AND instance != ?) AS interrupted,
            EXISTS(SELECT 1 FROM results WHERE (owner=cases.case_id OR owner=cases.workflow_id)
                   AND body IS NULL) AS has_pending,
            (SELECT id FROM decisions WHERE workflow_id=cases.workflow_id
             ORDER BY created_at DESC LIMIT 1) AS decision_id,
            EXISTS(SELECT 1 FROM results WHERE owner=cases.case_id AND stage='planning'
                   AND body IS NOT NULL) AS has_plan
            FROM cases LEFT JOIN case_companies cc USING(case_id) ORDER BY updated_at DESC""", (INSTANCE,))
        return [dict(row) | {k: bool(row[k]) for k in ("has_plan", "has_pending", "interrupted")}
                for row in rows]


def read(key):
    with store() as db:
        row = db.execute("SELECT body FROM results WHERE key=?", (key,)).fetchone()
    if row and row[0] is None:
        raise ReviewConflict("Operation interrupted or in progress. Automatic replay is disabled.")
    return json.loads(row[0]) if row else None


def reserve(key, owner, stage):
    # Commit before side effects. An unknown outcome survives a process crash.
    with store() as db:
        if not db.execute("INSERT OR IGNORE INTO results VALUES(?,?,?,NULL,?,?)",
                          (key, owner, stage, now(), INSTANCE)).rowcount:
            raise ReviewConflict("Operation already started. Refresh before proceeding.")


def finish(key, body):
    with store() as db:
        db.execute("UPDATE results SET body=?,updated_at=? WHERE key=?",
                   (json.dumps(body), now(), key))
        db.execute("""UPDATE cases SET updated_at=? WHERE case_id=(
            SELECT owner FROM results WHERE key=?)""", (now(), key))


def interrupt_review(key):
    # Keep the unique reservation. Readers must not display abandoned workers.
    with store() as db:
        db.execute("UPDATE results SET instance='interrupted' WHERE key=? AND body IS NULL", (key,))


def failed(key):
    # Only release a known failure. Never clear uncertain operations on startup.
    with store() as db:
        db.execute("DELETE FROM results WHERE key=? AND body IS NULL", (key,))


def log(owner, stage, **event):
    with store() as db:
        db.execute("INSERT INTO activity(owner,stage,event,created_at) VALUES(?,?,?,?)",
                   (owner, stage, json.dumps(event), now()))


def events(cid):
    with store() as db:
        row = db.execute("SELECT workflow_id FROM cases WHERE case_id=?", (cid,)).fetchone()
        if not row:
            raise KeyError
        owners = (cid, row[0])
        history = [dict(id=i, stage=stage, created_at=stamp, **json.loads(body))
                   for i, stage, body, stamp in db.execute(
                       "SELECT id,stage,event,created_at FROM activity WHERE owner IN (?,?) ORDER BY id", owners)]
        pending = [dict(stage=stage, started_at=stamp, status="pending" if instance == INSTANCE else "interrupted")
                   for stage, stamp, instance in db.execute(
                       "SELECT stage,updated_at,instance FROM results WHERE owner IN (?,?) AND body IS NULL", owners)]
    return dict(case_id=cid, workflow_id=row[0], events=history, pending=pending)


def save_decision(wid, kind, basis, result):
    body = result.model_dump(mode="json")
    identity = body if kind == "local" else [body["brief"], body["strategy"], body["interpretations"]]
    did = digest([wid, kind, basis, identity])
    with store() as db:
        db.execute("INSERT OR IGNORE INTO decisions VALUES(?,?,?,?,?,?)",
                   (did, wid, kind, basis, json.dumps(body), now()))
        db.execute("UPDATE cases SET updated_at=? WHERE workflow_id=?", (now(), wid))
    return did


def decision_history(wid, catalog):
    with store() as db:
        rows = db.execute("""SELECT id,kind,basis,body,created_at FROM decisions
            WHERE workflow_id=? ORDER BY created_at DESC""", (wid,)).fetchall()
    basis = digest(catalog.model_dump())
    return [dict(decision_id=did, kind=kind, created_at=stamp, stale=original != basis,
                 result=json.loads(body) if original == basis else None)
            for did, kind, original, body, stamp in rows]
