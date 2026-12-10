"""Compare two versions against the posting. Quote presence is checkable, relevance needs judgment."""
import re
from typing import Literal

from .model import COMMON, EDIT_RULES, GRADE, Reassessment, Review, Revision, Strict


class Evidence(Strict):
    strength: Literal["shown", "partial", "missing"]
    block: int
    quote: str


class Requirement(Strict):
    kind: Literal["required", "screening", "duty", "preferred"]
    need: str
    posting_quote: str
    original: Evidence
    candidate: Evidence
    next_step: str


class Comparison(Strict):
    checks: list[Requirement]
    prefer: Literal["original", "candidate"]
    reason: str
    initial: Review
    final: Reassessment


class ReviewWithFixes(Comparison):
    fixes: Revision


class UpdatedEvidence(Strict):
    need: str
    candidate: Evidence
    next_step: str


class Verification(Strict):
    checks: list[UpdatedEvidence]
    prefer: Literal["retained", "candidate"]
    reason: str
    final: Reassessment

    def comparison(self, first):
        # Keep the exact criteria, source citations and grading baseline from the first review.
        if [c.need for c in self.checks] != [c.need for c in first.checks]:
            raise ValueError("The final check changed the requirements.")
        checks = [old.model_copy(update=dict(candidate=new.candidate, next_step=new.next_step))
                  for old, new in zip(first.checks, self.checks)]
        return Comparison(checks=checks, initial=first.initial, final=self.final, reason=self.reason,
                          prefer="candidate" if self.prefer == "candidate" else "original")


TAILOR = COMMON + """
Write a targeted application relative to original. First identify explicit must-haves, core work,
preferred qualifications and screening conditions. Match them to real examples. Improve even if some
requirements cannot be met. Make the strongest relevant work easy to find in a 15-second scan.
Open the professional summary with the relevant specialization and one concrete supported result
or example. Prioritize demonstrated tools in technical skills, grouping related skills. Use the
posting's exact technical names and common aliases when equivalent. For EVERY client lead with its
most relevant contribution, then distinct examples of action, implementation, scope and impact.
Keep client context and important evidence, including outcomes and numbers already supported.
Avoid generic adjectives, repeated bullets and keyword stuffing. Never infer eligibility or convert
adjacent experience into direct experience. Keep useful facts even when reordering. Do not imply a skill was used at a particular client
unless that client block says so. Skip sections without editable blocks. No scoring target.
""" + EDIT_RULES

COMPARE = GRADE + """
Compare original and candidate independently of the writer. In checks list each distinct material
criterion once, most important first. Use required ONLY for explicit minimum qualifications, duty for
central responsibilities, preferred for optional qualifications, screening for conditions the applicant
must check (authorization, sponsorship, location, travel, clearance, schedule). Never infer screening
answers or protected traits. Do not invent requirements. Keep alternatives together and separate unrelated
criteria. Use a unique short need label and one exact contiguous posting_quote from jd for each. Ignore the
prepended target title as evidence of a requirement. Return [] for checks only if no criterion is stated.
For each version give the strongest evidence with the actual block id and an exact short contiguous quote
from that block, including punctuation. Include enough context to demonstrate the work. For missing or screening use missing, -1 and empty quote.
Use partial for adjacent skills, unclear duration or keyword-only support for practical experience.
Shown requires direct support. For next_step give one specific question about genuine evidence the
applicant could add if true, or a screening condition to verify. Never suggest making up a fact.
Prefer the more relevant, credible and readable version. Explain briefly. Check every changed claim,
including skills, implied seniority, attribution and summary, against original. Flag unsupported claims
in final.unsupported_new_claims. Score original in initial. Score candidate with the same rubric in
final, listing only changed keywords in changed_terms (exact initial spelling), all remaining deductions
and all unsupported claims. No score threshold determines preference.
Keep diagnostics short. Use one short phrase per finding and the shortest meaningful exact quote.
Leave next_step empty for fully supported items. Use one sentence per scan, explanation and quality
field. Do not repeat the resume in commentary. Keep every material requirement and deduction.
"""


REVIEW_AND_FIX = COMPARE + """
Complete the comparison and all scores for the supplied texts BEFORE writing corrections.
Then implement your findings in fixes.edits. Return actual replacement text relative to candidate,
even if you preferred original. Repair every fixable deduction, restore omitted evidence and remove
unsupported claims. Preserve strong portions of the draft. Address each issue in its own client
context. Improve the summary and skills where editable. Never change a score to anticipate a fix.
Return an empty edits list if there is no meaningful supported change, including when only new
experience, credentials or screening answers could close the gaps. Avoid cosmetic churn.
""" + EDIT_RULES


VERIFY = GRADE + """
Independently evaluate candidate, the exact corrected text. Compare it to retained (original if
retained is absent). Prefer candidate only if it improves relevance, credibility or clarity without
losing important evidence. Explain briefly. Only original supplies facts. Check every candidate
claim against its original client and flag unsupported additions in final.unsupported_new_claims.
Use the fixed requirements, criteria and original_terms. Return checks in exactly the criteria order,
copying each need verbatim. For each criterion give the strongest candidate evidence, exact contiguous
quote and actual block id. Use partial for incomplete support or a keyword without required practical
evidence. For missing or screening use missing, block -1 and an empty quote. Never infer screening
answers. Leave next_step empty for supported items. Give one short action for each remaining gap. Score candidate in final against the
same requirements. Use short phrases for diagnostics. Include all remaining deductions and only changes relative to original_terms
in changed_terms, keeping keyword spelling. Return no edits.
"""


def normalize(value):
    return " ".join(value.casefold().split())


def contains(text, excerpt):
    # Keep technical names intact, including C++, C# and JavaScript.
    quote = normalize(excerpt)
    return bool(quote and re.search(r"(?<![\w+#])" + re.escape(quote) + r"(?![\w+#])", text))


def trace(proof, blocks):
    if proof.strength == "missing":
        return "missing", ""
    if not contains(blocks.get(proof.block, ""), proof.quote):
        return "check", ""
    return proof.strength, proof.quote.strip()


STRENGTH = {"shown": 2, "partial": 1, "missing": 0, "check": 0}


def lost_support(before, after):
    return any(old["kind"] in ("required", "duty") and STRENGTH[new["status"]] < STRENGTH[old["status"]]
               for old, new in zip(before["items"], after["items"]))


def compare(answer, jd, original, candidate):
    """Return findings for both versions and any reasons to keep the original."""
    def index(blocks):
        return {b["id"]: normalize(" ".join(b["lines"])) for b in blocks}

    sources, draft = index(original), index(candidate)
    posting = normalize(jd.partition("\n")[2] if jd.startswith("Target job title: ") else jd)
    rows, blockers, seen = [], [], set()
    for item in answer.checks:
        name = normalize(item.need)
        if not name or name in seen:
            raise ValueError("The reviewer returned an empty or duplicate requirement. Try again.")
        seen.add(name)
        verified = contains(posting, item.posting_quote)
        old, source_quote = trace(item.original, sources)
        new, draft_quote = trace(item.candidate, draft)
        if item.kind == "screening":
            old = new = "confirm"
            source_quote = draft_quote = ""
        else:
            if item.kind in ("required", "duty") and STRENGTH[new] < STRENGTH[old]:
                blockers.append("The draft lost traceable evidence for " + item.need + ".")
            if new == "shown" and old != "shown":
                # Improved visibility alone cannot establish a new qualification.
                new = "partial" if old == "partial" else "check"
                if old == "missing":
                    blockers.append("The source lacks support for " + item.need + ".")
            if not verified:
                old = new = "check"
        rows.append(dict(kind=item.kind, need=item.need.strip(), posting=item.posting_quote if verified else "",
                         source=source_quote, original=old, candidate=new, draft=draft_quote,
                         next_step=item.next_step.strip()))
    return rows, blockers


def findings(rows, changed):
    items = []
    for row in rows:
        item = {k: row[k] for k in ("kind", "need", "posting", "source", "next_step")}
        item.update(status=row["candidate" if changed else "original"],
                    evidence=row["draft" if changed else "source"])
        items.append(item)
    required = [i for i in items if i["kind"] == "required"]
    counts = dict(required=len(required), shown=sum(i["status"] == "shown" for i in required),
                  screening=sum(i["kind"] == "screening" for i in items),
                  gaps=sum(i["status"] != "shown" and i["kind"] in ("required", "duty") for i in items),
                  unchecked=sum(not i["posting"] or i["status"] == "check" for i in items))
    return dict(counts=counts, items=items)
