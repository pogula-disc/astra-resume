"""Stream only observable milestones. Stop future calls when the browser disconnects."""
import asyncio
from contextlib import suppress
import json
import time

import httpx

from .engine import workflow
from .planning import route
from .model import ServiceError, stream_ask

HEARTBEAT = 3
CALL_TIMEOUT = 900


async def execute(job, emit, *, checkpoint=None):
    steps = workflow(job.generation_source, job.job, job.selected, job.rounds, job.calibration, job.single, job._previous,
                     match=job.match, refine=job.refine, hybrid=job.hybrid, simulation=job.simulation,
                     checkpoint=checkpoint, fictional=job.fictional, keep_details=job.keep_details,
                     improve=job.improve, as_of=job._as_of)
    maximum = (3 if job.refine else 2) if job.match else (1 if job.single else 1 + 2 * job.rounds)
    if job.fictional:
        maximum = 1 + int(job.improve)
    if job.simulation:
        maximum = 2 * job.rounds
    if job.hybrid:
        maximum += 1
    options = {"fast": True} if job._fast else {}
    count = 0
    async with httpx.AsyncClient(timeout=httpx.Timeout(CALL_TIMEOUT, connect=15)) as client:
        try:
            step = next(steps)
            while True:
                title, schema, instructions, data = step
                count += 1
                model, effort = route(schema, job.hybrid, job.model, job.effort)
                if job.hybrid:
                    title = ("Astra" if model == job.model else "Sol") + " · " + title
                emit("call", number=count, maximum=maximum, title=title, effort=effort, model=model)
                try:
                    answer = await asyncio.wait_for(
                        stream_ask(client, schema, instructions, data, effort, emit, model, **options), CALL_TIMEOUT)
                except asyncio.TimeoutError:
                    step = steps.throw(ServiceError("The 15-minute limit for this call was reached. Try Low reasoning."))
                except ServiceError as exc:
                    step = steps.throw(exc)
                else:
                    step = steps.send(answer)
        except StopIteration as finished:
            return finished.value
        finally:
            steps.close()


async def stream(job):
    queue = asyncio.Queue()
    start = time.monotonic()

    def emit(kind, **data):
        queue.put_nowait(dict(type=kind, **data))

    async def produce():
        try:
            result = await execute(job, emit)
            emit("result", result=result)
        except (ValueError, ServiceError) as exc:
            emit("error", message=str(exc))
        except Exception:
            # Do not return raw upstream exceptions, credentials or private input.
            emit("error", message="The local app encountered an unexpected error. Check the inputs and restart if needed.")

    emit("started")
    worker = asyncio.create_task(produce())
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), HEARTBEAT)
            except asyncio.TimeoutError:
                event = dict(type="heartbeat")
            event["seconds"] = round(time.monotonic() - start, 2)
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event["type"] in ("result", "error"):
                return
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
