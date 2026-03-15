from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4

from sqlmodel import Field, SQLModel


class JobStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Job(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)

    requirements: str
    provider_key: str = Field(default="mock", index=True)

    source_urls_json: str = Field(default="[]")
    mock_count: int = Field(default=10, ge=1, le=500)

    email_subject_template: str = Field(default="Hello {name}")
    email_body_template: str = Field(
        default=(
            "Hi {name},\n\n"
            "I’m reaching out regarding: {requirements}\n\n"
            "Regards,\n"
        )
    )

    status: JobStatus = Field(default=JobStatus.PENDING, index=True)
    progress_total: int = Field(default=0, ge=0)
    progress_done: int = Field(default=0, ge=0)
    found_contacts: int = Field(default=0, ge=0)
    message: str = Field(default="")

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    @property
    def source_urls(self) -> list[str]:
        try:
            data = json.loads(self.source_urls_json or "[]")
            if isinstance(data, list):
                return [str(x) for x in data]
            return []
        except json.JSONDecodeError:
            return []

    @source_urls.setter
    def source_urls(self, urls: list[str]) -> None:
        self.source_urls_json = json.dumps(urls)


class JobLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: str = Field(index=True, foreign_key="job.id")
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    level: str = Field(default="INFO")
    message: str


class Contact(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: str = Field(index=True, foreign_key="job.id")

    # Mandatory for a "complete" contact, but automation may discover them partially.
    name: Optional[str] = Field(default=None)
    phone: Optional[str] = Field(default=None)
    email: Optional[str] = Field(default=None)

    linkedin_url: Optional[str] = Field(default=None)
    other_profiles_json: str = Field(default="[]")
    source_url: Optional[str] = Field(default=None)

    is_complete: bool = Field(default=False, index=True)

    emailed_at: Optional[datetime] = Field(default=None, index=True)
    called_at: Optional[datetime] = Field(default=None, index=True)

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def other_profiles(self) -> list[str]:
        try:
            data = json.loads(self.other_profiles_json or "[]")
            if isinstance(data, list):
                return [str(x) for x in data]
            return []
        except json.JSONDecodeError:
            return []

    @other_profiles.setter
    def other_profiles(self, profiles: list[str]) -> None:
        self.other_profiles_json = json.dumps(profiles)

    def recompute_completeness(self) -> None:
        self.is_complete = bool(
            (self.name and self.name.strip())
            and (self.phone and self.phone.strip())
            and (self.email and self.email.strip())
        )


class JobPublic(SQLModel):
    id: str
    requirements: str
    provider_key: str
    status: JobStatus
    progress_total: int
    progress_done: int
    found_contacts: int
    message: str
    created_at: datetime
    updated_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
