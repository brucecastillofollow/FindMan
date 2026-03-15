from __future__ import annotations

import asyncio
from datetime import datetime

from sqlmodel import Session, select

from app.agent.providers import MockProvider, UrlExtractorProvider
from app.db import engine
from app.models import Contact, Job, JobLog, JobStatus


def _add_log(session: Session, *, job: Job, message: str, level: str = "INFO") -> None:
    session.add(JobLog(job_id=job.id, message=message, level=level))
    job.message = message
    job.updated_at = datetime.utcnow()


async def _wait_if_paused_or_cancelled(job_id: str) -> tuple[bool, Job | None]:
    """Returns (should_continue, job)."""
    while True:
        with Session(engine) as session:
            job = session.get(Job, job_id)
            if not job:
                return False, None
            if job.status == JobStatus.CANCELLED:
                return False, job
            if job.status == JobStatus.PAUSED:
                pass
            else:
                return True, job
        await asyncio.sleep(0.8)


async def run_job(job_id: str) -> None:
    """Background runner for a job."""
    try:
        with Session(engine) as session:
            job = session.get(Job, job_id)
            if not job:
                return
            if job.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
                return

            if job.status == JobStatus.PENDING:
                job.status = JobStatus.RUNNING
            job.started_at = job.started_at or datetime.utcnow()
            job.updated_at = datetime.utcnow()
            _add_log(session, job=job, message="Job started")
            session.add(job)
            session.commit()

        with Session(engine) as session:
            job = session.get(Job, job_id)
            if not job:
                return

            provider_key = (job.provider_key or "mock").strip().lower()
            if provider_key == "url_extract":
                urls = job.source_urls
                provider = UrlExtractorProvider(urls=urls)
                total = len(urls)
            else:
                provider = MockProvider(count=job.mock_count)
                total = job.mock_count

            job.progress_total = max(total, 0)
            job.progress_done = 0
            job.found_contacts = 0
            job.updated_at = datetime.utcnow()
            session.add(job)
            session.commit()

        idx = 0
        for candidate in provider.iter_candidates():
            should_continue, _job = await _wait_if_paused_or_cancelled(job_id)
            if not should_continue:
                with Session(engine) as session:
                    job2 = session.get(Job, job_id)
                    if job2:
                        job2.status = JobStatus.CANCELLED
                        job2.finished_at = datetime.utcnow()
                        _add_log(session, job=job2, message="Job cancelled")
                        session.add(job2)
                        session.commit()
                return

            with Session(engine) as session:
                job_db = session.get(Job, job_id)
                if not job_db:
                    return

                contact = Contact(
                    job_id=job_id,
                    name=candidate.name,
                    phone=candidate.phone,
                    email=candidate.email,
                    linkedin_url=candidate.linkedin_url,
                    source_url=candidate.source_url,
                )
                if candidate.other_profiles:
                    contact.other_profiles = candidate.other_profiles
                contact.recompute_completeness()
                session.add(contact)

                job_db.found_contacts += 1
                job_db.progress_done = min(job_db.progress_done + 1, job_db.progress_total)

                idx += 1
                _add_log(
                    session,
                    job=job_db,
                    message=f"Discovered contact #{idx} (complete={contact.is_complete})",
                )
                session.add(job_db)
                session.commit()

            await asyncio.sleep(0.2)

        with Session(engine) as session:
            job = session.get(Job, job_id)
            if not job:
                return
            if job.status != JobStatus.CANCELLED:
                job.status = JobStatus.COMPLETED
                job.finished_at = datetime.utcnow()
                _add_log(session, job=job, message="Job completed")
                session.add(job)
                session.commit()

    except asyncio.CancelledError:
        with Session(engine) as session:
            job = session.get(Job, job_id)
            if job and job.status not in {JobStatus.COMPLETED, JobStatus.CANCELLED}:
                job.status = JobStatus.CANCELLED
                job.finished_at = datetime.utcnow()
                _add_log(session, job=job, message="Job cancelled (task cancelled)")
                session.add(job)
                session.commit()
        raise
    except Exception as e:  # noqa: BLE001
        with Session(engine) as session:
            job = session.get(Job, job_id)
            if job:
                job.status = JobStatus.FAILED
                job.finished_at = datetime.utcnow()
                _add_log(session, job=job, message=f"Job failed: {e}", level="ERROR")
                session.add(job)
                session.commit()
