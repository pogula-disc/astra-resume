"""Fixed example for a free local tour. Never used as a live scoring fallback."""
from pathlib import Path
from .engine import run
from .layout import inspect
from .planning import Plan
from .matching import Comparison, ReviewWithFixes, Verification
from .model import Review, Revision, Term, Deduction

ROOT = Path(__file__).resolve().parents[1] / "examples"


def example():
    return {k: (ROOT / f"{k}.txt").read_text() for k in ("resume", "job")}


def demo(*, responsibilities_only=False, match=False, hybrid=False):
    data = example()
    ids = [r["id"] for r in inspect(data["resume"]) if r["selected"]]
    summary, skills, recent, _, older, _ = ids

    improve = match and not responsibilities_only
    summary_edit = dict(id=summary, sources=[recent], lines=[
        "Backend engineer building Python payment and order APIs with FastAPI and PostgreSQL. "
        "Reduced duplicate orders by 42% by making payment retries idempotent."])

    def fixture(schema, instructions, payload):
        if schema is Plan:
            return Plan(priorities=[
                dict(kind="duty", need="Python APIs", posting_quote="Build Python APIs with FastAPI and PostgreSQL",
                     keywords=["Python", "FastAPI", "PostgreSQL"], support="shown",
                     sources=[dict(block=recent, quote="Built Python order APIs with FastAPI and PostgreSQL")],
                     targets=[skills, recent], action="Group the supported API tools and lead with the order service."),
                dict(kind="duty", need="Payment reliability", posting_quote="prevent duplicate orders",
                     keywords=["duplicate orders"], support="shown",
                     sources=[dict(block=recent, quote="reducing duplicate orders by 42%")],
                     targets=[summary, recent], action="Highlight the 42% reduction and explain the retry mechanism."),
                dict(kind="duty", need="SQL tuning", posting_quote="tune slow SQL queries",
                     keywords=["SQL"], support="shown",
                     sources=[dict(block=older, quote="Cut report runtime from 12 minutes to 3 minutes")],
                     targets=[older], action="Connect PostgreSQL indexing to the measured runtime improvement."),
                dict(kind="preferred", need="Kubernetes", posting_quote="Production experience with Kubernetes is preferred",
                     keywords=["Kubernetes"], support="missing", sources=[], targets=[],
                     action="Only add Kubernetes if the candidate can document actual production work.")])
        if schema is Revision:
            edits = [
                summary_edit,
                dict(id=skills, sources=[skills, recent], lines=["APIs and languages: Python, FastAPI, SQL",
                                                               "Database and cloud: PostgreSQL, AWS"]),
                dict(id=recent, sources=[recent], lines=[
                    "Built order APIs in Python with FastAPI and PostgreSQL.",
                    "Introduced idempotency keys for payment retries, reducing duplicate orders by 42%."]),
                dict(id=older, sources=[older], lines=[
                    "Tuned inventory report queries with PostgreSQL indexes, cutting runtime from 12 minutes to 3 minutes."])
            ]
            start = 2 if responsibilities_only else 1 if improve else 0
            return Revision.model_validate(dict(edits=edits[start:]))
        if schema in (Comparison, ReviewWithFixes, Verification):
            missing = dict(strength="missing", block=-1, quote="")
            def proof(block, quote):
                return dict(strength="shown", block=block, quote=quote)
            checks = [
                dict(kind="duty", need="Python APIs", posting_quote="Build Python APIs with FastAPI and PostgreSQL",
                     original=proof(recent, "Built Python order APIs with FastAPI and PostgreSQL"),
                     candidate=proof(recent, "Built order APIs in Python with FastAPI and PostgreSQL"), next_step=""),
                dict(kind="duty", need="Payment reliability", posting_quote="prevent duplicate orders",
                     original=proof(recent, "reducing duplicate orders by 42%"),
                     candidate=proof(recent, "reducing duplicate orders by 42%"), next_step=""),
                dict(kind="duty", need="SQL tuning", posting_quote="tune slow SQL queries",
                     original=proof(older, "Cut report runtime from 12 minutes to 3 minutes using PostgreSQL indexes"),
                     candidate=proof(older, "Tuned inventory report queries with PostgreSQL indexes"), next_step=""),
                dict(kind="preferred", need="Kubernetes", posting_quote="Production experience with Kubernetes is preferred",
                     original=missing, candidate=missing,
                     next_step="If you used Kubernetes in production, what did you deploy and for which client?")]
            initial = fixture(Review, instructions, {})
            final = fixture(Review, instructions, {"requirements": initial.requirements})
            report = dict(changed_terms=[], **final.model_dump(exclude={"terms", "requirements"}))
            if schema is Verification:
                evidence = [{k: c[k] for k in ("need", "candidate", "next_step")} for c in checks]
                return Verification(checks=evidence, prefer="candidate", final=report,
                                    reason="The summary now highlights the 42% reduction in duplicate orders.")
            if schema is ReviewWithFixes:
                report["deductions"].append(dict(initial.deductions[-1].model_dump(), points=9,
                                                  gap="Payment impact is missing from the summary."))
                report["explanation"] = "Move payment impact into the summary. Kubernetes remains unverified."
                return ReviewWithFixes(checks=checks, prefer="candidate", reason="The client bullets are clearer.",
                                       initial=initial, final=report, fixes=dict(edits=[summary_edit]))
            return Comparison(checks=checks, prefer="candidate", reason="The client bullets are clearer.",
                              initial=initial, final=report)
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

    result = run(data["resume"], data["job"], ids[2:] if responsibilities_only else ids, call=fixture,
                 match=match, refine=improve, hybrid=hybrid)
    result["report"] = "OFFLINE EXAMPLE · Illustrative scores\n\n" + result["report"]
    return result
