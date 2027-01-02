"""JobQueue whose jobs do not inherit the context they were scheduled from (issue #211)."""

from __future__ import annotations

import asyncio
import contextvars

from telegram.ext import Job, JobQueue


class IsolatedJobQueue(JobQueue):
    """Run every job in an empty ``contextvars`` context.

    In production the scheduler starts inside a webhook request. Our sync-only middleware
    makes Django run the async view through ``async_to_sync``, which keeps its executor in
    a context variable. The scheduler's timers copy that context, and ``sync_to_async`` in a
    job then submits to an executor that quit with the request: "CurrentThreadExecutor
    already quit or is broken".

    A clean start would not be enough: adding a job re-arms the timer from the caller's
    context, so any later request (``run_once`` in the settings handler) brings it back.
    """

    @staticmethod
    async def job_callback(job_queue: JobQueue, job: Job) -> None:
        await asyncio.create_task(
            JobQueue.job_callback(job_queue, job),
            context=contextvars.Context(),
        )
