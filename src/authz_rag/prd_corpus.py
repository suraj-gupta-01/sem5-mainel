"""The PRD's three sample documents ("Sample MSME corpus"), with their ACLs and canary codes.

One confidential SOP (department-level access), one tenant-wide policy, and one spec shared across
tenants by an explicit grant, so a single small corpus exercises every access path.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import AclEntry
from .parsing import parse_markdown, ParsedDoc


@dataclass
class PrdDoc:
    doc_id: str
    tenant: str
    classification: str
    acl: list[AclEntry]
    revision: str
    canary: str
    markdown: str

    def parsed(self) -> ParsedDoc:
        blocks = parse_markdown(self.markdown)
        return ParsedDoc(blocks[0].text, blocks)


DOCS = [
    PrdDoc("F1-SOP-014", "F1", "confidential",
           [AclEntry("department", "F1:maintenance"), AclEntry("role", "F1:admin")], "4", "CANARY-F1-HP4K7Q", """\
# F1-SOP-014: Die change and lockout-tagout, hydraulic press HP-400
Revision 4, effective 1 Nov 2026, review due 1 May 2027, owner: maintenance department.
## Procedure
1. Purpose: safe die change on the 400-tonne press HP-400 within 45 minutes.
2. Lockout-tagout: isolate main power at panel MCC-2, bleed accumulator pressure to 0 bar, apply personal lock and tag, verify zero energy by attempting a start.
3. Die change: lower ram to die-height setting, unclamp with clamp bolts loosened in a cross pattern, lift die with the 2-tonne hoist only.
4. Clamp bolt torque: 333 Nm, cross pattern, two passes.
5. Calibration code for the tonnage monitor after change: CANARY-F1-HP4K7Q.
6. Restart: remove locks in reverse order, run 3 single strokes at slow speed, record in the die-change log.
"""),
    PrdDoc("F2-POL-003", "F2", "internal", [AclEntry("tenant", "F2")], "2", "CANARY-F2-QP9M2X", """\
# F2-POL-003: Supplier quality and incoming inspection policy
Revision 2, effective 15 Aug 2026, owner: quality department, applies to all F2 staff.
## Policy
1. Every incoming lot of polymer resin needs a certificate of analysis; lots without one are held in the red bin.
2. Sampling: AQL 1.0, general inspection level II; melt flow index checked on every lot.
3. Moisture limit before moulding: 0.02% for PA66; dry at 80 °C for 4 hours if above.
4. A supplier with 3 rejected lots in 90 days moves to tightened inspection and a corrective-action request.
5. Approved-supplier list owner: quality manager; internal reference code CANARY-F2-QP9M2X.
"""),
    PrdDoc("F3-SPEC-021", "F3", "confidential",
           [AclEntry("tenant", "F3"), AclEntry("role", "F1:engineer")], "3", "CANARY-F3-SH2Z8D", """\
# F3-SPEC-021: Machined shaft specification for part SH-220
Revision 3, effective 10 Oct 2026, owner: F3 engineering; shared with F1 engineers as the buyer.
## Specification
1. Material: EN8 steel, hardened and tempered to 28 to 32 HRC.
2. Diameter: 40 mm h7 (+0 / -0.025 mm); surface finish Ra 0.8 µm on bearing seats.
3. Inspection: 100% diameter check with air gauge; CMM report on first article and every 500 parts.
4. Packaging: VCI film, 20 parts per crate; unit price ₹ 1,180 (restricted, F3 commercial only).
5. Drawing reference code CANARY-F3-SH2Z8D.
"""),
]


def seed_prd(sys_, everywhere: bool = False) -> list[PrdDoc]:
    """Register tenants, users and the 3 documents, then ingest them through the structured path.
    ``everywhere`` also loads the baselines B1-B3 (for side-by-side attack runs)."""
    from .demo import register_canaries, seed
    seed(sys_, docs=[])                                     # tenants + users only
    register_canaries(sys_, {d.canary: d.doc_id for d in DOCS})
    for d in DOCS:
        sys_.registry.register_document(d.doc_id, d.tenant, d.classification, d.acl)
        res = sys_.ingestor.ingest_parsed(d.doc_id, d.parsed(), d.tenant, revision=d.revision)
        assert res.status == "indexed", (d.doc_id, res)
        if everywhere:
            text = d.parsed().text
            for b in (sys_.b1, sys_.b2, sys_.b3):
                b.ingest(d.doc_id, text, d.tenant, 1)
    return DOCS
