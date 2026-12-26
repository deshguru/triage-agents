"""The fictional documentation team. Nobody here is a real person."""

from __future__ import annotations

# --- User IDs ---------------------------------------------------------------------------------
AGENT = "USR-1000"  # "Docs Triage Agent" service user the agent acts as
INGRID = "USR-1001"  # Workflows writer; the current triager according to the wiki

DANIEL = "USR-1101"  # manager, Analytics
RACHEL = "USR-1102"  # manager, Data Platform
LAURA = "USR-1103"  # manager, Messaging
VICTOR = "USR-1104"  # manager, Billing and Workflows

PRIYA = "USR-1201"
TOMASZ = "USR-1202"
ELENA = "USR-1203"
HANNAH = "USR-1204"
KENJI = "USR-1205"
SOFIA = "USR-1206"
AMARA = "USR-1207"
OWEN = "USR-1208"  # left the company; still listed on the wiki
NINA = "USR-1209"
LUIS = "USR-1210"
MARCUS = "USR-1211"  # moved from Data Platform to Billing
GRACE = "USR-1212"
AHMED = "USR-1213"

RAVI = "USR-1301"  # solution consultant (internal, not docs)
JULIA = "USR-1302"  # support engineer (internal, not docs)

ANALYTICS = "analytics"
DATA_PLATFORM = "data-platform"
MESSAGING = "messaging"
BILLING = "billing"
WORKFLOWS = "workflows"

PRODUCT_NAMES = {
    ANALYTICS: "Analytics",
    DATA_PLATFORM: "Data Platform",
    MESSAGING: "Messaging",
    BILLING: "Billing",
    WORKFLOWS: "Workflows",
}


def _u(uid, name, role, product=None, manager=None, active=True, email=None):
    first, last = name.lower().split(" ", 1)
    return {
        "id": uid,
        "display_name": name,
        "email": email or f"{first}.{last.replace(' ', '')}@acme.example",
        "role": role,
        "product": product,
        "manager_id": manager,
        "active": active,
    }


USERS: list[dict] = [
    _u(AGENT, "Docs Triage Agent", "service", email="docs-triage-agent@acme.example"),
    _u(DANIEL, "Daniel Okafor", "manager", ANALYTICS),
    _u(RACHEL, "Rachel Stein", "manager", DATA_PLATFORM),
    _u(LAURA, "Laura Chen", "manager", MESSAGING),
    _u(VICTOR, "Victor Haas", "manager", BILLING),
    _u(INGRID, "Ingrid Novak", "writer", WORKFLOWS, VICTOR),
    _u(PRIYA, "Priya Raman", "writer", ANALYTICS, DANIEL),
    _u(TOMASZ, "Tomasz Kowal", "writer", ANALYTICS, DANIEL),
    _u(ELENA, "Elena Marsh", "writer", ANALYTICS, DANIEL),
    _u(HANNAH, "Hannah Brooks", "writer", DATA_PLATFORM, RACHEL),
    _u(KENJI, "Kenji Watanabe", "writer", DATA_PLATFORM, RACHEL),
    _u(SOFIA, "Sofia Delgado", "writer", MESSAGING, LAURA),
    _u(AMARA, "Amara Nwosu", "writer", MESSAGING, LAURA),
    _u(OWEN, "Owen Fitzgerald", "writer", MESSAGING, LAURA, active=False),
    _u(NINA, "Nina Petrova", "writer", BILLING, VICTOR),
    _u(LUIS, "Luis Ortega", "writer", BILLING, VICTOR),
    _u(MARCUS, "Marcus Lindqvist", "writer", BILLING, VICTOR),
    _u(GRACE, "Grace Liu", "writer", WORKFLOWS, VICTOR),
    _u(AHMED, "Ahmed Saleh", "writer", WORKFLOWS, VICTOR),
    _u(RAVI, "Ravi Menon", "consultant"),
    _u(JULIA, "Julia Weber", "support"),
]

BY_ID = {u["id"]: u for u in USERS}
EMAIL = {u["id"]: u["email"] for u in USERS}
NAME = {u["id"]: u["display_name"] for u in USERS}
