from datetime import datetime, timezone as dt_timezone
import html
from html.parser import HTMLParser
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from django.conf import settings

from .models import JobNotification

DEFAULT_ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
DEFAULT_TIMEOUT = 15
ALLOWED_URL_SCHEMES = {"http", "https"}
DEFAULT_COMPANY_LOGO = (
    "https://images.unsplash.com/photo-1486406146926-c627a92ad1ab"
    "?auto=format&fit=crop&w=400&q=80"
)

_BLOCK_TAGS = {
    "p",
    "br",
    "div",
    "li",
    "ul",
    "ol",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "tr",
    "blockquote",
}
_SKIP_CONTENT_TAGS = {"script", "style"}


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _SKIP_CONTENT_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0:
            if tag == "li":
                self._parts.append("\n- ")
            elif tag in _BLOCK_TAGS:
                self._parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_CONTENT_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self):
        text = "".join(self._parts)
        text = html.unescape(text)
        text = re.sub(r"[ \t\r\f\v]+", " ", text)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def html_to_text(raw_html):
    if not raw_html:
        return ""
    parser = _HTMLTextExtractor()
    parser.feed(str(raw_html))
    parser.close()
    return parser.get_text()


def _sanitize_url(url):
    if not url:
        return ""
    cleaned = str(url).strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() in ALLOWED_URL_SCHEMES and parsed.netloc:
        return cleaned[:500]
    return ""


def _map_employment_type(job_types):
    if not isinstance(job_types, list):
        return "Full-Time"
    joined = " ".join(str(item).lower() for item in job_types)
    if any(
        keyword in joined
        for keyword in ("intern", "praktik", "working student", "werkstudent")
    ):
        return "Internship"
    if any(keyword in joined for keyword in ("part-time", "part time", "teilzeit")):
        return "Part-Time"
    return "Full-Time"


def _format_location(location, remote):
    cleaned = str(location or "").strip()
    if remote:
        if not cleaned:
            return "Remote"
        if "remote" not in cleaned.lower():
            cleaned = f"{cleaned} (Remote)"
    return (cleaned or "Not specified")[:150]


def _format_salary(salary):
    if isinstance(salary, dict):
        low = salary.get("min") or salary.get("from")
        high = salary.get("max") or salary.get("to")
        currency = salary.get("currency", "")
        if low and high:
            return f"{low}-{high} {currency}".strip()[:100]
        if low:
            return f"{low} {currency}".strip()[:100]
        if high:
            return f"Up to {high} {currency}".strip()[:100]
    if salary:
        text = str(salary).strip()
        if text:
            return text[:100]
    return "Not disclosed"


def _parse_created_at(raw_value):
    if raw_value is None or raw_value == "":
        return None
    if isinstance(raw_value, (int, float)):
        try:
            return datetime.fromtimestamp(raw_value, tz=dt_timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(raw_value, str):
        try:
            return datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def normalize_arbeitnow_job(raw_job):
    if not isinstance(raw_job, dict):
        return None

    slug = str(raw_job.get("slug") or "").strip()
    apply_link = _sanitize_url(raw_job.get("url"))
    external_id = (slug or apply_link)[:255]
    if not external_id:
        return None

    title = str(raw_job.get("title") or "Untitled Position").strip()[:200]
    company_name = str(raw_job.get("company_name") or "Unknown Company").strip()[:200]
    tags_raw = raw_job.get("tags")
    tags = [str(tag).strip() for tag in tags_raw if str(tag).strip()] if isinstance(tags_raw, list) else []
    remote = bool(raw_job.get("remote"))

    job_role = (tags[0] if tags else title)[:150]
    required_skills = (", ".join(tags) if tags else "See description")[:300]
    description = html_to_text(raw_job.get("description") or "") or "No description provided."

    return {
        "external_id": external_id,
        "slug": slug,
        "source": "Arbeitnow",
        "job_title": title,
        "company_name": company_name,
        "job_description": description,
        "job_role": job_role,
        "required_skills": required_skills,
        "experience_required": "Not specified",
        "job_location": _format_location(raw_job.get("location"), remote),
        "employment_type": _map_employment_type(raw_job.get("job_types")),
        "salary_package": _format_salary(raw_job.get("salary")),
        "number_of_openings": 1,
        "application_deadline": None,
        "apply_link": apply_link,
        "job_status": "Active",
        "company_logo": DEFAULT_COMPANY_LOGO,
        "remote": remote,
        "tags": tags,
        "posted_at": _parse_created_at(raw_job.get("created_at")),
    }


def _get_api_config():
    url = getattr(settings, "ARBEITNOW_API_URL", DEFAULT_ARBEITNOW_URL)
    timeout = getattr(settings, "ARBEITNOW_API_TIMEOUT", DEFAULT_TIMEOUT)
    return url, timeout


def fetch_arbeitnow_page(page=1):
    try:
        page_num = max(1, int(page))
    except (TypeError, ValueError):
        page_num = 1

    base_url, timeout = _get_api_config()
    separator = "&" if "?" in base_url else "?"
    url = f"{base_url}{separator}{urlencode({'page': page_num})}"

    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Jobify/1.0 (Django Job Board Integration)",
        },
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8")
            payload = json.loads(raw_body)
            if not isinstance(payload, dict):
                return None, "Unexpected response format from Arbeitnow API."
            return payload, None
    except HTTPError as exc:
        return None, f"Arbeitnow API returned HTTP {exc.code}."
    except URLError as exc:
        return None, f"Could not reach Arbeitnow API: {exc.reason}"
    except TimeoutError:
        return None, "Arbeitnow API request timed out."
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, "Failed to parse JSON response from Arbeitnow API."


def _matches_filters(job, query="", location="", remote_only=False, employment_type="All"):
    if remote_only and not job["remote"]:
        return False
    if employment_type and employment_type != "All" and job["employment_type"] != employment_type:
        return False
    if location and location.lower() not in job["job_location"].lower():
        return False
    if query:
        needle = query.lower()
        haystack = " ".join(
            [
                job["job_title"],
                job["company_name"],
                job["job_role"],
                job["required_skills"],
                job["job_description"],
            ]
        ).lower()
        if needle not in haystack:
            return False
    return True


def fetch_arbeitnow_jobs(
    page=1,
    query="",
    location="",
    remote_only=False,
    employment_type="All",
):
    try:
        page_num = max(1, int(page))
    except (TypeError, ValueError):
        page_num = 1

    payload, error = fetch_arbeitnow_page(page=page_num)
    if error:
        return {
            "jobs": [],
            "page": page_num,
            "has_next": False,
            "has_prev": page_num > 1,
            "meta": {},
            "error": error,
        }

    raw_jobs = payload.get("data") or []
    jobs = []
    for raw_job in raw_jobs:
        normalized = normalize_arbeitnow_job(raw_job)
        if not normalized:
            continue
        if _matches_filters(
            normalized,
            query=query,
            location=location,
            remote_only=remote_only,
            employment_type=employment_type,
        ):
            jobs.append(normalized)

    links = payload.get("links") if isinstance(payload.get("links"), dict) else {}
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}

    has_next = bool(links.get("next"))
    if not has_next and meta.get("current_page") and meta.get("last_page"):
        has_next = meta["current_page"] < meta["last_page"]

    has_prev = bool(links.get("prev")) or page_num > 1

    return {
        "jobs": jobs,
        "page": page_num,
        "has_next": has_next,
        "has_prev": has_prev,
        "meta": meta,
        "error": None,
    }


def upsert_arbeitnow_job(normalized):
    defaults = {
        "source": "Arbeitnow",
        "job_title": normalized["job_title"],
        "company_name": normalized["company_name"],
        "job_description": normalized["job_description"],
        "job_role": normalized["job_role"],
        "required_skills": normalized["required_skills"],
        "experience_required": normalized["experience_required"],
        "job_location": normalized["job_location"],
        "employment_type": normalized["employment_type"],
        "salary_package": normalized["salary_package"],
        "number_of_openings": normalized["number_of_openings"],
        "application_deadline": normalized["application_deadline"],
        "apply_link": normalized["apply_link"],
        "job_status": normalized["job_status"],
        "company_logo": normalized["company_logo"],
    }
    return JobNotification.objects.update_or_create(
        external_id=normalized["external_id"],
        defaults=defaults,
    )


def find_and_import_arbeitnow_job(external_id, page=1):
    existing = JobNotification.objects.filter(external_id=external_id).first()
    if existing:
        return existing, False, None

    payload, error = fetch_arbeitnow_page(page=page)
    if error:
        return None, False, error

    for raw_job in payload.get("data") or []:
        normalized = normalize_arbeitnow_job(raw_job)
        if normalized and normalized["external_id"] == external_id:
            job, created = upsert_arbeitnow_job(normalized)
            return job, created, None

    return None, False, "Job listing was not found on Arbeitnow."


def sync_arbeitnow_jobs(page=1, limit=None):
    payload, error = fetch_arbeitnow_page(page=page)
    if error:
        return 0, 0, error

    raw_jobs = payload.get("data") or []
    if limit is not None:
        raw_jobs = raw_jobs[: max(0, int(limit))]

    created_count = 0
    updated_count = 0
    for raw_job in raw_jobs:
        normalized = normalize_arbeitnow_job(raw_job)
        if not normalized:
            continue
        _, created = upsert_arbeitnow_job(normalized)
        if created:
            created_count += 1
        else:
            updated_count += 1

    return created_count, updated_count, None
