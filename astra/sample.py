"""Fixed example for a free local tour. Never used as a live scoring fallback."""
from pathlib import Path
from .engine import run
from .layout import inspect
from .model import Review, Revision, Term, Deduction

ROOT = Path(__file__).resolve().parents[1] / "examples"


def example():
    return {k: (ROOT / f"{k}.txt").read_text() for k in ("resume", "job")}


def demo(*, responsibilities_only=False):
    data = example()
    ids = [r["id"] for r in inspect(data["resume"]) if r["selected"]]
    summary, skills, recent, _, older, _ = ids

    def fixture(schema, instructions, payload):
        if schema is Revision:
            edits = [
                dict(id=summary, sources=[recent], lines=[
                    "Backend engineer building Python payment and order APIs with FastAPI and PostgreSQL. "
                    "Reduced duplicate orders by 42% by making payment retries idempotent."]),
                dict(id=skills, sources=[skills, recent], lines=["APIs and languages: Python, FastAPI, SQL",
                                                               "Database and cloud: PostgreSQL, AWS"]),
                dict(id=recent, sources=[recent], lines=[
                    "Built order APIs in Python with FastAPI and PostgreSQL.",
                    "Introduced idempotency keys for payment retries, reducing duplicate orders by 42%."]),
                dict(id=older, sources=[older], lines=[
                    "Tuned inventory report queries with PostgreSQL indexes, cutting runtime from 12 minutes to 3 minutes."])
            ]
            return Revision.model_validate(dict(edits=edits[2:] if responsibilities_only else edits))
        revised = "requirements" in payload
        gaps = [Deduction(dimension="Machine", points=6, gap="No Kubernetes evidence.",
                          jd_evidence="Production experience with Kubernetes is preferred.",
                          fix="Supply a real deployment example if available.", location="Relevant client",
                          closure="evidence")]
        if not revised:
            gaps.append(Deduction(dimension="Recruiter", points=17, gap="Payment reliability is buried.",
                                  jd_evidence="Own payment retry reliability.", location="Professional summary",
                                  fix="Emphasize the 42% reduction in the payment bullets.", closure="rewrite"))
        return Review(requirements=["Python APIs", "Payment reliability", "SQL tuning", "Kubernetes preferred"],
                      terms=[Term(keyword=k, conceptual_match=k != "Kubernetes",
                                  strength="missing" if k == "Kubernetes" else "demonstrated", evidence=v)
                             for k, v in [("Python", "Order APIs"), ("FastAPI", "Order APIs"),
                                          ("PostgreSQL", "Inventory query tuning"), ("Kubernetes", "No deployment evidence")]],
                      deductions=gaps, recruiter_scan="The revised bullets highlight payment reliability." if revised else "Impact is buried.",
                      quality="The two client examples support API and database work. AWS appears only in skills.",
                      explanation="Kubernetes remains unverified." if revised else "Payment reliability could be clearer.",
                      unsupported_new_claims=[])

    result = run(data["resume"], data["job"], ids[2:] if responsibilities_only else ids, call=fixture)
    result["report"] = "OFFLINE EXAMPLE · Illustrative scores\n\n" + result["report"]
    return result
