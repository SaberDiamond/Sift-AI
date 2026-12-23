"""Case-private local document indexes, also available before the first successful turn."""
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, StrictBool

from app import documents, storage
from app.schemas import StrictModel
from app.tasks import ReviewConflict


class Transfer(StrictModel):
    revision: int = Field(strict=True, ge=1)
    approve_excerpts: StrictBool


class Source(StrictModel):
    document: str
    page: int | None = None
    chunk_id: str
    sha256: str
    simulated: bool


def draft_id(key):
    return str(uuid5(NAMESPACE_URL, f"sift-case:{key}"))


def workspace(cid, *, create=False):
    with storage.store() as db:
        row = db.execute("SELECT workspace FROM case_indexes WHERE owner=?", (str(cid),)).fetchone()
        if row or not create:
            return row[0] if row else None
        space = documents.create_workspace()
        db.execute("INSERT INTO case_indexes VALUES(?,?)", (str(cid), space))
        return space


def manifest(cid):
    space = workspace(cid)
    if not space:
        return None
    stats = documents.stats(space)
    return dict(workspace_id=space, revision=stats["revision"], documents=stats["documents"])


def attach(cid, name, data):
    space = workspace(cid, create=True)
    with documents.LOCK:
        with documents.database(space) as db:
            row = db.execute("SELECT digest FROM files WHERE name=?", (name,)).fetchone()
            if row and row[0] != sha256(data).hexdigest():
                raise documents.DocumentError("Name already used. Rename the new file.")
        return documents.upload(space, name, data)


def context(cid, consent, text):
    if consent is None:
        return {}
    space = workspace(cid)
    if not space or not consent.approve_excerpts:
        raise ReviewConflict("Document context requires approval.")
    with documents.LOCK:
        if documents.stats(space)["revision"] != consent.revision:
            raise ReviewConflict("Recheck the attached files before sharing.")
        words = [w for w in documents.terms(text) if len(w) > 2 and w not in
                 {"and", "the", "for", "with", "from", "this", "that", "are", "our", "how", "can", "should"}]
        query = " ".join(words)[:300] or "objective"
        result = documents.retrieve(space, documents.Retrieval(capability="document", query=query),
                                    overview_if_empty=True)
        if not result.findings:
            raise ReviewConflict("No readable attachment context remains.")
        return {"untrusted_passages": [p.model_dump() for p in result.findings]}


def sources(payload):
    return [{k: v for k, v in item.items() if k != "evidence"}
            for item in payload.get("untrusted_passages", [])]
