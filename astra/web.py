"""Single-user local app with a persistent background queue."""
import os
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import candidate, display, files, profiles, fictional, prefill, progress
from .batches import Batch, Controls, Job, JobList, Rerun, parse_csv
from .queue import Queue, compress
from .manual import ManualProfile
from .pricing import RATES
from .engine import run
from .experience import total_experience
from .layout import inspect
from .model import Strict, ServiceError, MODEL

STATIC = Path(__file__).with_name("static")
load_dotenv(STATIC.parents[1] / ".env")


@asynccontextmanager
async def lifespan(app):
    root = os.getenv("ASTRA_HOME") or Path.home() / "Astra-Resumes"
    queue = app.state.queue = Queue(root)
    queue.retire_old_submissions()
    if not os.getenv("OPENAI_API_KEY", "").strip() and queue.has_waiting():
        queue.configure(Controls(paused=True))
    queue.pump()
    try:
        yield
    finally:
        await queue.close()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/assets", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST" or request.url.path.startswith("/queue"):
        origin = request.headers.get("origin")
        if (origin and urlsplit(origin).netloc != request.headers.get("host")) or request.headers.get("x-astra") != "1":
            return JSONResponse({"error": "Use the local app."}, 403)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        limit = 20 * 1024 * 1024 if (request.url.path in ("/queue/batches", "/queue/confirmed")
                                     or request.url.path.endswith("/generate")) else files.LIMIT
        if not size.isdigit() or int(size) > limit:
            return JSONResponse({"error": "Request exceeds its size limit or lacks a length."}, 413)
    response = await call_next(request)
    response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
    if request.url.path == "/assets/view.html":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-src blob:; object-src blob:; frame-ancestors 'none'; base-uri 'none'")
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    if request.url.path in ("/candidate/manual", "/queue/profiles/manual"):
        error = exc.errors()[0]
        if error["type"] == "value_error":
            return JSONResponse({"error": error["msg"].removeprefix("Value error, ")}, 422)
        field = " ".join(str(k+1) if isinstance(k, int) else k for k in error["loc"][1:])
        return JSONResponse({"error": f"Check {field.replace('_', ' ')}. {error['msg']}"}, 422)
    return JSONResponse({"error": "Check the input fields, lengths and selected lines."}, 422)


@app.exception_handler(ValueError)
async def bad_input(request, exc):
    return JSONResponse({"error": str(exc)}, 400)


@app.exception_handler(ServiceError)
async def upstream(request, exc):
    return JSONResponse({"error": str(exc)}, 502)


class Source(Strict):
    resume: str = Field(min_length=1, max_length=80000)


class Download(Strict):
    text: str = Field(min_length=1, max_length=250000)
    format: Literal["pdf", "docx"]


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/settings")
def settings():
    return dict(configured=bool(os.getenv("OPENAI_API_KEY", "").strip()), model=MODEL, effort="low", rates=RATES)


@app.post("/import/{ext}")
async def upload(ext: str, request: Request):
    data = await request.body()
    return {"text": await asyncio.to_thread(files.extract, "upload." + ext, data)}


@app.post("/inspect")
def preview(body: Source):
    return inspect(body.resume)


def overview(source):
    kinds = {row["allowed"] for row in inspect(source)}
    return sorted(kinds.intersection({"summary", "skills"}))


def profile_preview(data):
    source = data["source"]
    if "manual" not in data:
        # Suggestions are independent of the revision and the approved generation inputs.
        data["manual_prefill"] = prefill.fields(data, source)
    return dict(**data, experience=total_experience(data["roles"]),
                overview=overview(source), template=list(files.styled(source)))


@app.post("/candidate")
def candidate_details(body: Source):
    source = candidate.prepare(body.resume)
    profile, _ = candidate.extract(source)
    return profile_preview(dict(**profile, source=source))


@app.post("/candidate/manual")
def manual_details(body: ManualProfile):
    return profile_preview(dict(**body.details(), source=body.source()))


class DirectTest(Job):
    selected: list[int] = Field(default_factory=list)


def require_fictional(body):
    if getattr(body, "processing", None) == "batch":
        raise ValueError("Refresh the page and select Economy, Standard or Fast for batch processing.")
    if not body.fictional:
        raise ValueError("Refresh the dashboard or send generated=true to use the resume generator.")


def require_direct_candidate(body):
    require_fictional(body)
    if not body.keep_details:
        raise ValueError(fictional.CANDIDATE_REQUIRED)


@app.post("/run")
def tailor(body: DirectTest):
    require_key()
    require_direct_candidate(body)
    return run(body.resume, body.job, body.selected, body.rounds, body.calibration,
               effort=body.effort, model=body.model, single=body.single, match=body.match,
               refine=body.refine, fictional=True, keep_details=body.keep_details, improve=body.improve)


@app.post("/run/live")
async def live(body: DirectTest):
    require_key()
    require_direct_candidate(body)
    fictional.fixed_details(body.resume)  # Reject invalid candidates before opening the stream.
    return StreamingResponse(progress.stream(body), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no"})


@app.get("/demo")
def demo():
    result = fictional.demo()
    return dict(**result, generated=True, template=list(files.styled(result["resume"])))


@app.post("/download")
def download(body: Download):
    if body.format == "pdf":
        return Response(files.pdf(body.text), media_type="application/pdf")
    return Response(files.word(body.text), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def require_key():
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise ServiceError("Set OPENAI_API_KEY in .env and restart the app. The sample works without a key.")


class Archive(Strict):
    ids: list[str] = Field(min_length=1, max_length=60)
    format: Literal["docx", "pdf", "txt", "report", "all"]


@app.get("/queue")
async def dashboard():
    return app.state.queue.dashboard()


class ProgressRequest(Strict):
    ids: list[profiles.Identifier] = Field(min_length=1, max_length=60)
    include_postings: bool = False


@app.post("/queue/progress")
async def job_progress(body: ProgressRequest):
    return app.state.queue.progress(body.ids, body.include_postings)


@app.post("/queue/csv")
async def csv_import(request: Request):
    return parse_csv(await request.body())


@app.post("/queue/generate", status_code=202)
@app.post("/queue/fictional", status_code=202)
async def from_posting(body: JobList):
    # Old tabs can still send this request. Never turn a posting into a sample resume.
    raise ValueError(fictional.CANDIDATE_REQUIRED + " Refresh the page to select a profile.")


@app.post("/queue/batches", status_code=202)
async def enqueue(body: Batch):
    require_key()
    require_fictional(body)
    return {"batch": app.state.queue.submit(body)}


@app.post("/queue/confirmed", status_code=202)
async def submit_confirmed(body: candidate.Confirmation):
    require_key()
    require_fictional(body)
    body = body.model_copy(update={"keep_details": True})
    queue = app.state.queue
    key = queue.profiles.save(profiles.Save(resume=body.resume, revision=body.revision, confirmed=True))
    return {"batch": queue.submit(body.batch(), profile_id=key), "profile_id": key}


@app.get("/queue/profiles")
async def list_profiles():
    return app.state.queue.profiles.summaries()


@app.get("/queue/profiles/{key}")
async def get_profile(key: str):
    return profile_preview(app.state.queue.profiles.detail(key))


@app.post("/queue/profiles/draft")
async def draft_profile(body: Source):
    return await get_profile(app.state.queue.profiles.draft(body.resume))


@app.post("/queue/profiles")
async def save_profile(body: profiles.Save):
    return {"id": app.state.queue.profiles.save(body)}


@app.post("/queue/profiles/manual")
async def save_manual(body: profiles.SaveManual):
    return {"id": app.state.queue.profiles.save(body)}


@app.post("/queue/profiles/{key}/resume", status_code=202)
async def single_resume(key: str, body: profiles.Resume):
    require_key()
    queue = app.state.queue
    submission = queue.submit(queue.profiles.batch(key, body.submission()), profile_id=key)
    return {"job_id": queue.job_ids(submission)[0]}


@app.post("/queue/profiles/{key}/generate", status_code=202)
async def from_profile(key: str, body: profiles.Generate):
    require_key()
    require_fictional(body)
    body = body.model_copy(update={"keep_details": True})
    queue = app.state.queue
    batch = queue.submit(queue.profiles.batch(key, body), profile_id=key)
    return {"batch": batch, "job_ids": queue.job_ids(batch)}


@app.post("/queue/profiles/{key}/delete")
async def delete_profile(key: str, body: profiles.Remove):
    app.state.queue.profiles.remove(key, body.revision)
    return {"ok": True}


@app.post("/queue/settings")
async def controls(body: Controls):
    if body.paused is False:
        require_key()
    app.state.queue.configure(body)
    return app.state.queue.settings()


@app.get("/queue/jobs/{key}")
async def detail(key: str):
    row = app.state.queue.row(key)
    result = json.loads(row["result"]) if row["result"] else None
    if result:
        result["resume"] = display.client_headings(result["resume"])
        result["template"] = list(files.styled(result["resume"]))
        result["generated"] = result.get("fictional", False)
        result["report"] = display.report(display.client_headings(result["report"]))
        for field in ("status", "stop"):
            result[field] = display.label(result[field])
    return dict(common=json.loads(row["common"]), job=row["description"], title=row["title"],
                client=row["client"], result=result)


@app.get("/queue/jobs/{key}/preview")
async def saved_preview(key: str):
    row = app.state.queue.row(key)
    if row["state"] != "done" or not row["result"]:
        raise ValueError("This resume is not ready to preview.")
    result, info = json.loads(row["result"]), json.loads(row["info"])
    resume = display.client_headings(result["resume"])
    warning = display.preview_warning(info["warning"])
    if resume != result["resume"]:
        warning = (warning + " Client punctuation corrected. Word and PDF downloads use the saved resume. "
                   "Any manual file edits remain in your original export folder.").strip()
    return dict(stem=display.stem(row["stem"]), formats=info["formats"], warning=warning,
                resume=resume, template=list(files.styled(resume)),
                calibration=result.get("calibration", False))


class DeleteResume(Strict):
    confirmed: Literal[True]


@app.post("/queue/jobs/{key}/delete")
async def delete_resume(key: str, body: DeleteResume):
    app.state.queue.delete(key)
    return {"ok": True}


@app.post("/queue/jobs/{key}/rerun", status_code=202)
async def rerun(key: str, body: Rerun):
    require_key()
    require_fictional(body)
    queue = app.state.queue
    submission = queue.rerun(key, body)
    return {"batch": submission, "job_id": queue.job_ids(submission)[0]}


@app.post("/queue/jobs/{key}/{action}")
async def change(key: str, action: Literal["cancel", "retry", "cancel-batch"]):
    queue = app.state.queue
    if action == "cancel-batch":
        queue.remote.cancel(key)
    elif action == "cancel":
        queue.cancel(key)
    else:
        require_key()
        if json.loads(queue.row(key)["info"]).get("processing") == "batch":
            raise ValueError("Use Rerun or create a new Economy batch for this older job.")
        if not queue.job(key).fictional:
            raise ValueError("Use Rerun to generate a new resume.")
        queue.retry(key)
    return {"ok": True}


@app.get("/queue/jobs/{key}/file/{fmt}")
async def download_saved(key: str, fmt: str):
    source = app.state.queue.download(key, fmt)
    response = FileResponse(source.path, filename=display.stem(source.path.name))
    data = await asyncio.to_thread(source.replacement)
    if data is not None:
        return Response(data, media_type=response.media_type,
                        headers={"Content-Disposition": response.headers["Content-Disposition"]})
    return response


@app.post("/queue/archive")
async def archive(body: Archive):
    entries = app.state.queue.archive(body.ids, body.format)
    data = await asyncio.to_thread(compress, entries)
    return Response(data, media_type="application/zip")
