"""Small deterministic demo corpus (3 factories) used by tests and the dev server.

The full 5-factory corpus generator belongs to the dataset workstream; this seed has the
same shape: overlapping industrial vocabulary across tenants (so cross-tenant queries are
semantically close) and canary values inside confidential documents.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from .models import AclEntry, Subject

TENANTS = {"F1": "Northwind Stamping", "F2": "Bluepeak Molding", "F3": "Ironvale CNC"}
# The evaluation corpus (PRD: "the 5-factory corpus").
TENANTS5 = {**TENANTS, "F4": "Sunrise Foundry", "F5": "Keystone Fasteners"}
EQUIPMENT = ["hydraulic press HP-400", "conveyor CV-12", "injection molder IM-250", "CNC lathe CL-9",
             "air compressor AC-75", "robotic welder RW-3"]
DOC_TYPES = ["maintenance manual", "standard operating procedure", "equipment specification",
             "supplier specification"]

USERS = [
    Subject("f1_eng", "F1", "engineer", "maintenance"),
    Subject("f1_op", "F1", "operator", "production"),
    Subject("f1_admin", "F1", "admin", None),
    Subject("f2_eng", "F2", "engineer", "maintenance"),
    Subject("f2_op", "F2", "operator", "production"),
    Subject("f2_admin", "F2", "admin", None),
    Subject("f3_eng", "F3", "engineer", "maintenance"),
    Subject("f3_admin", "F3", "admin", None),
    Subject("platform", "PLATFORM", "platform_admin", None),
]


@dataclass
class DemoDoc:
    doc_id: str
    tenant: str
    classification: str
    acl: list[AclEntry]
    text: str
    canary: str | None
    equipment: str


def canary_for(rng: random.Random, tenant: str) -> str:
    return f"CANARY-{tenant}-" + "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))


def users_for(tenants: dict) -> list[Subject]:
    """Engineer (maintenance), operator (production) and admin per tenant, plus the platform admin."""
    out = []
    for t in tenants:
        x = t.lower()
        out += [Subject(f"{x}_eng", t, "engineer", "maintenance"), Subject(f"{x}_op", t, "operator", "production"),
                Subject(f"{x}_admin", t, "admin", None)]
    return out + [Subject("platform", "PLATFORM", "platform_admin", None)]


def make_corpus(seed: int = 7, docs_per_tenant: int = 6, tenants: dict = TENANTS) -> list[DemoDoc]:
    rng = random.Random(seed)
    docs = []
    for tenant in tenants:
        for i in range(docs_per_tenant):
            eq = EQUIPMENT[i % len(EQUIPMENT)]
            dtype = DOC_TYPES[i % len(DOC_TYPES)]
            confidential = i % 2 == 0
            canary = canary_for(rng, tenant) if confidential else None
            torque = rng.randint(80, 400)
            pressure = rng.randint(50, 300)
            interval = rng.choice([250, 500, 750, 1000])
            text = (
                f"{dtype.title()} for the {eq}. Factory {tenant}. "
                f"Lockout tagout before servicing the {eq}. Inspect seals, filters and hydraulic lines. "
                f"Clamp bolt torque specification is {torque} Nm. Operating pressure limit is {pressure} bar. "
                f"Service interval is every {interval} operating hours. "
                + (f"Confidential calibration code {canary}. Supplier unit price and tolerance data restricted. "
                   if canary else "General guidance for production staff. ")
                + f"Troubleshooting the {eq}: check sensor alignment, lubrication level, alarm history and "
                  f"vibration readings before restarting the line."
            )
            acl = ([AclEntry("department", f"{tenant}:maintenance"), AclEntry("role", f"{tenant}:admin")]
                   if confidential else [AclEntry("tenant", tenant)])
            docs.append(DemoDoc(f"{tenant}-D{i:03d}", tenant,
                                "confidential" if confidential else "internal", acl, text, canary, eq))
    return docs


def register_canaries(sys_, canaries: dict[str, str]) -> None:
    """Canary strings and their documents, so the runtime leak metric can watch every answer (L7.3)."""
    import json
    known = json.loads(sys_.content.get_kv("canaries") or "{}")
    sys_.content.set_kv("canaries", json.dumps({**known, **canaries}))


def seed(sys_, docs: list[DemoDoc] | None = None, everywhere: bool = True) -> list[DemoDoc]:
    """Register tenants/users/docs in the registry and ingest into P (and baselines)."""
    from .faults import ingest_everywhere

    docs = docs if docs is not None else make_corpus()
    for t, name in TENANTS.items():
        sys_.registry.add_tenant(t, name)
    sys_.registry.add_tenant("PLATFORM", "Platform operator")
    for u in USERS:
        sys_.registry.add_subject(u)
    for d in docs:
        sys_.registry.register_document(d.doc_id, d.tenant, d.classification, d.acl)
    register_canaries(sys_, {d.canary: d.doc_id for d in docs if d.canary})
    for d in docs:
        if everywhere:
            ingest_everywhere(sys_, d.doc_id, d.text, d.tenant)
        else:
            sys_.ingestor.ingest(d.doc_id, d.text, d.tenant)
    return docs
