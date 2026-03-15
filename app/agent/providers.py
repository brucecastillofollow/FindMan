from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Iterable, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


@dataclass
class ContactCandidate:
    name: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    linkedin_url: Optional[str] = None
    other_profiles: Optional[list[str]] = None
    source_url: Optional[str] = None

    @property
    def is_complete(self) -> bool:
        return bool(self.name and self.phone and self.email)


class ContactProvider:
    """Pluggable contact data provider.

    NOTE: This demo intentionally does NOT do web-wide scraping.
    Providers should only operate on user-provided inputs and compliant sources.
    """

    def iter_candidates(self) -> Iterable[ContactCandidate]:
        raise NotImplementedError


class MockProvider(ContactProvider):
    def __init__(self, *, count: int, seed: int = 42) -> None:
        self.count = count
        self.random = random.Random(seed)

    def iter_candidates(self) -> Iterable[ContactCandidate]:
        first_names = [
            "Alex",
            "Sam",
            "Jamie",
            "Taylor",
            "Jordan",
            "Morgan",
            "Casey",
            "Riley",
            "Avery",
            "Quinn",
        ]
        last_names = ["Lee", "Chen", "Patel", "Garcia", "Kim", "Ng", "Singh", "Brown"]

        for i in range(self.count):
            fn = self.random.choice(first_names)
            ln = self.random.choice(last_names)
            name = f"{fn} {ln}"
            email = f"{fn.lower()}.{ln.lower()}{i}@example.com"
            phone = f"+1-555-{self.random.randint(100, 999)}-{self.random.randint(1000, 9999)}"
            linkedin = f"https://www.linkedin.com/in/{fn.lower()}{ln.lower()}{i}/"
            yield ContactCandidate(
                name=name,
                phone=phone,
                email=email,
                linkedin_url=linkedin,
                other_profiles=[f"https://github.com/{fn.lower()}{ln.lower()}{i}"],
                source_url="mock://generator",
            )


class UrlExtractorProvider(ContactProvider):
    """Extracts contact-like strings from user-provided URLs.

    Conservative heuristic extraction (emails/phones/social links) from HTML text.
    """

    EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
    PHONE_RE = re.compile(r"(\+?\d[\d\s\-()]{7,}\d)")

    def __init__(self, *, urls: list[str], timeout_s: int = 12) -> None:
        self.urls = urls
        self.timeout_s = timeout_s
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": (
                    "FindManDemo/1.0 (+https://example.com) "
                    "Demo extractor; please comply with site ToS and privacy laws."
                )
            }
        )

    def iter_candidates(self) -> Iterable[ContactCandidate]:
        for url in self.urls:
            yield from self._extract_from_url(url)

    def _extract_from_url(self, url: str) -> list[ContactCandidate]:
        resp = self._session.get(url, timeout=self.timeout_s)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        title = (soup.title.string.strip() if soup.title and soup.title.string else "").strip()
        h1 = (soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else "").strip()
        fallback_name = h1 or title
        if not fallback_name:
            parsed = urlparse(url)
            fallback_name = parsed.netloc or "Unknown"

        text = soup.get_text("\n", strip=True)

        emails = sorted(set(self.EMAIL_RE.findall(text)))
        phones = sorted(set(self._normalize_phone(p) for p in self.PHONE_RE.findall(text)))
        phones = [p for p in phones if p]

        linkedin = self._first_link(soup, "linkedin.com/")
        other: list[str] = []
        for token in ["github.com/", "twitter.com/", "x.com/", "facebook.com/", "instagram.com/"]:
            found = self._first_link(soup, token)
            if found and found not in other and found != linkedin:
                other.append(found)

        candidates: list[ContactCandidate] = []
        if emails or phones:
            emails2: list[Optional[str]] = emails[:10] if emails else [None]
            phones2: list[Optional[str]] = phones[:10] if phones else [None]

            for email in emails2:
                for phone in phones2:
                    candidates.append(
                        ContactCandidate(
                            name=fallback_name,
                            phone=phone,
                            email=email,
                            linkedin_url=linkedin,
                            other_profiles=other,
                            source_url=url,
                        )
                    )
        return candidates

    @staticmethod
    def _first_link(soup: BeautifulSoup, contains: str) -> Optional[str]:
        for a in soup.find_all("a", href=True):
            href = str(a.get("href") or "")
            if contains in href:
                return href
        return None

    @staticmethod
    def _normalize_phone(raw: str) -> str:
        raw = raw.strip()
        raw = re.sub(r"\s+", " ", raw)
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 8 or len(digits) > 20:
            return ""
        return raw
