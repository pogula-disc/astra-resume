"""Bounded rewrite loop. The model never supplies the final document or a score."""
import re
from . import matching, planning
from .layout import Layout, BULLET, protected
from .model import MODEL, EFFORT, TARGET, GRADE, WRITE, QUICK, SinglePass, Review, Revision, ServiceError, ask

NUM = re.compile(r"(?<!\w)\d[\d,]*(?:\.\d+)?(?:%|[kKmMbB]\b|\+)?")
CLOSURE = {"rewrite": "Closable by rewriting", "evidence": "Needs new evidence or implausible fabrication",
           "structural": "Structurally unclosable"}
LABEL = {"Machine": "ATS / Machine Match", "Recruiter": "Recruiter Shortlist Strength",
         "Engineering": "Engineering Hiring-Manager Credibility"}


def literal(term, text):
    pattern = re.escape(term.strip()).replace(r"\ ", r"\s+")
    return bool(re.search(r"(?<![\w+#])" + pattern + r"(?![\w+#])", text, re.I))


def phrases(text, length=12):
    words = re.findall(r"\w+", text.casefold())
    return {tuple(words[i:i+length]) for i in range(len(words)-length+1)}


def apply(layout, current, revision, calibration, jd=""):
    copied = phrases(jd) - phrases(layout.render({}))
    result, seen = dict(current), set()
    original = {b["id"]: "\n".join(b["lines"]) for b in layout.for_model({})}
    for edit in revision.edits:
        i = edit.id
        if i in seen or i not in layout.slots:
            raise ValueError("Locked or duplicate edit target.")
        seen.add(i)
        slot = layout.slots[i]
        sources = set(edit.sources)
        if not sources or not sources <= original.keys() or (slot.kind == "responsibility" and sources != {i}):
            raise ValueError("Missing or cross-client source references.")
        numbers = set(NUM.findall(" ".join(original[j] for j in sources)))
        if not 1 <= len(edit.lines) <= 60:
            raise ValueError("Empty or oversized replacement.")
        lines = []
        for raw in edit.lines:
            line = BULLET.sub("", raw).strip()
            if (not line or len(line) > 1800 or not line.isprintable() or protected(line, slot.kind)):
                raise ValueError("A replacement contains protected metadata, a heading or invalid text.")
            if phrases(line) & copied:
                raise ValueError("A replacement copied a long phrase from the job description.")
            if not calibration and set(NUM.findall(line)) - numbers:
                raise ValueError("A new number lacks evidence in the cited source.")
            if slot.kind == "responsibility":
                line = "• " + line
            lines.append(line)
        result[i] = tuple(lines)
    return result


def terms(review, text):
    return [dict(**t.model_dump(), exact=literal(t.keyword, text)) for t in review.terms]


def run(source, jd, selected, rounds=3, calibration=False, call=None, *, single=False, match=False, refine=False,
        hybrid=False, simulation=False, fictional=False, keep_details=False, improve=False, model=MODEL, effort=EFFORT):
    """Synchronous compatibility entry point for the sample, tests and JSON clients."""
    steps = workflow(source, jd, selected, rounds, calibration, single, match=match, refine=refine, hybrid=hybrid,
                     simulation=simulation, fictional=fictional, keep_details=keep_details, improve=improve)
    try:
        step = next(steps)
        while True:
            _, schema, instructions, data = step
            try:
                if call is None:
                    selected_model, level = planning.route(schema, hybrid, model, effort)
                    answer = ask(schema, instructions, data, model=selected_model, effort=level)
                else:
                    answer = call(schema, instructions, data)
            except ServiceError as exc:
                step = steps.throw(exc)
            else:
                step = steps.send(answer)
    except StopIteration as finished:
        return finished.value


def single_result(source, jd, layout, calibration, answer):
    initial = answer.initial
    initial.validate_review()
    best, changes = initial, {}
    try:
        proposal = apply(layout, {}, answer.revision, calibration, jd)
        review = answer.final.expand(initial)
        review.validate_review(initial)
        if review.unsupported_new_claims:
            raise ValueError("Unsupported claims. " + " ".join(review.unsupported_new_claims))
        if layout.render(proposal) == source:
            stop = "Original retained. No wording changed."
        elif review.rank < initial.rank:
            stop = "Original retained. The proposed rewrite scored lower."
        else:
            best, changes = review, proposal
            stop = "One pass complete. Check the changes before applying."
    except ValueError as exc:
        stop = "Original retained. " + str(exc)
    return assemble(source, layout, calibration, initial, best, changes,
                    ["One call with self-assessment. No separate reviewer pass."], stop, "Draft")


def assess(answer, common, candidate):
    review = answer.final.expand(answer.initial)
    review.validate_review(answer.initial)
    rows, issues = matching.compare(answer, common["jd"], common["original"], candidate)
    if review.unsupported_new_claims:
        issues.insert(0, "Unsupported claims. " + " ".join(review.unsupported_new_claims))
    return review, rows, issues


def verify_fixes(layout, common, first, corrected, retained, best, fit):
    # The verifier gets the fixed rubric, never prior scores, proposed fixes or writer rationale.
    candidate = layout.for_model(corrected)
    data = dict(common, candidate=candidate, requirements=first.initial.requirements,
                original_terms=[t.model_dump() for t in first.initial.terms],
                criteria=[c.model_dump(include={"need", "kind", "posting_quote"}) for c in first.checks])
    if retained:
        data["retained"] = layout.for_model(retained)
    answer = yield ("Verifying corrections and rescoring", matching.Verification, matching.VERIFY, data)
    review, rows, issues = assess(answer.comparison(first), common, candidate)
    updated = matching.findings(rows, True)
    if matching.lost_support(fit, updated):
        issues.append("The correction lost evidence for a required qualification or core duty.")
    if any(score < best.scores[name] for name, score in review.scores.items()):
        issues.append("A correction lowered at least one internal score.")
    if answer.prefer != "candidate":
        issues.append(answer.reason or "The reviewer preferred the earlier version.")
    return review, updated, issues, answer.reason


def match_result(source, layout, common, writing, refine, hybrid):
    jd = common["jd"]
    instructions = matching.TAILOR
    if hybrid:
        raw = yield ("Mapping requirements to client evidence", planning.Plan, planning.PLAN, common)
        plan = planning.checked_plan(raw, jd, common["original"])
        writing = dict(writing,
                       plan=[item for item in plan["items"] if item["sources"] and item["targets"]],
                       check_separately=[item["posting"] for item in plan["items"]
                                         if item["support"] in ("missing", "confirm")])
        instructions += planning.USE_PLAN
    revision = yield ("Tailoring the resume to the posting", Revision, instructions, writing)
    blockers = []
    try:
        proposal = apply(layout, {}, revision, False, jd)
    except ValueError as exc:
        proposal = {}
        blockers.append(str(exc))
    candidate = layout.for_model(proposal)
    if refine:
        request = ("Reviewing the first draft and writing corrections", matching.ReviewWithFixes,
                   matching.REVIEW_AND_FIX)
    else:
        request = ("Checking requirements and comparing both versions", matching.Comparison, matching.COMPARE)
    answer = yield (*request, dict(common, candidate=candidate))
    initial = answer.initial
    initial.validate_review()
    review, rows, issues = assess(answer, common, candidate)
    blockers.extend(issues)
    draft_text = layout.render(proposal)
    changed = draft_text != source and not blockers and answer.prefer == "candidate"
    retained, best = (proposal, review) if changed else ({}, initial)
    fit = matching.findings(rows, changed)
    stages = {"Source": initial.scores, "First draft": review.scores if draft_text != source else initial.scores}
    if changed:
        stop = "Tailored draft saved. " + answer.reason
    elif blockers:
        stop = "Original retained. " + blockers[0]
    elif draft_text == source:
        stop = "Original retained. No wording changed."
    else:
        stop = "Original retained. " + answer.reason
    history, warning = ["First review · " + stop], ""
    if refine:
        # The reviewer edited the actual candidate, even when the first comparison rejected it.
        # Keep the reviewed fallback intact until the exact corrected text passes a fresh check.
        try:
            corrected = apply(layout, proposal, answer.fixes, False, jd)
            if layout.render(corrected) in (source, draft_text):
                stop += " No new correction to verify."
            else:
                final, updated, reasons, explanation = yield from verify_fixes(
                    layout, common, answer, corrected, retained, best, fit)
                stages["Correction"] = final.scores
                if reasons:
                    stop += " Correction skipped. " + reasons[0]
                else:
                    retained, best, fit = corrected, final, updated
                    stop = "Reviewer corrections applied and checked. " + explanation
        except (ValueError, ServiceError) as exc:
            warning = "Could not verify corrections. Kept the earlier reviewed version. " + str(exc)
            stop = warning
    stages["Saved"] = best.scores
    history.extend(label + " · " + " · ".join(f"{k} {v}" for k, v in scores.items())
                   for label, scores in stages.items())
    result = assemble(source, layout, False, initial, best, retained, history, stop, "Draft")
    result.update(fit=fit, score_stages=stages)
    if warning:
        result["correction_warning"] = warning
    lines = ["Job match · check these findings against the posting before applying."]
    for item in fit["items"]:
        lines.extend(["", f"{item['kind']} · {item['need']} · {item['status']}",
                      item["posting"] or "Check the posting manually."])
        if item["source"]:
            lines.append("Source · " + item["source"])
        if item["evidence"]:
            lines.append("Saved version · " + item["evidence"])
        if item["status"] != "shown":
            lines.append(item["next_step"])
    if hybrid:
        fit["plan"] = plan
        lines.extend(["", "Initial Sol plan", planning.report(plan)])
    result["report"] = "\n".join(lines) + "\n\nInternal diagnostics\n" + result["report"]
    return result


def workflow(source, jd, selected, rounds, calibration, single, previous=None, *, match=False, refine=False,
             hybrid=False, simulation=False, checkpoint=None, fictional=False, keep_details=False, improve=False):
    """Yield each model request so streaming and synchronous clients share all edit checks."""

    if not jd.strip() or not 1 <= rounds <= 5:
        raise ValueError("Supply a job description and choose one to five rounds.")
    if fictional:
        from .fictional import generate
        return (yield from generate(source, jd, keep_details, improve, checkpoint))
    if simulation:
        from .simulation import exercise
        return (yield from exercise(source, jd, selected, rounds, checkpoint))
    layout = Layout(source, selected)
    original = layout.for_model({})
    common = dict(mode="calibration" if calibration else "real", original=original, jd=jd)
    writing = dict(common, previous_draft=previous) if previous else common
    if hybrid and not match:
        raise ValueError("Sol + Astra requires Job match.")
    if refine and not match:
        raise ValueError("Automatic corrections require Job match.")
    if match:
        if single or calibration:
            raise ValueError("Job match requires Standard or Fast processing with real source evidence.")
        return (yield from match_result(source, layout, common, writing, refine, hybrid))
    if single:
        answer = yield ("Scoring, rewriting and checking your resume", SinglePass, QUICK, writing)
        return single_result(source, jd, layout, calibration, answer)
    initial = yield ("Scoring your original resume", Review, GRADE, common)
    initial.validate_review()
    rubric = dict(requirements=initial.requirements, keywords=[t.keyword for t in initial.terms])
    best, changes = initial, {}
    working, feedback = {}, initial
    history, rejection = [], ""
    stop = "Round limit reached."
    for n in range(1, rounds + 1):
        if best.score >= TARGET or not best.needs_rewrite:
            break
        try:
            priorities = sorted(best.scores, key=best.scores.get)
            data = dict(writing, review=best.model_dump(), last_rejection=rejection,
                        prioritize_dimensions=priorities)
            if changes:
                data["candidate"] = layout.for_model(changes)
            revision = yield (f"Improving {priorities[0]} · round {n} of {rounds} · best {best.score}", Revision,
                              WRITE + "\nIf candidate is absent, revise original.", data)
            proposal = apply(layout, changes, revision, calibration, jd)
            if layout.render(proposal) == layout.render(changes):
                history.append(f"Round {n} proposed no change.")
                rejection = "No change. Address the remaining rewrite deductions if possible."
                continue
            review = yield (f"Checking evidence and rescoring · round {n}", Review, GRADE,
                            dict(common, candidate=layout.for_model(proposal), **rubric))
            review.validate_review(initial)
            if review.unsupported_new_claims:
                rejection = "Remove unsupported claims. " + " ".join(review.unsupported_new_claims)
                history.append(f"Round {n} rejected. " + rejection)
                continue
            history.append(f"Round {n} scored {review.score}/100.")
            if review.rank > best.rank or (review.rank == best.rank and not changes):
                best, changes = review, proposal
                rejection = ""
            else:
                rejection = ("The previous attempt did not improve the best ranking. Try a different "
                             "supported revision and avoid these issues: " +
                             " | ".join(d.gap for d in review.deductions[:5]))
        except ValueError as exc:
            rejection = str(exc)
            history.append(f"Round {n} rejected. {rejection}")
        except ServiceError as exc:
            stop = f"Interrupted. {exc}"
            break
    if best.score >= TARGET:
        stop = "All three internal scores reached the 99+ target."
    elif not best.needs_rewrite:
        stop = "Further improvement needs more verified evidence or a change to a fixed qualification."
    elif stop == "Round limit reached.":
        stop = "Round limit reached. The best validated version was kept."
    status = "Reviewed" if best.score >= TARGET else "Draft"
    return assemble(source, layout, calibration, initial, best, changes, history, stop, status)


def changed_blocks(layout, changes):
    return [dict(line=i+1, kind=layout.slots[i].kind, before=list(layout.slots[i].original), after=list(lines))
            for i, lines in sorted(changes.items()) if lines != layout.slots[i].original]


def assemble(source, layout, calibration, initial, best, changes, history, stop, status, *, simulation=False):
    final = layout.render(changes)
    edits = changed_blocks(layout, changes)
    if simulation:
        insert_at = {i: anchor+1 for anchor, ids in layout.before.items() for i in ids}
        for e in edits:
            if e["line"] <= 0:
                e["insert_at"] = insert_at[e["line"]-1]
        edits.sort(key=lambda e: e.get("insert_at", e["line"]))
    result = dict(status=status, stop=stop, history=history, calibration=calibration,
                  before=initial.score, after=best.score, scores=best.scores, resume=final, edits=edits,
                  original_terms=terms(initial, source), final_terms=terms(best, final),
                  initial=initial.model_dump(), final=best.model_dump())
    changed = {edit["line"] for edit in edits}
    untouched = [i+1 for i, slot in layout.slots.items()
                 if slot.kind == "responsibility" and i+1 not in changed]
    if untouched and edits and not simulation:
        result["coverage_warning"] = ("Some responsibilities kept their original wording. "
                                      "Check source blocks starting on lines " + ", ".join(map(str, untouched)) + ".")
    if simulation:
        result["simulation"] = True
    result["report"] = report(result)
    return result


def report(r):
    old, new = r["initial"], r["final"]
    out = [f"1. Current ATS Score: {r['before']}/100", old["explanation"], "", "2. What Is Preventing 100"]
    closures = CLOSURE
    if r.get("simulation"):
        out[0] = out[0].removeprefix("1. ")
        closures = dict(CLOSURE, evidence="Closable only by implausible fabrication")
    if not old["deductions"]:
        out.append("No material deductions.")
    for d in sorted(old["deductions"], key=lambda d: -d["points"]):
        title = f"{d['dimension']} (−{d['points']}) · {d['gap']}"
        if r.get("simulation"):
            title = f"Gap · {d['gap']}\nEstimated points lost · {d['points']} ({d['dimension']})"
        out.extend([title, "JD evidence · "+d["jd_evidence"],
                    "Exact fix · "+d["fix"], "Location · "+d["location"], ""])
    out += ["3. Critical Missing Keywords"]
    for group, label in (("missing", "Missing critical keywords"), ("weak", "Weakly represented keywords"),
                         ("demonstrated", "Already well-covered keywords")):
        out.append(label)
        matches = [t for t in r["original_terms"] if t["strength"] == group]
        for t in matches:
            out.append(f"{t['keyword']} | literal {'yes' if t['exact'] else 'no'} | conceptual "
                       f"{'yes' if t['conceptual_match'] else 'no'} | {t['evidence']}")
        if not matches:
            out.append("None")
        out.append("")
    out.append("4. Exact Changes to Make")
    for e in r["edits"]:
        if e["line"] <= 0:
            out += [f"Add {e['kind']} at source line {e['insert_at']}", *e["after"], ""]
        else:
            out += [f"Replace {e['kind']} starting at source line {e['line']}", "Remove", *e["before"], "Use", *e["after"], ""]
    if r.get("coverage_warning"):
        out.append(r["coverage_warning"])
    if not r["edits"]:
        out.append("Generated wording matches the source." if r.get("simulation") else
                   "Original retained. No changes were selected after scoring.")
    out += ["", "5. Final Quality Check", new["quality"], "Recruiter scan", new["recruiter_scan"], "Keyword recheck"]
    for t in r["final_terms"]:
        out.append(f"{t['keyword']} | literal {'yes' if t['exact'] else 'no'} | {t['strength']} | {t['evidence']}")
    out.append("")
    for i, (axis, score) in enumerate(r["scores"].items(), 6):
        out.append(f"{i}. {LABEL[axis]}: {score}/100")
    out += [f"9. Projected ATS Score After Changes: {r['after']}/100 (lowest dimension)",
            "", "10. Residual Gap Declaration", "Dimension | Points lost | Resolution | Reason and next step"]
    for d in new["deductions"]:
        out.append(f"{d['dimension']} | {d['points']} | {closures[d['closure']]} | {d['gap']} · {d['location']} · {d['fix']}")
    if not new["deductions"]:
        out.append("No residual gaps. Score is 100/100.")
    out += ["", "11. Score rationale", new["explanation"], "Internal estimate. Employer screening may differ.",
            *r["history"], r["status"]+" · "+r["stop"]]
    if r["calibration"]:
        out.append("Fictional calibration exercise. May contain invented claims. Do not submit.")
    return "\n".join(out + ["", "12. Complete resume", r["resume"]])
