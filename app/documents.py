"""Workspace-local, versioned SQLite passage index and evidence cache."""

import hashlib
import io
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, field_validator

from app import customer_sources, embeddings
from app.config import REPOSITORY_ROOT
from app.schemas import ShortText, StrictModel

ROOT = REPOSITORY_ROOT / ".sift-data"
LOCK = RLock()
INDEX = "text-v1:pypdf-7.4.2:900-100:unicode61-bm25-v1"
MAX_BYTES = 5 * 1024 * 1024


class DocumentError(Exception):
    """Safe error messages only."""


class IndexApproval(StrictModel):
    revision: int = Field(strict=True, ge=0)
    approve_document_transfer: bool = Field(strict=True)


class Retrieval(StrictModel):
    arr_alternatives: list[ShortText] = Field(default_factory=list, max_length=6, exclude_if=lambda v: not v)
    customer_evidence: bool = Field(default=False, strict=True)
    cost_feature: ShortText | None = Field(default=None, max_length=80)
    capability: Literal["document"]
    query: ShortText = Field(max_length=300)
    limit: int = Field(default=3, strict=True, ge=1, le=5)
    metric: ShortText | None = None
    hybrid: bool = Field(default=False, strict=True)
    refresh: bool = Field(default=False, strict=True)

    @field_validator("query")
    @classmethod
    def searchable(cls, value):
        if not terms(value):
            raise ValueError("Enter search terms")
        return value


class Passage(StrictModel):
    simulated: bool = False
    document: str
    sha256: str
    page: int | None
    chunk_id: str
    evidence: ShortText


class DocumentResult(StrictModel):
    findings: list[Passage]
    cache_hit: bool
    duration_ms: float
    retrieval_mode: Literal["hybrid", "keyword"] = "keyword"
    fallback_reason: str | None = None
    embedding_requests: int = 0
    embedding_tokens: int | None = 0
    embedding_profile: str | None = None


def terms(query):
    return sorted(set(re.findall(r"[^\W_]+", query.lower())))


@contextmanager
def database(workspace, *, create=False):
    path = ROOT / f"{UUID(str(workspace))}.sqlite3"
    with LOCK:
        if ROOT.is_symlink() or path.is_symlink():
            raise DocumentError("Unsafe storage path")
        if not create and not path.is_file():
            raise DocumentError("Unknown workspace")
        ROOT.mkdir(mode=0o700, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA secure_delete=ON")
            if create:
                db.executescript("""
                    CREATE TABLE files(name TEXT PRIMARY KEY, digest TEXT, indexed_at TEXT);
                    CREATE VIRTUAL TABLE chunks USING fts5(digest UNINDEXED, page UNINDEXED,
                        offset UNINDEXED, body);
                    CREATE TABLE cache(key TEXT PRIMARY KEY, findings TEXT);
                    CREATE TABLE stats(revision INTEGER, indexed INTEGER, duplicates INTEGER,
                        hits INTEGER, misses INTEGER, retrieval_ms REAL, settings TEXT);
                """)
                db.execute("INSERT INTO stats VALUES(0,0,0,0,0,0,?)", (INDEX,))
            if db.execute("SELECT settings FROM stats").fetchone()[0] != INDEX:
                raise DocumentError("Index settings changed. Re-upload into a new workspace.")
            embeddings.migrate(db)
            yield db


def create_workspace():
    workspace = str(uuid4())
    with database(workspace, create=True):
        return workspace


def stats(workspace):
    with database(workspace) as db:
        return dict(db.execute("SELECT * FROM stats").fetchone()) | embeddings.diagnostics(db)


def validate_name(name):
    if not re.fullmatch(r"[\w][\w .()-]{0,150}\.(pdf|txt|md|markdown)", name, re.I):
        raise DocumentError("Use a plain PDF, TXT or Markdown filename")


def extract(name, raw):
    try:
        if name.lower().endswith(".pdf"):
            from pypdf import PdfReader
            if not raw.startswith(b"%PDF-"):
                raise DocumentError("Invalid PDF")
            reader = PdfReader(io.BytesIO(raw), strict=True)
            if reader.is_encrypted or len(reader.pages) > 100:
                raise DocumentError("Encrypted or oversized PDF")
            pages = ((i, page.extract_text()) for i, page in enumerate(reader.pages, 1))
        else:
            if b"\x00" in raw or raw.startswith(b"%PDF-"):
                raise DocumentError("Expected UTF-8 text")
            pages = [(None, raw.decode("utf-8-sig"))]
        total = 0
        for page, text in pages:
            text = " ".join(text.split())
            total += len(text)
            if total > 1_000_000:
                raise DocumentError("Too much extracted text")
            for offset in range(0, len(text), 800):
                yield page, offset, text[offset:offset + 900]
                if offset + 900 >= len(text):
                    break
        if not total:
            raise DocumentError("No readable text. OCR is unavailable.")
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("Unable to extract document text") from None


def invalidate(db):
    db.execute("DELETE FROM chunks WHERE digest NOT IN (SELECT digest FROM files)")
    embeddings.invalidate(db)
    db.execute("DELETE FROM cache")
    db.execute("UPDATE stats SET revision=revision+1")


def upload(workspace, name, raw):
    validate_name(name)
    if not 0 < len(raw) <= MAX_BYTES:
        raise DocumentError("Invalid document size")
    if raw.startswith(b"%PDF-") != name.lower().endswith(".pdf"):
        raise DocumentError("File type mismatch")
    digest = hashlib.sha256(raw).hexdigest()
    with database(workspace) as db:
        existing = db.execute("SELECT digest FROM files WHERE name=?", (name,)).fetchone()
        match = db.execute("SELECT indexed_at FROM files WHERE digest=?", (digest,)).fetchone()
        count = 0
        if not match:
            for page, offset, text in extract(name, raw):
                db.execute("INSERT INTO chunks VALUES(?,?,?,?)", (digest, page, offset, text))
                count += 1
        if not existing or existing[0] != digest:
            timestamp = match[0] if match else datetime.now(timezone.utc).isoformat()
            db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (name, digest, timestamp))
            invalidate(db)
        db.execute("UPDATE stats SET indexed=indexed+?, duplicates=duplicates+?",
                   (int(not match), int(bool(match))))
        return {"document": name, "sha256": digest, "index_hit": bool(match),
                "extractions": int(not match), "chunks_indexed": count,
                "embedding_requests": 0, "embedding_tokens": 0}


def remove(workspace, name):
    validate_name(name)
    with database(workspace) as db:
        if not db.execute("DELETE FROM files WHERE name=?", (name,)).rowcount:
            raise DocumentError("Unknown document")
        invalidate(db)


def retrieve(workspace, spec: Retrieval, *, overview_if_empty=False):
    start = perf_counter()
    tokens = terms(spec.query)
    profile = embeddings.profile() if spec.hybrid else None
    key = json.dumps([INDEX, "rrf-v1", profile, embeddings.digest(spec.query) if spec.hybrid else tokens, spec.limit])
    if overview_if_empty:
        key = "discovery-v1:" + key
    feedback = spec.customer_evidence
    if spec.cost_feature or feedback:
        key = json.dumps(["customer-v2" if feedback else "focused-v1", spec.cost_feature, feedback, key])
    reason, calls = None, 0
    with database(workspace) as db:
        cached = None if spec.refresh else db.execute(
            "SELECT findings FROM cache WHERE key=?", (key,)).fetchone()
        if cached:
            findings = json.loads(cached[0])
        else:
            expression = " OR ".join(f'"{word}"' for word in tokens)
            if feedback:
                expression += ' OR "customer research" OR "customer feedback" OR "interview" OR "survey"'
            rows = list(db.execute("""
                SELECT (SELECT min(name) FROM files WHERE files.digest=chunks.digest) AS document,
                       digest, page, offset, body FROM chunks WHERE chunks MATCH ?
                ORDER BY rank, digest, page, offset LIMIT ?
            """, (expression, 50)))
            if not rows and overview_if_empty:
                # Short prompts can have no lexical overlap. Include opening excerpts only.
                rows = list(db.execute("""
                    SELECT (SELECT min(name) FROM files WHERE files.digest=chunks.digest) AS document,
                           digest, page, offset, body FROM chunks ORDER BY offset,page,digest LIMIT ?
                """, (spec.limit,)))
            semantic = []
            if spec.hybrid:
                semantic, reason, calls = embeddings.semantic(db, spec.query)
            if feedback:
                rows = customer_sources.select(db, rows + list(semantic), tokens)
                # Do not reintroduce unrelated semantic hits after filtering.
                semantic = []
            elif spec.cost_feature:
                def relevant(row):
                    text = row["document"] + " " + row["body"]
                    return (set(terms(spec.cost_feature)) <= set(terms(text))
                            and re.search(r"\$|\bUSD\b", text, re.I))
                rows = list(filter(relevant, rows))
                semantic = list(filter(relevant, semantic))
            rows = embeddings.fuse(rows, semantic, spec.query if spec.hybrid else "", spec.limit)
            findings = [dict(document=r["document"], sha256=r["digest"], page=r["page"],
                             chunk_id=f'{r["digest"]}:{r["page"] or 0}:{r["offset"]}',
                             evidence=r["body"]) for r in rows]
            if not reason:
                db.execute("INSERT OR REPLACE INTO cache VALUES(?,?)", (key, json.dumps(findings)))
        # Headers can be outside the retrieved chunk. Conservatively flag the
        # entire source when it identifies a simulated interview packet.
        marker = re.compile(r"(?<![a-z])(?:simulat(?:ed|ion|ions)|hypothetical|fictional|synthetic|mock)(?![a-z])", re.I)
        for digest in {f["sha256"] for f in findings}:
            label_key = "simulated-v1:" + digest
            label = db.execute("SELECT findings FROM cache WHERE key=?", (label_key,)).fetchone()
            if label is None:
                flagged = any(marker.search(row[0]) for row in db.execute(
                    "SELECT name FROM files WHERE digest=? UNION ALL SELECT body FROM chunks WHERE digest=?",
                    (digest, digest)))
                db.execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (label_key, json.dumps(flagged)))
            else:
                flagged = json.loads(label[0])
            if flagged:
                for item in findings:
                    if item["sha256"] == digest:
                        item["simulated"] = True
        mode = "hybrid" if spec.hybrid and not reason else "keyword"
        db.execute("DELETE FROM last_search")
        db.execute("INSERT INTO last_search VALUES(?,?)", (mode, reason))
        elapsed = round((perf_counter() - start) * 1000, 3)
        db.execute("UPDATE stats SET hits=hits+?, misses=misses+?, retrieval_ms=retrieval_ms+?",
                   (int(bool(cached)), int(not cached), elapsed))
        return DocumentResult(findings=findings, cache_hit=bool(cached), duration_ms=elapsed,
                              retrieval_mode=mode, fallback_reason=reason, embedding_requests=calls,
                              embedding_tokens=None if calls else 0, embedding_profile=profile)
