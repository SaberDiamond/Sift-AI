"""Explicit local company profiles. Case snapshots live in discovery checkpoints."""

from uuid import UUID, uuid4

from pydantic import Field

from app import documents, storage
from app.schemas import ShortText, StrictModel
from app.tasks import ReviewConflict


class Background(StrictModel):
    name: ShortText = Field(max_length=120)
    industry: str = Field(default="", max_length=150)
    product: str = Field(default="", max_length=1000)
    target_customers: str = Field(default="", max_length=600)
    business_model: str = Field(default="", max_length=600)
    strategic_priorities: str = Field(default="", max_length=600)
    notes: str = Field(default="", max_length=1000)


class Create(Background):
    workspace_id: UUID | None = None


class Update(Background):
    version: int = Field(strict=True, ge=1)
    workspace_id: UUID


class Profile(Update):
    company_id: UUID


class MissingCompany(Exception):
    pass


def get(company_id):
    with storage.store() as db:
        row = db.execute("SELECT body FROM companies WHERE id=?", (str(company_id),)).fetchone()
        if not row:
            raise MissingCompany()
        return Profile.model_validate_json(row[0])


def profiles():
    with storage.store() as db:
        return sorted([Profile.model_validate_json(row[0]) for row in db.execute("SELECT body FROM companies")],
                      key=lambda p: p.name.casefold())


def save(request: Create | Update, company_id=None):
    with storage.store() as db:
        db.execute("BEGIN IMMEDIATE")
        cid = str(company_id or uuid4())
        if company_id:
            check_version(db, cid, request.version)
        workspace = str(request.workspace_id or documents.create_workspace())
        if db.execute("SELECT 1 FROM case_indexes WHERE workspace=?", (workspace,)).fetchone():
            raise ReviewConflict("Case attachments cannot become a company workspace.")
        documents.stats(workspace)
        # Retain ownership of previous indexes for cases bound to an older profile.
        owner = db.execute("SELECT company_id FROM company_spaces WHERE workspace_id=?", (workspace,)).fetchone()
        if owner and owner[0] != cid:
            raise ReviewConflict("Workspace belongs to another company.")
        db.execute("INSERT OR IGNORE INTO company_spaces VALUES(?,?)", (workspace, cid))
        profile = Profile(**request.model_dump(include=set(Background.model_fields)),
                          company_id=cid, workspace_id=workspace,
                          version=request.version + 1 if company_id else 1)
        db.execute("INSERT OR REPLACE INTO companies VALUES(?,?,?)", (cid, profile.version, profile.model_dump_json()))
        return profile


def check_version(db, cid, version):
    row = db.execute("SELECT version FROM companies WHERE id=?", (cid,)).fetchone()
    if not row:
        raise MissingCompany()
    if row[0] != version:
        raise ReviewConflict("Company profile changed. Reload before continuing.")


def remove(company_id, version):
    with storage.store() as db:
        db.execute("BEGIN IMMEDIATE")
        check_version(db, str(company_id), version)
        db.execute("DELETE FROM companies WHERE id=?", (str(company_id),))


def snapshot(selection):
    if not selection:
        return None
    profile = get(selection.company_id)
    if profile.version != selection.version:
        raise ReviewConflict("Company profile changed. Reload before continuing.")
    return profile.model_dump(mode="json")


def context(company):
    if not company:
        return {}
    return {"unverified_company_background": {
        k: company[k] for k in Background.model_fields if company.get(k)
    }}


def validate_workspace(case, workspace):
    if workspace:
        with storage.store() as db:
            row = db.execute("SELECT owner FROM case_indexes WHERE workspace=?", (workspace,)).fetchone()
            if row:
                if row[0] != case["case_id"]:
                    raise ReviewConflict("Attachments belong to another case.")
                return
    company = case.get("company")
    if company and workspace and company["workspace_id"] != workspace:
        raise ReviewConflict("Select the workspace from the company snapshot.")
    if not company and workspace:
        with storage.store() as db:
            owner = db.execute("SELECT 1 FROM company_spaces WHERE workspace_id=?", (workspace,)).fetchone()
            if owner and not db.execute("SELECT 1 FROM cases WHERE case_id=? AND workspace_id=?",
                                        (case["case_id"], workspace)).fetchone():
                raise ReviewConflict("Start a linked company case to use this workspace.")
