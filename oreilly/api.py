"""O'Reilly Learning API client for fetching book data."""

import re
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

API_BASE = "https://api.oreilly.com"
LEARNING_BASE = "https://learning.oreilly.com"
SEARCH_URL = f"{LEARNING_BASE}/api/v2/search/"


@dataclass
class Chapter:
    title: str
    url: str
    content_html: str = ""
    order: int = 0
    filename: str = ""


@dataclass
class BookMeta:
    identifier: str
    title: str
    authors: list[str] = field(default_factory=list)
    publisher: str = ""
    description: str = ""
    isbn: str = ""
    cover_url: str = ""
    language: str = "en"
    published_date: str = ""
    chapters: list[Chapter] = field(default_factory=list)
    flat_toc: list[dict] = field(default_factory=list)


class ApiError(Exception):
    pass


class OreillyApi:
    def __init__(self, session: requests.Session):
        self.session = session

    def search_books(self, query: str, limit: int = 10) -> list[dict]:
        """Search for books on O'Reilly."""
        params = {
            "query": query,
            "limit": limit,
            "field": "title",
            "formats": "book",
        }
        resp = self._get(SEARCH_URL, params=params)
        results = []
        for item in resp.get("results", []):
            results.append({
                "id": item.get("archive_id", ""),
                "title": item.get("title", ""),
                "authors": item.get("authors", []),
                "publisher": item.get("publishers", [""])[0] if item.get("publishers") else "",
                "isbn": item.get("isbn", ""),
                "url": item.get("web_url", ""),
                "cover": item.get("cover_url", ""),
            })
        return results

    def get_book_metadata(self, book_id: str) -> BookMeta:
        """Fetch full metadata for a book by its ID."""
        book_id = self._normalize_id(book_id)

        # Use v1 API for rich metadata (authors, publisher, cover, etc.)
        v1_url = f"{API_BASE}/api/v1/book/{book_id}/"
        data = self._get(v1_url)

        authors = []
        for a in data.get("authors", []):
            if isinstance(a, dict):
                authors.append(a.get("name", ""))
            elif isinstance(a, str):
                authors.append(a)

        publishers = data.get("publishers", [])
        publisher = ""
        if publishers:
            pub = publishers[0]
            publisher = pub.get("name", "") if isinstance(pub, dict) else str(pub)

        meta = BookMeta(
            identifier=book_id,
            title=data.get("title", "Unknown"),
            authors=authors,
            publisher=publisher,
            description=data.get("description", ""),
            isbn=data.get("isbn", book_id),
            cover_url=data.get("cover", ""),
            language=data.get("language", "en"),
            published_date=data.get("issued", ""),
        )

        # Get flat TOC and deduplicate by filename
        flat_toc_url = data.get("flat_toc") or f"{API_BASE}/api/v1/book/{book_id}/flat-toc/"
        meta.flat_toc = self._get_flat_toc(flat_toc_url, book_id)

        return meta

    def get_chapter_content(self, book_id: str, filename: str) -> str:
        """Download the HTML content of a single chapter file."""
        url = f"{API_BASE}/api/v2/epubs/urn:orm:book:{book_id}/files/{filename}"
        resp = self.session.get(url, timeout=30)
        resp.raise_for_status()
        return resp.text

    def download_asset(self, url: str) -> bytes:
        """Download a binary asset (image, stylesheet, etc.)."""
        if not url.startswith("http"):
            url = urljoin(API_BASE, url)
        resp = self.session.get(url, timeout=30)
        resp.raise_for_status()
        return resp.content

    def _get_flat_toc(self, toc_url: str, book_id: str) -> list[dict]:
        """Get a deduplicated list of chapters from the flat TOC."""
        data = self._get(toc_url)

        if not isinstance(data, list):
            data = data.get("results", data.get("children", []))

        # Deduplicate: flat TOC has one entry per section/heading,
        # but multiple sections can point to the same file.
        # We want one entry per unique filename.
        seen_filenames = set()
        chapters = []
        for item in data:
            filename = item.get("filename", "")
            if not filename or filename in seen_filenames:
                continue
            seen_filenames.add(filename)
            chapters.append({
                "title": item.get("label", item.get("title", "Chapter")),
                "filename": filename,
                "url": f"{API_BASE}/api/v2/epubs/urn:orm:book:{book_id}/files/{filename}",
                "depth": item.get("depth", 0),
                "order": item.get("order", 0),
            })

        return chapters

    def _get(self, url: str, params: dict | None = None) -> dict | list:
        """Perform an authenticated GET request returning JSON."""
        try:
            resp = self.session.get(url, params=params, timeout=30)
            if resp.status_code == 401:
                raise ApiError("Session expired. Please login again.")
            if resp.status_code == 403:
                raise ApiError("Access denied. Your session may have expired.")
            if resp.status_code == 404:
                raise ApiError(f"Resource not found: {url}")
            if resp.status_code == 429:
                retry_after = int(resp.headers.get("Retry-After", 10))
                time.sleep(retry_after)
                return self._get(url, params)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.JSONDecodeError:
            raise ApiError(f"Invalid JSON response from {url}")
        except ApiError:
            raise
        except requests.RequestException as e:
            raise ApiError(f"Request failed: {e}")

    @staticmethod
    def _normalize_id(book_id: str) -> str:
        """Extract book ID from URL or return as-is."""
        # Handle full URLs like https://learning.oreilly.com/library/view/book-title/9781234567890/
        match = re.search(r"/(\d{13}|\d{10})/?", book_id)
        if match:
            return match.group(1)
        # Handle urn:orm:book:XXXX format
        if book_id.startswith("urn:"):
            return book_id.split(":")[-1]
        return book_id.strip("/")

    @staticmethod
    def extract_book_id(url_or_id: str) -> str:
        """Public helper to extract book ID from various input formats."""
        return OreillyApi._normalize_id(url_or_id)
