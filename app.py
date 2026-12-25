from __future__ import annotations

import asyncio
import os
import re
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

import fitz
from docx import Document
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request
from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
MIN_NGRAM_SIZE = max(4, int(os.getenv("MIN_NGRAM_SIZE", "4")))
SEARXNG_BASE_URL = os.getenv("SEARXNG_BASE_URL", "http://localhost:8080").rstrip("/")
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
MAX_SEARCH_SENTENCES_PER_PAGE = 5
MAX_SEARCH_QUERIES_PER_DOCUMENT = 10
MAX_SEARCH_RESULTS_PER_SENTENCE = 5
MAX_SOURCE_PAGES_TO_FETCH = 8
ALLOWED = {".pdf", ".docx", ".txt"}

app = FastAPI(title="Inam – Tamil Plagiarism & Source Verification", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://neyakkoot.github.io"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

templates = Jinja2Templates(directory=BASE / "templates")


async def require_authenticated_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """Validate the Supabase access token with Supabase Auth."""
    if not SUPABASE_URL or not SUPABASE_PUBLISHABLE_KEY:
        raise HTTPException(503, "Authentication சேவை இன்னும் அமைக்கப்படவில்லை.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "தொடர்வதற்கு முதலில் உள்நுழையவும்.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            response = await client.get(
                f"{SUPABASE_URL}/auth/v1/user",
                headers={
                    "apikey": SUPABASE_PUBLISHABLE_KEY,
                    "Authorization": authorization,
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Authentication சேவையை அணுக முடியவில்லை.") from exc
    if response.status_code != 200:
        raise HTTPException(401, "உள்நுழைவு செல்லுபடியாகவில்லை. மீண்டும் உள்நுழையவும்.")
    try:
        user = response.json()
    except ValueError as exc:
        raise HTTPException(401, "Authentication பதில் சரியாக இல்லை.") from exc
    if not user.get("id") or not user.get("email"):
        raise HTTPException(401, "சரிபார்க்கப்பட்ட பயனர் விவரம் கிடைக்கவில்லை.")
    return user


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u200c", "").replace("\u200d", "").replace("\u200b", " ").replace("\ufeff", " ").replace("\u00ad", "")
    return re.sub(r"\s+", " ", text.replace("\t", " ")).strip()


def tokenize(text: str) -> list[str]:
    normalized = normalize_text(text).casefold()
    return re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)


def extract_document(filename: str, data: bytes) -> list[dict[str, Any]]:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(415, "PDF, DOCX அல்லது TXT கோப்புகளை மட்டும் பதிவேற்றவும்.")
    units: list[dict[str, Any]] = []
    try:
        if ext == ".pdf":
            with fitz.open(stream=data, filetype="pdf") as pdf:
                for number, page in enumerate(pdf, start=1):
                    units.append({"page": number, "text": normalize_text(page.get_text("text"))})
        elif ext == ".docx":
            with tempfile.NamedTemporaryFile(suffix=".docx") as tmp:
                tmp.write(data)
                tmp.flush()
                doc = Document(tmp.name)
            for number, paragraph in enumerate(doc.paragraphs, start=1):
                text = normalize_text(paragraph.text)
                if text:
                    units.append({"page": number, "label": f"பத்தி {number}", "text": text})
        else:
            for number, chunk in enumerate(data.decode("utf-8-sig").split("\f"), start=1):
                text = normalize_text(chunk)
                if text:
                    units.append({"page": number, "text": text})
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, f"ஆவணத்தை வாசிக்க முடியவில்லை: {exc}") from exc
    if not units or not any(unit["text"] for unit in units):
        raise HTTPException(422, "வாசிக்கக்கூடிய உரை இல்லை. Scan செய்யப்பட்ட PDF-க்கு OCR தேவை.")
    return units


def ngrams(tokens: list[str], size: int) -> Counter:
    if len(tokens) < size:
        return Counter()
    return Counter(tuple(tokens[i:i + size]) for i in range(len(tokens) - size + 1))



BOILERPLATE_TERMS = {
    "பக்கம்", "உரையாடல்", "படிக்கவும்", "மூலத்தைத்", "தொகு", "வரலாறு",
    "கவனிப்புநீக்கு", "உசாத்துணைகள்", "நீக்கப்", "பரிந்துரை",
    "திருத்தம்", "வழிசெலுத்தல்", "உள்ளடக்கத்திற்குச்",
}


def is_boilerplate_sentence(sentence: str) -> bool:
    words = set(tokenize(sentence))
    if not words:
        return True
    # Reject navigation / maintenance notices without excluding ordinary
    # sentences merely because they contain one common word.
    boilerplate_hits = len(words & BOILERPLATE_TERMS)
    if boilerplate_hits >= 2:
        return True
    lower = sentence.casefold()
    fixed_phrases = (
        "பக்க வரலாறு", "மூலத்தைத் தொகு", "உரையாடல் பக்கம்",
        "இந்தக் கட்டுரையில் மேற்கோள்கள்", "இதனை நீக்கப் பரிந்துரை",
    )
    return any(phrase in lower for phrase in fixed_phrases)


def select_search_sentences(text: str, limit: int = MAX_SEARCH_SENTENCES_PER_PAGE) -> list[str]:
    """Choose substantive, non-duplicate sentences while rejecting page chrome."""
    cleaned = normalize_text(text)
    parts = re.split(r"(?<=[.!?।])\s+|(?<=…)\s+", cleaned)
    candidates = []
    seen = set()
    for part in parts:
        sentence = part.strip(" \\t-–—")
        tokens = tokenize(sentence)
        key = sentence.casefold()
        tamil_words = sum(1 for word in tokens if re.search(r"[\u0B80-\u0BFF]", word))
        if len(tokens) < 7 or key in seen or is_boilerplate_sentence(sentence):
            continue
        # Prefer actual Tamil content over mixed page furniture and short labels.
        if tamil_words < 5:
            continue
        seen.add(key)
        score = min(len(tokens), 35) + min(tamil_words, 20) * 2
        candidates.append((score, sentence))
    chosen = sorted(candidates, key=lambda item: item[0], reverse=True)[:limit]
    chosen_texts = {sentence for _, sentence in chosen}
    return [sentence for _, sentence in candidates if sentence in chosen_texts]

async def fetch_source_page(url: str) -> str:
    """Safely fetch readable text from a public HTML webpage."""

    import asyncio
    import ipaddress
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ""

    host = parsed.hostname
    try:
        addresses = await asyncio.to_thread(socket.getaddrinfo, host, None)
        resolved_ips = {ipaddress.ip_address(item[4][0]) for item in addresses}
        if not resolved_ips or any(not ip.is_global for ip in resolved_ips):
            return ""
    except (OSError, ValueError):
        return ""

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(12.0),
            follow_redirects=False,
            headers={"User-Agent": "InamTamilResearchBot/1.0"},
        ) as client:
            response = await client.get(url)
            if response.status_code != 200:
                return ""

            content_type = response.headers.get("content-type", "").lower()
            if "text/html" not in content_type:
                return ""
            if len(response.content) > 1_000_000:
                return ""

            soup = BeautifulSoup(response.text, "html.parser")
            for tag in soup([
                "script", "style", "nav", "footer", "header",
                "aside", "form", "noscript",
            ]):
                tag.decompose()

            return normalize_text(soup.get_text(" ", strip=True))[:200000]

    except (httpx.HTTPError, ValueError):
        return ""


def build_search_query(sentence: str) -> tuple[str, str]:
    """Build a focused phrase query and prefer Tamil-language indexing for Tamil text."""
    words = tokenize(sentence)
    phrase_words = words[:12]
    phrase = " ".join(phrase_words)
    query = f'"{phrase}"' if phrase else normalize_text(sentence)[:180]
    is_tamil = bool(re.search(r"[\u0B80-\u0BFF]", sentence))
    language = "ta" if is_tamil else "all"
    return query, language


async def search_searxng(query: str, language: str = "all") -> list[dict[str, str]]:
    """Search the configured SearXNG instance and return a small safe result set."""
    endpoint = f"{SEARXNG_BASE_URL}/search"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(40.0), follow_redirects=False) as client:
            response = await client.get(endpoint, params={"q": query, "format": "json", "language": language})
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        # A slow public search engine should not fail the entire document scan.
        return []

    results = []
    for item in payload.get("results", [])[:MAX_SEARCH_RESULTS_PER_SENTENCE]:
        url = str(item.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            continue
        results.append({
            "title": normalize_text(str(item.get("title", "")))[:300],
            "url": url[:2000],
            "snippet": normalize_text(str(item.get("content", "")))[:1200],
            "engine": normalize_text(str(item.get("engine", "")))[:100],
        })
    return results


def result_is_relevant(query: str, title: str, snippet: str) -> bool:
    query_tokens = set(tokenize(query))
    result_tokens = set(tokenize(f"{title} {snippet}"))
    if not query_tokens:
        return False
    overlap = len(query_tokens & result_tokens)
    # At least two shared terms avoids unrelated search-engine noise.
    return overlap >= 2 and overlap / min(len(query_tokens), 8) >= 0.20


async def search_document_units(units: list[dict[str, Any]]) -> dict[str, Any]:
    """Distribute a small search budget across pages instead of exhausting it early."""
    candidates_by_page = []
    for unit in units:
        candidates = select_search_sentences(unit["text"], limit=2)
        candidates_by_page.append((unit["page"], candidates))

    selected: list[tuple[int, str]] = []
    # Round-robin selection gives later pages a chance even under a strict cap.
    depth = 0
    while len(selected) < MAX_SEARCH_QUERIES_PER_DOCUMENT:
        added = False
        for page_number, sentences in candidates_by_page:
            if depth < len(sentences) and len(selected) < MAX_SEARCH_QUERIES_PER_DOCUMENT:
                selected.append((page_number, sentences[depth]))
                added = True
        if not added:
            break
        depth += 1

    semaphore = asyncio.Semaphore(3)

    async def run_search(page_number: int, sentence: str) -> tuple[int, str, str, list[dict[str, str]]]:
        async with semaphore:
            query, language = build_search_query(sentence)
            raw_results = await search_searxng(query, language)
            relevant = [
                item for item in raw_results
                if result_is_relevant(query, item.get("title", ""), item.get("snippet", ""))
            ]
            return page_number, sentence, query, relevant

    outcomes = await asyncio.gather(
        *(run_search(page_number, sentence) for page_number, sentence in selected)
    )
    page_searches = []
    for unit in units:
        searches = [
            {"query": query, "original_sentence": sentence, "results": results}
            for page_number, sentence, query, results in outcomes
            if page_number == unit["page"]
        ]
        page_searches.append({
            "page": unit["page"],
            "sentences_searched": len(searches),
            "searches": searches,
        })

    return {
        "web_search_provider": "SearXNG",
        "web_search_performed": bool(selected),
        "search_queries_count": len(selected),
        "max_sentences_per_page": 2,
        "page_search_results": page_searches,
    }

async def compare_with_web_sources(units: list[dict[str, Any]], web_search: dict[str, Any]) -> dict[str, Any]:
    """Fetch a bounded set of search-result pages and compare their text with the upload."""
    unique_sources: dict[str, dict[str, str]] = {}
    for page in web_search.get("page_search_results", []):
        for search in page.get("searches", []):
            for item in search.get("results", []):
                url = item.get("url", "")
                if url and url not in unique_sources and len(unique_sources) < MAX_SOURCE_PAGES_TO_FETCH:
                    unique_sources[url] = {
                        "title": item.get("title", "") or url,
                        "url": url,
                        "snippet": item.get("snippet", ""),
                        "engine": item.get("engine", ""),
                    }

    references = []
    for source in unique_sources.values():
        page_text = await fetch_source_page(source["url"])
        source_text = page_text or source["snippet"]
        if source_text:
            references.append({
                "title": source["title"],
                "url": source["url"],
                "text": source_text,
                "engine": source["engine"],
                "content_method": "page" if page_text else "search_snippet",
            })

    comparison = compare_against_corpus(
        units,
        [{"title": item["title"], "url": item["url"], "text": item["text"]} for item in references],
    )
    evidence = []
    for match in comparison["matches"]:
        source = next((item for item in references if item["url"] == match["source_url"]), {})
        evidence.append({
            **match,
            "source_engine": source.get("engine", ""),
            "source_content_method": source.get("content_method", "search_snippet"),
        })

    return {
        "external_source_count": len(unique_sources),
        "external_sources_compared": len(references),
        "external_sources_fetched": sum(1 for item in references if item["content_method"] == "page"),
        "external_sources_snippet_only": sum(1 for item in references if item["content_method"] == "search_snippet"),
        "external_match_count": len(evidence),
        "external_exact_ngram_similarity_percent": comparison["exact_ngram_window_similarity_percent"],
        "external_matched_ngram_windows": comparison["matched_ngram_windows"],
        "external_total_ngram_windows": comparison["total_ngram_windows"],
        "external_matches": evidence,
        "external_sources": [
            {
                "title": item["title"],
                "url": item["url"],
                "engine": item["engine"],
                "content_method": item["content_method"],
            }
            for item in references
        ],
        "external_verification_status": (
            "no_sources" if not references else
            "matches_found" if evidence else
            "no_exact_match_in_checked_sources"
        ),
        "external_comparison_notice": (
            "முக்கியம்: இணைய ஆதாரங்கள் கிடைக்காதது அல்லது சரிபார்க்கப்பட்ட ஆதாரங்களில் துல்லியப் பொருத்தம் கிடைக்காதது "
            "இந்த ஆவணம் சொந்தமாக எழுதப்பட்டது என்பதை நிரூபிக்காது. இணையத்தில் உள்ளடக்கம் குறியிடப்படாமை, "
            "தேடுபொறி வரம்புகள், அணுகல் மறுப்பு, மொழி வேறுபாடு அல்லது உரை மாற்றம் காரணமாகப் பொருத்தம் தவறலாம். "
            "இந்த அறிக்கை சரிபார்க்கப்பட்ட ஆதாரங்களுக்கான சுட்டீடு மட்டுமே; இறுதி plagiarism தீர்ப்பு அல்ல."
        ),
    }

def compare_against_corpus(units: list[dict[str, Any]], references: list[dict[str, str]], n: int = MIN_NGRAM_SIZE) -> dict[str, Any]:
    page_tokens = [tokenize(unit["text"]) for unit in units]
    total_tokens = sum(map(len, page_tokens))
    matched_positions: set[tuple[int, int]] = set()
    evidence: dict[tuple, dict[str, Any]] = {}

    for ref_index, reference in enumerate(references):
        ref_tokens = tokenize(reference.get("text", ""))
        ref_grams = set(ngrams(ref_tokens, n))
        if not ref_grams:
            continue
        for unit_index, tokens in enumerate(page_tokens):
            page_grams = ngrams(tokens, n)
            for gram, occurrence_count in page_grams.items():
                if gram not in ref_grams:
                    continue
                for start in range(len(tokens) - n + 1):
                    if tuple(tokens[start:start + n]) == gram:
                        matched_positions.add((unit_index, start))
                phrase = " ".join(gram)
                key = (unit_index, reference.get("title", f"Reference {ref_index + 1}"), reference.get("url", ""), phrase)
                evidence[key] = {
                    "page": units[unit_index]["page"],
                    "source_title": key[1],
                    "source_url": key[2],
                    "matched_phrase": phrase,
                    "matched_words": n,
                    "occurrences_on_page": occurrence_count,
                    "match_type": "exact_ngram",
                }

    total_windows = sum(max(0, len(tokens) - n + 1) for tokens in page_tokens)
    matched_windows = len(matched_positions)
    percentage = round(100 * matched_windows / total_windows, 2) if total_windows else 0.0
    page_results = []
    for idx, unit in enumerate(units):
        count = max(0, len(page_tokens[idx]) - n + 1)
        hits = sum(1 for page_idx, _ in matched_positions if page_idx == idx)
        page_results.append({
            "page": unit["page"],
            "token_count": len(page_tokens[idx]),
            "matched_ngram_windows": hits,
            "total_ngram_windows": count,
            "exact_ngram_similarity_percent": round(100 * hits / count, 2) if count else 0.0,
        })
    matches = sorted(evidence.values(), key=lambda item: (item["page"], item["source_title"], item["matched_phrase"]))
    return {
        "minimum_consecutive_words": n,
        "total_tokens": total_tokens,
        "total_ngram_windows": total_windows,
        "matched_ngram_windows": matched_windows,
        "exact_ngram_window_similarity_percent": percentage,
        "match_count": len(matches),
        "matches": matches,
        "pages": page_results,
    }


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={"request": request})


@app.get("/health")
async def health():
    return {"status": "ok", "application": "Inam Tamil Plagiarism Checker", "version": "0.1.0"}


@app.post("/api/scan")
async def scan_document(
    file: UploadFile = File(...),
    reference_text: str = Form(""),
    reference_title: str = Form("பயனர் வழங்கிய ஒப்பீட்டு உரை"),
    reference_url: str = Form(""),
    current_user: dict[str, Any] = Depends(require_authenticated_user),
):
    filename = file.filename or "document.txt"
    if Path(filename).suffix.lower() not in ALLOWED:
        raise HTTPException(415, "PDF, DOCX, TXT கோப்புகளை மட்டும் பதிவேற்றவும்.")
    data = await file.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"கோப்பு அளவு {MAX_UPLOAD_MB} MB-ஐ விட அதிகம்.")
    units = extract_document(filename, data)
    refs = []
    if normalize_text(reference_text):
        refs.append({"title": reference_title.strip(), "url": reference_url.strip(), "text": reference_text})
    result = compare_against_corpus(units, refs)
    web_results = await search_document_units(units)
    external_comparison = await compare_with_web_sources(units, web_results)
    return JSONResponse({
        "report_title": "இனம் – தமிழ் கருத்து ஒற்றுமை ஆய்வறிக்கை",
        "document_name": Path(filename).name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pages_or_units_analyzed": len(units),
        "analysis_scope": "பயனர் வழங்கிய ஒப்பீட்டு உரை மற்றும் இணையத் தேடல் முடிவுகள்" if refs else "இணையத் தேடல் முடிவுகளுடன் ஒப்பீடு; பயனர் வழங்கிய மூல உரை இல்லை",
        "external_web_search_performed": web_results["web_search_performed"],
        "similarity_score_available": bool(refs),
        "notice": "பயனர் வழங்கிய மூலத்திற்கான மதிப்பு தனியாகக் கணக்கிடப்படுகிறது. இணைய ஒப்பீடு தனிப் பிரிவில் காட்டப்படும்; எந்த மதிப்பும் முழு இணையத்திற்கான plagiarism சதவீதமோ கருத்துத் திருட்டுக்கான தீர்ப்போ அல்ல.",
        **result,
        **web_results,
        **external_comparison,
    })


@app.get("/api/about")
async def about():
    return {
        "name": "Inam – Tamil Plagiarism & Source Verification",
        "available": ["PDF/DOCX/TXT extraction", "Tamil Unicode normalization", "4+ word exact phrase comparison", "SearXNG web search", "external source text comparison", "page/unit evidence"],
        "planned": ["semantic similarity", "OCR", "PDF report export"],
    }
