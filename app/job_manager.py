from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from sqlmodel import Session, select

from app.agent.runner import run_job
from app.db import engine
from app.models import Job, JobStatus


@dataclass
class JobManager:
    """In-memory manager for background tasks.

    Jobs are persisted in SQLite; this class only manages asyncio Tasks.
    """

    tasks: dict[str, asyncio.Task] = field(default_factory=dict)

    def ensure_running(self, job_id: str) -> None:
        existing = self.tasks.get(job_id)
        if existing and not existing.done():
            return

        task = asyncio.create_task(run_job(job_id))

        def _cleanup(_t: asyncio.Task) -> None:
            self.tasks.pop(job_id, None)

        task.add_done_callback(_cleanup)
        self.tasks[job_id] = task

    async def start_pending_jobs(self) -> None:
        """Auto-resume jobs after a server restart."""
        with Session(engine) as session:
            jobs = session.exec(
                select(Job).where(Job.status.in_([JobStatus.PENDING, JobStatus.RUNNING]))
            ).all()

        for job in jobs:
            self.ensure_running(job.id)
            await asyncio.sleep(0)

    def cancel_task(self, job_id: str) -> None:
        t = self.tasks.get(job_id)
        if t and not t.done():
            t.cancel()

    async def shutdown(self) -> None:
        for t in list(self.tasks.values()):
            if not t.done():
                t.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)
