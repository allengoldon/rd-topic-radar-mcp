"""Official open API query builders and deterministic parsers for arXiv, GitHub, and OpenAlex."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
import urllib.parse
import xml.etree.ElementTree as ET

from .models import RDItem, format_iso_utc, parse_iso_datetime, utc_now_iso

ARXIV_API_ENDPOINT = "https://export.arxiv.org/api/query"
GITHUB_SEARCH_REPOS_ENDPOINT = "https://api.github.com/search/repositories"
GITHUB_REPO_RELEASES_TEMPLATE = "https://api.github.com/repos/{repo}/releases"
OPENALEX_WORKS_ENDPOINT = "https://api.openalex.org/works"

ATOM_NS = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"

ARXIV_ID_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:)\s*([a-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?",
    re.IGNORECASE,
)
ARXIV_BARE_ID_RE = re.compile(
    r"^([a-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?$",
    re.IGNORECASE,
)
WHITESPACE_RE = re.compile(r"\s+")
MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MARKDOWN_CODE_RE = re.compile(r"`([^`]+)`")
XML_DANGEROUS_DECL_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def clean_text(raw: Optional[str], max_len: int = 600) -> str:
    """Collapse whitespace, lightly clean markdown noise, and truncate cleanly."""
    if not raw:
        return ""
    text = MARKDOWN_LINK_RE.sub(r"\1", str(raw))
    text = MARKDOWN_CODE_RE.sub(r"\1", text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = WHITESPACE_RE.sub(" ", text).strip()
    if len(text) <= max_len:
        return text
    clipped = text[: max_len - 3].rsplit(" ", 1)[0].strip()
    return (clipped or text[: max_len - 3]).rstrip(".,;:") + "..."


def normalize_doi(raw: Optional[str]) -> str:
    """Normalize a DOI to lowercase bare identifier without URL prefix."""
    if not raw:
        return ""
    value = str(raw).strip()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi:",
    ):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
            break
    return value.strip().rstrip(".,;").lower()


def normalize_arxiv_id(raw: Optional[str]) -> str:
    """Extract canonical versionless arXiv identifier (e.g. '2501.12345')."""
    if not raw:
        return ""
    text = str(raw).strip()
    match = ARXIV_ID_RE.search(text)
    if match:
        return match.group(1).lower()
    bare = ARXIV_BARE_ID_RE.match(text)
    if bare:
        return bare.group(1).lower()
    return ""


def make_stable_id(prefix: str, key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def reconstruct_openalex_abstract(
    inverted_index: Optional[Dict[str, Sequence[int]]]
) -> str:
    """Reconstruct readable abstract text from OpenAlex abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positioned: List[Tuple[int, str]] = []
    for token, positions in inverted_index.items():
        if not isinstance(token, str) or not isinstance(positions, (list, tuple)):
            continue
        for pos in positions:
            if isinstance(pos, int) and pos >= 0:
                positioned.append((pos, token))
    if not positioned:
        return ""
    positioned.sort(key=lambda pair: pair[0])
    return clean_text(" ".join(word for _, word in positioned), max_len=600)


def build_arxiv_query_url(topic: str, max_results: int = 10) -> str:
    """Build an official arXiv Atom API query URL sorted by submission date."""
    tokens = [tok for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9+\-.]*", topic) if tok]
    if not tokens:
        search_query = f'all:"{topic.strip()}"'
    elif len(tokens) == 1:
        search_query = f"all:{tokens[0]}"
    else:
        search_query = " AND ".join(f"all:{tok}" for tok in tokens[:8])
    clamped = max(1, min(50, int(max_results)))
    params = urllib.parse.urlencode(
        {
            "search_query": search_query,
            "start": 0,
            "max_results": clamped,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    return f"{ARXIV_API_ENDPOINT}?{params}"


def build_github_search_url(
    topic: str,
    days_back: int = 90,
    max_results: int = 10,
    reference_now: Optional[datetime] = None,
) -> str:
    """Build an official GitHub Public Search Repositories REST API URL."""
    ref = reference_now or datetime.now(timezone.utc)
    cutoff = (ref - timedelta(days=max(1, int(days_back)))).strftime("%Y-%m-%d")
    clamped = max(1, min(50, int(max_results)))
    query = f"{topic.strip()} pushed:>={cutoff}"
    params = urllib.parse.urlencode(
        {
            "q": query,
            "sort": "stars",
            "order": "desc",
            "per_page": clamped,
        }
    )
    return f"{GITHUB_SEARCH_REPOS_ENDPOINT}?{params}"


def build_github_releases_url(repo_full_name: str, per_page: int = 3) -> str:
    """Build an official GitHub Public Releases API URL for a given owner/repo."""
    owner, repo = repo_full_name.strip("/").split("/", 1)
    safe_repo = f"{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}"
    clamped = max(1, min(20, int(per_page)))
    return f"{GITHUB_REPO_RELEASES_TEMPLATE.format(repo=safe_repo)}?per_page={clamped}"


def get_github_headers() -> Dict[str, str]:
    """Return compliant headers for GitHub Public REST API."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def build_openalex_query_url(
    topic: str,
    days_back: int = 90,
    max_results: int = 10,
    mailto: str = "",
    reference_now: Optional[datetime] = None,
) -> str:
    """Build an official OpenAlex Works API query URL."""
    ref = reference_now or datetime.now(timezone.utc)
    cutoff = (ref - timedelta(days=max(1, int(days_back)))).strftime("%Y-%m-%d")
    clamped = max(1, min(50, int(max_results)))
    params_dict: Dict[str, Any] = {
        "search": topic.strip(),
        "filter": f"from_publication_date:{cutoff}",
        "sort": "cited_by_count:desc",
        "per-page": clamped,
        "select": (
            "id,doi,ids,title,display_name,publication_date,updated_date,"
            "cited_by_count,open_access,primary_location,locations,"
            "authorships,concepts,topics,keywords,abstract_inverted_index"
        ),
    }
    if mailto.strip():
        params_dict["mailto"] = mailto.strip()
    return f"{OPENALEX_WORKS_ENDPOINT}?{urllib.parse.urlencode(params_dict)}"


def parse_arxiv_atom(
    xml_text: str,
    topic: str,
    fetched_at: Optional[str] = None,
) -> List[RDItem]:
    """Parse arXiv official Atom 1.0 XML feed into normalized RDItem records."""
    if not xml_text or not xml_text.strip():
        return []
    if XML_DANGEROUS_DECL_RE.search(xml_text):
        raise ValueError("Rejected XML containing DOCTYPE or ENTITY declarations")

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid arXiv Atom XML payload: {exc}") from exc

    ts = fetched_at or utc_now_iso()
    items: List[RDItem] = []

    for entry in root.findall(f"{ATOM_NS}entry"):
        raw_id = (entry.findtext(f"{ATOM_NS}id") or "").strip()
        title = clean_text(entry.findtext(f"{ATOM_NS}title"), max_len=240)
        if not title:
            continue

        summary = clean_text(entry.findtext(f"{ATOM_NS}summary"), max_len=600)
        published_at = format_iso_utc(
            parse_iso_datetime(entry.findtext(f"{ATOM_NS}published"))
        )
        updated_at = format_iso_utc(
            parse_iso_datetime(entry.findtext(f"{ATOM_NS}updated"))
        ) or published_at

        alt_url = ""
        for link in entry.findall(f"{ATOM_NS}link"):
            rel = (link.attrib.get("rel") or "").strip().lower()
            href = (link.attrib.get("href") or "").strip()
            if rel == "alternate" and href:
                alt_url = href
                break
        if not alt_url:
            alt_url = raw_id
        if alt_url.startswith("http://arxiv.org/"):
            alt_url = "https://" + alt_url[len("http://") :]

        arxiv_id = normalize_arxiv_id(raw_id) or normalize_arxiv_id(alt_url)
        doi = normalize_doi(entry.findtext(f"{ARXIV_NS}doi"))

        authors: List[str] = []
        for author in entry.findall(f"{ATOM_NS}author"):
            name = clean_text(author.findtext(f"{ATOM_NS}name"), max_len=100)
            if name and name not in authors:
                authors.append(name)
            if len(authors) >= 12:
                break

        tags: List[str] = []
        primary_cat = entry.find(f"{ARXIV_NS}primary_category")
        if primary_cat is not None:
            term = (primary_cat.attrib.get("term") or "").strip()
            if term:
                tags.append(term)
        for cat in entry.findall(f"{ATOM_NS}category"):
            term = (cat.attrib.get("term") or "").strip()
            if term and term not in tags:
                tags.append(term)
            if len(tags) >= 10:
                break

        item_key = arxiv_id or alt_url or title
        items.append(
            RDItem(
                item_id=make_stable_id("arxiv", item_key),
                topic=topic,
                source="arxiv",
                sources_merged=["arxiv"],
                item_type="preprint",
                title=title,
                url=alt_url,
                published_at=published_at,
                updated_at=updated_at,
                authors_or_owner=authors,
                summary=summary,
                tags=tags,
                doi=doi,
                arxiv_id=arxiv_id,
                is_open_access=True,
                fetched_at=ts,
            )
        )

    return items


def parse_github_search_repos(
    payload: Union[str, Dict[str, Any]],
    topic: str,
    fetched_at: Optional[str] = None,
) -> List[RDItem]:
    """Parse GitHub Search Repositories JSON payload into RDItem records."""
    if isinstance(payload, str):
        if not payload.strip():
            return []
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid GitHub search JSON payload: {exc}") from exc
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ValueError("GitHub search payload must be JSON text or dict")

    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return []

    ts = fetched_at or utc_now_iso()
    results: List[RDItem] = []

    for repo in raw_items:
        if not isinstance(repo, dict):
            continue
        full_name = str(repo.get("full_name") or "").strip()
        html_url = str(repo.get("html_url") or "").strip()
        if not full_name or not html_url:
            continue

        desc = clean_text(repo.get("description"), max_len=500)
        title = f"{full_name} — {desc[:120]}" if desc else full_name

        owner_obj = repo.get("owner") if isinstance(repo.get("owner"), dict) else {}
        owner_login = str(owner_obj.get("login") or full_name.split("/", 1)[0]).strip()

        tags: List[str] = []
        language = str(repo.get("language") or "").strip()
        if language:
            tags.append(language)
        raw_topics = repo.get("topics")
        if isinstance(raw_topics, list):
            for tag in raw_topics:
                cleaned_tag = str(tag).strip().lower()
                if cleaned_tag and cleaned_tag not in tags:
                    tags.append(cleaned_tag)
                if len(tags) >= 10:
                    break
        license_obj = repo.get("license")
        if isinstance(license_obj, dict):
            spdx = str(license_obj.get("spdx_id") or "").strip()
            if spdx and spdx != "NOASSERTION" and spdx not in tags:
                tags.append(spdx)

        published_at = format_iso_utc(
            parse_iso_datetime(
                repo.get("pushed_at") or repo.get("updated_at") or repo.get("created_at")
            )
        )
        updated_at = format_iso_utc(
            parse_iso_datetime(repo.get("updated_at") or repo.get("pushed_at"))
        ) or published_at

        stars = max(0, int(repo.get("stargazers_count") or 0))
        forks = max(0, int(repo.get("forks_count") or 0))

        results.append(
            RDItem(
                item_id=make_stable_id("ghrepo", full_name.lower()),
                topic=topic,
                source="github_repo",
                sources_merged=["github"],
                item_type="repository",
                title=title,
                url=html_url,
                published_at=published_at,
                updated_at=updated_at,
                authors_or_owner=[owner_login] if owner_login else [],
                summary=desc or f"Public GitHub repository {full_name}",
                tags=tags,
                repo_full_name=full_name,
                stars_count=stars,
                forks_count=forks,
                is_open_access=True,
                fetched_at=ts,
            )
        )

    return results


def parse_github_releases(
    payload: Union[str, List[Dict[str, Any]]],
    repo_full_name: str,
    topic: str,
    fetched_at: Optional[str] = None,
    repo_stars: int = 0,
    repo_forks: int = 0,
) -> List[RDItem]:
    """Parse GitHub Repository Releases JSON list into RDItem records."""
    if isinstance(payload, str):
        if not payload.strip():
            return []
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid GitHub releases JSON payload: {exc}") from exc
    elif isinstance(payload, list):
        data = payload
    else:
        raise ValueError("GitHub releases payload must be JSON text or list")

    ts = fetched_at or utc_now_iso()
    results: List[RDItem] = []

    for rel in data:
        if not isinstance(rel, dict):
            continue
        if rel.get("draft"):
            continue

        tag_name = str(rel.get("tag_name") or "").strip()
        rel_name = clean_text(rel.get("name"), max_len=160)
        html_url = str(rel.get("html_url") or "").strip()
        if not html_url and not tag_name:
            continue

        if rel_name and tag_name and tag_name.lower() not in rel_name.lower():
            title = f"{repo_full_name} {tag_name}: {rel_name}"
        elif rel_name:
            title = f"{repo_full_name}: {rel_name}"
        else:
            title = f"{repo_full_name} Release {tag_name}"

        author_obj = rel.get("author") if isinstance(rel.get("author"), dict) else {}
        author_login = str(
            author_obj.get("login") or repo_full_name.split("/", 1)[0]
        ).strip()

        published_at = format_iso_utc(
            parse_iso_datetime(rel.get("published_at") or rel.get("created_at"))
        )
        summary = clean_text(rel.get("body"), max_len=600) or (
            f"Official GitHub release {tag_name} for {repo_full_name}"
        )

        tags = ["release"]
        if rel.get("prerelease"):
            tags.append("prerelease")
        if tag_name:
            tags.append(tag_name)

        results.append(
            RDItem(
                item_id=make_stable_id("ghrel", f"{repo_full_name.lower()}@{tag_name.lower()}"),
                topic=topic,
                source="github_release",
                sources_merged=["github"],
                item_type="release",
                title=title,
                url=html_url,
                published_at=published_at,
                updated_at=published_at,
                authors_or_owner=[author_login] if author_login else [],
                summary=summary,
                tags=tags,
                repo_full_name=repo_full_name,
                release_tag=tag_name,
                stars_count=max(0, int(repo_stars)),
                forks_count=max(0, int(repo_forks)),
                is_open_access=True,
                fetched_at=ts,
            )
        )

    return results


def parse_openalex_works(
    payload: Union[str, Dict[str, Any]],
    topic: str,
    fetched_at: Optional[str] = None,
) -> List[RDItem]:
    """Parse OpenAlex Works API JSON response into normalized RDItem records."""
    if isinstance(payload, str):
        if not payload.strip():
            return []
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid OpenAlex JSON payload: {exc}") from exc
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ValueError("OpenAlex payload must be JSON text or dict")

    raw_works = data.get("results")
    if not isinstance(raw_works, list):
        return []

    ts = fetched_at or utc_now_iso()
    results: List[RDItem] = []

    for work in raw_works:
        if not isinstance(work, dict):
            continue

        title = clean_text(
            work.get("display_name") or work.get("title"), max_len=240
        )
        if not title:
            continue

        openalex_id = str(work.get("id") or "").strip()
        ids_obj = work.get("ids") if isinstance(work.get("ids"), dict) else {}
        doi = normalize_doi(work.get("doi") or ids_obj.get("doi"))

        arxiv_id = normalize_arxiv_id(ids_obj.get("arxiv"))
        primary_loc = (
            work.get("primary_location")
            if isinstance(work.get("primary_location"), dict)
            else {}
        )
        oa_obj = (
            work.get("open_access") if isinstance(work.get("open_access"), dict) else {}
        )
        locations = work.get("locations") if isinstance(work.get("locations"), list) else []

        landing_url = str(primary_loc.get("landing_page_url") or "").strip()
        oa_url = str(oa_obj.get("oa_url") or "").strip()

        if not arxiv_id:
            for candidate_url in (landing_url, oa_url):
                found = normalize_arxiv_id(candidate_url)
                if found:
                    arxiv_id = found
                    break
        if not arxiv_id:
            for loc in locations:
                if isinstance(loc, dict):
                    found = normalize_arxiv_id(
                        loc.get("landing_page_url") or loc.get("pdf_url")
                    )
                    if found:
                        arxiv_id = found
                        break

        best_url = (
            landing_url
            or oa_url
            or (f"https://doi.org/{doi}" if doi else "")
            or openalex_id
        )

        published_at = format_iso_utc(parse_iso_datetime(work.get("publication_date")))
        updated_at = (
            format_iso_utc(parse_iso_datetime(work.get("updated_date"))) or published_at
        )

        authors: List[str] = []
        authorships = work.get("authorships")
        if isinstance(authorships, list):
            for entry in authorships:
                if not isinstance(entry, dict):
                    continue
                author_info = entry.get("author")
                if isinstance(author_info, dict):
                    name = clean_text(author_info.get("display_name"), max_len=100)
                    if name and name not in authors:
                        authors.append(name)
                if len(authors) >= 12:
                    break

        tags: List[str] = []
        for field_name in ("topics", "keywords", "concepts"):
            entries = work.get(field_name)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict):
                        name = clean_text(entry.get("display_name"), max_len=60)
                        if name and name not in tags:
                            tags.append(name)
                    if len(tags) >= 10:
                        break
            if len(tags) >= 10:
                break

        abstract = reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
        if not abstract:
            source_obj = primary_loc.get("source") if isinstance(primary_loc.get("source"), dict) else {}
            venue = clean_text(source_obj.get("display_name"), max_len=120)
            if venue:
                abstract = f"Indexed in OpenAlex (venue: {venue})."
            else:
                abstract = "Scholarly work indexed in OpenAlex."

        citations = max(0, int(work.get("cited_by_count") or 0))
        is_oa = bool(oa_obj.get("is_oa", False))
        item_key = doi or openalex_id or best_url or title

        results.append(
            RDItem(
                item_id=make_stable_id("oalex", item_key),
                topic=topic,
                source="openalex",
                sources_merged=["openalex"],
                item_type="paper",
                title=title,
                url=best_url,
                published_at=published_at,
                updated_at=updated_at,
                authors_or_owner=authors,
                summary=abstract,
                tags=tags,
                doi=doi,
                arxiv_id=arxiv_id,
                citations_count=citations,
                is_open_access=is_oa,
                fetched_at=ts,
            )
        )

    return results


def get_source_coverage_catalog(source_filter: str = "all") -> Dict[str, Any]:
    """Return official API coverage metadata for MCP get_source_coverage tool."""
    catalog: Dict[str, Dict[str, Any]] = {
        "arxiv": {
            "name": "arXiv Official Atom API",
            "endpoint": ARXIV_API_ENDPOINT,
            "protocol": "HTTPS / Atom 1.0 XML",
            "authRequired": False,
            "itemTypes": ["preprint"],
            "signalsExtracted": [
                "arXiv ID",
                "DOI",
                "authors",
                "abstract",
                "primary/secondary categories",
                "submission & update timestamps",
            ],
            "compliance": "Official public arXiv API; zero scraping, zero PII.",
        },
        "github": {
            "name": "GitHub Public Search & Releases REST API",
            "endpoints": [
                GITHUB_SEARCH_REPOS_ENDPOINT,
                GITHUB_REPO_RELEASES_TEMPLATE,
            ],
            "protocol": "HTTPS / REST JSON (API v2022-11-28)",
            "authRequired": False,
            "optionalTokenEnv": "GITHUB_TOKEN",
            "itemTypes": ["repository", "release"],
            "signalsExtracted": [
                "stars",
                "forks",
                "topics & language",
                "SPDX license",
                "recent push velocity",
                "official release tags & release notes",
            ],
            "compliance": "Official public GitHub REST API; public repositories only.",
        },
        "openalex": {
            "name": "OpenAlex Public Works & Citation API",
            "endpoint": OPENALEX_WORKS_ENDPOINT,
            "protocol": "HTTPS / REST JSON",
            "authRequired": False,
            "politePoolParam": "mailto",
            "itemTypes": ["paper"],
            "signalsExtracted": [
                "citation counts (cited_by_count)",
                "DOI & cross-linked arXiv IDs",
                "reconstructed abstracts",
                "open-access status",
                "research topics, concepts, and keywords",
            ],
            "compliance": "CC0 public scholarly metadata graph; zero paywall bypass.",
        },
    }

    normalized = (source_filter or "all").strip().lower()
    if normalized == "all":
        selected = catalog
    elif normalized in catalog:
        selected = {normalized: catalog[normalized]}
    else:
        raise ValueError(
            f"Unsupported source filter {source_filter!r}; expected 'all', 'arxiv', 'github', or 'openalex'"
        )

    return {
        "sources": selected,
        "crossSourceCapabilities": {
            "deduplicationKeys": ["doi", "arxivId", "canonicalUrl", "normalizedTitle"],
            "scoringDimensions": ["relevanceScore", "impactScore", "recencyScore", "compositeScore"],
            "signalTiers": ["BREAKTHROUGH", "HIGH", "MEDIUM", "EMERGING"],
            "securityControls": [
                "HTTPS-only strict allowlist",
                "Private IP & cloud metadata SSRF blocking",
                "Redirect target re-validation",
                "XML DOCTYPE/ENTITY rejection",
            ],
        },
    }
