from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.db import init_db, session_scope
from app.emailer import EmailerError, send_email
from app.job_manager import JobManager
from app.models import Contact, Job, JobLog, JobPublic, JobStatus


def get_session() -> Session:
    with session_scope() as session:
        yield session


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    manager = JobManager()
    app.state.job_manager = manager
    await manager.start_pending_jobs()
    yield
    await manager.shutdown()


app = FastAPI(title="FindMan", lifespan=lifespan)


templates = Jinja2Templates(directory="app/templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/", response_class=HTMLResponse)
def root() -> RedirectResponse:
    return RedirectResponse(url="/dashboard", status_code=303)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/jobs/new", response_class=HTMLResponse)
def new_job(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("new_job.html", {"request": request})


@app.post("/jobs")
def create_job(
    request: Request,
    requirements: str = Form(...),
    provider_key: str = Form("mock"),
    source_urls: str = Form(""),
    mock_count: int = Form(10),
    email_subject_template: str = Form("Hello {name}"),
    email_body_template: str = Form(
        "Hi {name},\n\nI’m reaching out regarding: {requirements}\n\nRegards,\n"
    ),
    session: Session = Depends(get_session),
) -> RedirectResponse:
    urls = [ln.strip() for ln in (source_urls or "").splitlines() if ln.strip()]

    provider_key = (provider_key or "mock").strip().lower()
    if provider_key == "url_extract" and not urls:
        raise HTTPException(status_code=400, detail="Provide at least one URL for url_extract provider")

    job = Job(
        requirements=requirements,
        provider_key=provider_key,
        mock_count=mock_count,
        email_subject_template=email_subject_template,
        email_body_template=email_body_template,
    )
    job.source_urls = urls

    session.add(job)
    session.add(JobLog(job_id=job.id, message="Created", level="INFO"))
    session.commit()

    request.app.state.job_manager.ensure_running(job.id)
    return RedirectResponse(url=f"/jobs/{job.id}", status_code=303)


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(job_id: str, request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    contacts = session.exec(
        select(Contact).where(Contact.job_id == job_id).order_by(Contact.id.desc())
    ).all()
    logs = session.exec(
        select(JobLog).where(JobLog.job_id == job_id).order_by(JobLog.created_at.desc()).limit(100)
    ).all()

    stats = {
        "total": len(contacts),
        "complete": sum(1 for c in contacts if c.is_complete),
        "emailed": sum(1 for c in contacts if c.emailed_at is not None),
        "called": sum(1 for c in contacts if c.called_at is not None),
    }

    return templates.TemplateResponse(
        "job_detail.html",
        {"request": request, "job": job, "contacts": contacts, "logs": logs, "stats": stats},
    )


def _set_job_status(session: Session, job_id: str, status: JobStatus, message: str) -> None:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job.status = status
    job.message = message
    job.updated_at = datetime.utcnow()
    session.add(JobLog(job_id=job_id, message=message, level="INFO"))
    session.add(job)
    session.commit()


@app.post("/jobs/{job_id}/pause")
def pause_job(job_id: str, session: Session = Depends(get_session)) -> RedirectResponse:
    _set_job_status(session, job_id, JobStatus.PAUSED, "Paused by user")
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/resume")
def resume_job(job_id: str, request: Request, session: Session = Depends(get_session)) -> RedirectResponse:
    _set_job_status(session, job_id, JobStatus.RUNNING, "Resumed by user")
    request.app.state.job_manager.ensure_running(job_id)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, request: Request, session: Session = Depends(get_session)) -> RedirectResponse:
    _set_job_status(session, job_id, JobStatus.CANCELLED, "Cancelled by user")
    request.app.state.job_manager.cancel_task(job_id)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/delete")
def delete_job(job_id: str, request: Request, session: Session = Depends(get_session)) -> RedirectResponse:
    request.app.state.job_manager.cancel_task(job_id)

    job = session.get(Job, job_id)
    if not job:
        return RedirectResponse(url="/dashboard", status_code=303)

    for c in session.exec(select(Contact).where(Contact.job_id == job_id)).all():
        session.delete(c)
    for lg in session.exec(select(JobLog).where(JobLog.job_id == job_id)).all():
        session.delete(lg)
    session.delete(job)
    session.commit()
    return RedirectResponse(url="/dashboard", status_code=303)


@app.get("/contacts/{contact_id}/edit", response_class=HTMLResponse)
def edit_contact(contact_id: int, request: Request, session: Session = Depends(get_session)) -> HTMLResponse:
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    job = session.get(Job, contact.job_id)
    return templates.TemplateResponse(
        "contact_edit.html", {"request": request, "contact": contact, "job": job}
    )


@app.post("/contacts/{contact_id}/edit")
def update_contact(
    contact_id: int,
    name: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    linkedin_url: str = Form(""),
    other_profiles: str = Form(""),
    session: Session = Depends(get_session),
) -> RedirectResponse:
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    contact.name = name.strip() or None
    contact.phone = phone.strip() or None
    contact.email = email.strip() or None
    contact.linkedin_url = linkedin_url.strip() or None

    profiles = [ln.strip() for ln in (other_profiles or "").splitlines() if ln.strip()]
    contact.other_profiles = profiles
    contact.updated_at = datetime.utcnow()
    contact.recompute_completeness()
    session.add(contact)
    session.commit()
    return RedirectResponse(url=f"/jobs/{contact.job_id}", status_code=303)


@app.post("/contacts/{contact_id}/mark_emailed")
def mark_emailed(contact_id: int, session: Session = Depends(get_session)) -> RedirectResponse:
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    contact.emailed_at = datetime.utcnow()
    contact.updated_at = datetime.utcnow()
    session.add(contact)
    session.commit()
    return RedirectResponse(url=f"/jobs/{contact.job_id}", status_code=303)


@app.post("/contacts/{contact_id}/mark_called")
def mark_called(contact_id: int, session: Session = Depends(get_session)) -> RedirectResponse:
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    contact.called_at = datetime.utcnow()
    contact.updated_at = datetime.utcnow()
    session.add(contact)
    session.commit()
    return RedirectResponse(url=f"/jobs/{contact.job_id}", status_code=303)


@app.post("/contacts/{contact_id}/send_email")
def send_email_to_contact(contact_id: int, session: Session = Depends(get_session)) -> RedirectResponse:
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    if not contact.email:
        raise HTTPException(status_code=400, detail="Contact has no email")

    job = session.get(Job, contact.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    name = contact.name or "there"
    subject = (job.email_subject_template or "Hello {name}").format(
        name=name, requirements=job.requirements
    )
    body = (job.email_body_template or "Hi {name}\n").format(
        name=name, requirements=job.requirements
    )

    try:
        send_email(to_address=contact.email, subject=subject, body=body)
    except EmailerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    contact.emailed_at = datetime.utcnow()
    contact.updated_at = datetime.utcnow()
    session.add(contact)
    session.commit()
    return RedirectResponse(url=f"/jobs/{contact.job_id}", status_code=303)


@app.get("/api/jobs", response_class=JSONResponse)
def api_jobs(session: Session = Depends(get_session)) -> list[JobPublic]:
    jobs = session.exec(select(Job).order_by(Job.created_at.desc()).limit(200)).all()
    return [JobPublic.model_validate(j) for j in jobs]


@app.get("/api/jobs/{job_id}", response_class=JSONResponse)
def api_job(job_id: str, session: Session = Depends(get_session)) -> JobPublic:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobPublic.model_validate(job)
