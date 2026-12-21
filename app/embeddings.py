"""Opt-in Gemini embeddings. Each database belongs to exactly one workspace."""
import hashlib
import math
import struct

from google import genai
from google.genai import errors, types

from app.config import ConfigurationError, load_settings

MODEL = "gemini-embedding-2"
DIM = 768
BATCH = 32


def profile():
    # Bump the suffix when changing input formatting or normalization.
    return f"{MODEL}:{DIM}:search-v1"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def migrate(db):
    db.create_function("body_hash", 1, digest, deterministic=True)
    db.execute("""CREATE TABLE IF NOT EXISTS vectors(
        profile TEXT, kind TEXT, hash TEXT, value BLOB, PRIMARY KEY(profile,kind,hash))""")
    db.execute("""CREATE TABLE IF NOT EXISTS embedding_usage(
        kind TEXT PRIMARY KEY, requests INTEGER, inputs INTEGER, failures INTEGER,
        status TEXT, profile TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS last_search(mode TEXT, reason TEXT)")


def invalidate(db):
    db.execute("""DELETE FROM vectors WHERE kind='query'
        OR hash NOT IN (SELECT body_hash(body) FROM chunks)""")
    db.execute("DELETE FROM last_search")


def diagnostics(db):
    usage = {r["kind"]: dict(r) for r in db.execute("SELECT * FROM embedding_usage")}
    documents = []
    for row in db.execute("""SELECT f.*, count(c.body) AS chunks, count(v.hash) AS embedded
        FROM files f JOIN chunks c ON f.digest=c.digest
        LEFT JOIN vectors v ON v.profile=? AND v.kind='document' AND v.hash=body_hash(c.body)
        GROUP BY f.name ORDER BY f.name""", (profile(),)):
        documents.append(dict(row))
    count = db.execute("""SELECT count(DISTINCT body_hash(body)) FROM chunks
        WHERE body_hash(body) NOT IN (SELECT hash FROM vectors WHERE profile=? AND kind='document')""",
        (profile(),)).fetchone()[0]
    last = db.execute("SELECT * FROM last_search").fetchone()
    calls = sum(u["requests"] for u in usage.values())
    return dict(documents=documents, embedding_model=MODEL, embedding_dimensions=DIM,
                pending_chunks=count, batch_limit=BATCH, embedding_usage=usage,
                embedding_requests=calls, embedding_tokens=None if calls else 0,
                last_search=dict(last) if last else None)


def encode(values):
    if len(values) != DIM or not all(math.isfinite(v) for v in values):
        raise ValueError("Invalid embedding")
    norm = math.hypot(*values)
    if not norm or not math.isfinite(norm):
        raise ValueError("Invalid norm")
    return struct.pack(f"<{DIM}f", *(v / norm for v in values))


def generate(settings, kind, texts):
    prefix = "title: none | text: " if kind == "document" else "task: search result | query: "
    # Separate Content objects prevent multimodal aggregation into a single vector.
    contents = [types.Content(parts=[types.Part(text=prefix + text)]) for text in texts]
    with genai.Client(api_key=settings.api_key, http_options=types.HttpOptions(
            timeout=30000, retry_options=types.HttpRetryOptions(attempts=1))) as client:
        response = client.models.embed_content(model=MODEL, contents=contents,
            config=types.EmbedContentConfig(output_dimensionality=DIM))
    return [v.values for v in response.embeddings]


def request(db, kind, texts):
    attempts = 0
    try:
        settings = load_settings()
        attempts = 1
        # Record an uncertain attempt before network I/O. No background resumption.
        db.execute("""INSERT INTO embedding_usage VALUES(?,1,?,0,'interrupted',?)
            ON CONFLICT(kind) DO UPDATE SET requests=requests+1,inputs=inputs+excluded.inputs,
            status=excluded.status,profile=excluded.profile""", (kind, len(texts), profile()))
        db.commit()
        values = generate(settings, kind, texts)
        if len(values) != len(texts):
            raise ValueError("Wrong vector count")
        blobs = [encode(v) for v in values]
    except ConfigurationError:
        status = "missing_configuration"
    except errors.APIError as exc:
        status = "rate_limited" if exc.code == 429 else "provider_error"
    except (TypeError, ValueError, OverflowError, AttributeError):
        status = "invalid_response"
    except Exception:
        status = "provider_error"
    else:
        db.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?,?,?)",
                       [(profile(), kind, digest(t), blob) for t, blob in zip(texts, blobs)])
        db.execute("UPDATE embedding_usage SET status='success' WHERE kind=?", (kind,))
        return blobs, None, attempts
    db.execute("""INSERT INTO embedding_usage VALUES(?,0,0,1,?,?)
        ON CONFLICT(kind) DO UPDATE SET failures=failures+1,status=excluded.status,
        profile=excluded.profile""", (kind, status, profile()))
    return [], status, attempts


def index(db):
    missing = [r[0] for r in db.execute("""SELECT DISTINCT body FROM chunks
        WHERE body_hash(body) NOT IN (SELECT hash FROM vectors WHERE profile=? AND kind='document')
        ORDER BY body_hash(body) LIMIT ?""", (profile(), BATCH))]
    if not missing:
        return dict(indexed=0, error=None, requests=0)
    blobs, failure, calls = request(db, "document", missing)
    if blobs:
        db.execute("DELETE FROM cache")
        db.execute("DELETE FROM vectors WHERE profile<>?", (profile(),))
    return dict(indexed=len(blobs), error=failure, requests=calls)


def semantic(db, query):
    """Use a complete, compatible index or explicitly fall back to keywords."""
    info = diagnostics(db)
    if not info["documents"] or info["pending_chunks"]:
        return [], "index_pending", 0
    cached = db.execute("SELECT value FROM vectors WHERE profile=? AND kind='query' AND hash=?",
                        (profile(), digest(query))).fetchone()
    calls = 0
    if cached:
        blob = cached[0]
    else:
        blobs, reason, calls = request(db, "query", [query])
        if reason:
            return [], reason, calls
        blob = blobs[0]
    unpack = struct.Struct(f"<{DIM}f").unpack
    vector = unpack(blob)
    scores = []
    for row in db.execute("""SELECT (SELECT min(name) FROM files WHERE digest=c.digest) document,
        c.digest, c.page, c.offset, c.body, v.value FROM chunks c JOIN vectors v
        ON v.hash=body_hash(c.body) WHERE v.kind='document' AND v.profile=?
        ORDER BY c.digest,c.page,c.offset""", (profile(),)):
        score = math.sumprod(vector, unpack(row["value"]))
        if score >= 0.55:
            scores.append((score, row))
    scores.sort(key=lambda pair: -pair[0])
    return [r for _, r in scores[:50]], None, calls


def fuse(keyword, semantic, query, limit):
    # Merge identical text, keep the original source and favor BM25 on ties.
    rows, scores = {}, {}
    for ranking in (keyword, semantic):
        seen = set()
        for row in ranking:
            body = row["body"]
            if body in seen:
                continue
            seen.add(body)
            rows.setdefault(body, row)
            scores[body] = scores.get(body, 0) + 1 / (60 + len(seen))
    phrase = " ".join(query.casefold().split())
    ordered = sorted(rows, key=lambda s: (phrase not in s.casefold(), -scores[s]))
    return [rows[key] for key in ordered[:limit]]
