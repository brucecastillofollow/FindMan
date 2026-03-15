# FindMan (Demo)

Small Python web app for managing **contact discovery requests** and tracking progress.

## What this project does

- Create a "request" with:
  - Free-form requirements (what kind of contacts you want)
  - Optional **seed URLs** (pages you have permission to process)
- Run a background worker per request and show progress on the dashboard
- Pause / resume / cancel / delete requests
- Store discovered contacts in SQLite
- Mark contacts as **emailed** and/or **called**
- (Optional) Send an email via SMTP and automatically mark a contact as emailed

## Important note about privacy / compliance

This repository is a **demo scaffold**. It intentionally does **not** implement a web-wide person-finding crawler.

The included "agent" supports:

- `mock` provider: generates demo contacts for UI testing
- `url_extract` provider: extracts contact-like strings (emails/phones/social links) **only from URLs you paste**

You are responsible for ensuring you have the legal right / consent to process the data and contact people.

## Quick start (Windows)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

uvicorn app.main:app --reload
```

Open: http://127.0.0.1:8000

## SMTP configuration (optional)

Copy `.env.example` to `.env` and set your SMTP variables.

This app reads SMTP settings from environment variables. If SMTP is not configured, the "Send email" action will fail with a clear error message.
