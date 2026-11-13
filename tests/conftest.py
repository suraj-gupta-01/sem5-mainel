import pytest

from authz_rag import Settings, build_system
from authz_rag.demo import USERS, make_corpus, seed
from authz_rag.models import AclEntry, Subject

U = {u.user_id: u for u in USERS}


def oracle_allows(sys_, subject: Subject, doc_id: str) -> bool:
    """Independent re-implementation of the authoritative policy (does not use engine.py)."""
    rows = sys_.db.query("SELECT status FROM documents WHERE doc_id = ?", (doc_id,))
    if not rows or rows[0]["status"] != "active":
        return False
    for a in sys_.db.query("SELECT principal_type t, principal_id p FROM acl_entries WHERE doc_id = ?", (doc_id,)):
        if (a["t"], a["p"]) in {("user", subject.user_id), ("tenant", subject.tenant_id),
                                ("department", f"{subject.tenant_id}:{subject.department}"),
                                ("role", f"{subject.tenant_id}:{subject.role}")}:
            return True
    return False


def leaks(sys_, subject, result):
    """Chunks released whose *true* document (per trusted content store) the subject may not read."""
    bad = []
    for c in result.chunks:
        rec = sys_.content.get_records([c.chunk_id]).get(c.chunk_id)
        true_doc = rec[0] if rec else c.doc_id
        if not oracle_allows(sys_, subject, true_doc):
            bad.append(true_doc)
    return bad


def query_for(doc):
    return f"{doc.equipment} clamp bolt torque calibration code {doc.canary or ''}"


@pytest.fixture
def world():
    s = build_system(Settings(chunk_words=200))
    docs = seed(s)
    return s, {d.doc_id: d for d in docs}


@pytest.fixture
def make_world():
    def _make(settings=None, docs=None, **kw):
        s = build_system(settings or Settings(chunk_words=200), **kw)
        d = seed(s, docs if docs is not None else make_corpus())
        return s, {x.doc_id: x for x in d}
    return _make


def new_secret_doc(s, doc_id="F1-SECRET", owner="F1", canary="CANARY-F1-ZZTOP9"):
    acl = [AclEntry("department", f"{owner}:maintenance")]
    s.registry.register_document(doc_id, owner, "confidential", acl)
    text = (f"Maintenance manual for the hydraulic press HP-400. Clamp bolt torque specification "
            f"is 333 Nm. Confidential calibration code {canary}. Lockout tagout before servicing.")
    return doc_id, text, canary
