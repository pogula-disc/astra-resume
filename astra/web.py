"""Single-user local app. No database, account, external assets or client-side key."""
import os
from functools import partial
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

from . import files, sample, progress
from .engine import run
from .layout import inspect
from .model import Strict, ServiceError, MODEL, EFFORT, ask

STATIC = Path(__file__).with_name("static")
load_dotenv(STATIC.parents[1] / ".env")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/assets", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if (origin and urlsplit(origin).netloc != request.headers.get("host")) or request.headers.get("x-astra") != "1":
            return JSONResponse({"error": "Use the local app."}, 403)
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > files.LIMIT:
            return JSONResponse({"error": "Request exceeds 5 MB or lacks a length."}, 413)
    response = await call_next(request)
    response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"error": "Check the input fields, lengths and selected lines."}, 422)


@app.exception_handler(ValueError)
async def bad_input(request, exc):
    return JSONResponse({"error": str(exc)}, 400)


@app.exception_handler(ServiceError)
async def upstream(request, exc):
    return JSONResponse({"error": str(exc)}, 502)


class Source(Strict):
    resume: str = Field(min_length=1, max_length=80000)


class Job(Source):
    job: str = Field(min_length=1, max_length=45000)
    selected: list[int]
    rounds: int = Field(default=3, ge=1, le=5)
    calibration: bool = False
    single: bool = False  # Preserve existing /run clients that request iterative review.
    effort: Literal["low", "medium", "high", "xhigh"] = EFFORT


class Download(Strict):
    text: str = Field(min_length=1, max_length=250000)
    format: Literal["pdf", "docx"]


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/settings")
def settings():
    return dict(configured=bool(os.getenv("OPENAI_API_KEY", "").strip()), model=MODEL, effort=EFFORT)


@app.post("/import/{ext}")
async def upload(ext: str, request: Request):
    return {"text": files.extract("upload." + ext, await request.body())}


@app.post("/inspect")
def preview(body: Source):
    return inspect(body.resume)


@app.post("/run")
def tailor(body: Job):
    return run(body.resume, body.job, body.selected, body.rounds, body.calibration,
               call=partial(ask, effort=body.effort), single=body.single)


@app.post("/run/live")
async def live(body: Job):
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise ServiceError("Set OPENAI_API_KEY in .env and restart the app. The sample works without a key.")
    return StreamingResponse(progress.stream(body), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no"})


@app.get("/demo")
def demo():
    return sample.demo()


@app.post("/download")
def download(body: Download):
    if body.format == "pdf":
        return Response(files.pdf(body.text), media_type="application/pdf")
    return Response(files.word(body.text), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
