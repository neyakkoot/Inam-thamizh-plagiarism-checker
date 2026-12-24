from __future__ import annotations

import os
import re
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import fitz
from docx import Document
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

BASE = Path(__file__).resolve().parent
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
MIN_NGRAM_SIZE = max(4, int(os.getenv("MIN_NGRAM_SIZE", "4")))
ALLOWED = {".pdf", ".docx", ".txt"}

app = FastAPI(title="Inam – Tamil Plagiarism & Source Verification", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://neyakkoot.github.io"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u200c", "").replace("\u200d", "")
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
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/health")
async def health():
    return {"status": "ok", "application": "Inam Tamil Plagiarism Checker", "version": "0.1.0"}


@app.post("/api/scan")
async def scan_document(
    file: UploadFile = File(...),
    reference_text: str = Form(""),
    reference_title: str = Form("பயனர் வழங்கிய ஒப்பீட்டு உரை"),
    reference_url: str = Form(""),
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
    return JSONResponse({
        "report_title": "இனம் – தமிழ் கருத்து ஒற்றுமை ஆய்வறிக்கை",
        "document_name": Path(filename).name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pages_or_units_analyzed": len(units),
        "analysis_scope": "பயனர் வழங்கிய ஒப்பீட்டு உரை மட்டும்" if refs else "உள்ளடக்கப் பகுப்பாய்வு மட்டும்; வெளிப்புற மூல ஒப்பீடு இல்லை",
        "external_web_search_performed": False,
        "similarity_score_available": bool(refs),
        "notice": "இந்த மதிப்பு தேர்ந்தெடுக்கப்பட்ட ஒப்பீட்டு உரையுடன் உள்ள n-gram சாளர ஒற்றுமை மட்டுமே. இது இணையம் முழுவதற்குமான plagiarism percentage அல்ல; கருத்துத் திருட்டுக்கான தீர்ப்பும் அல்ல.",
        **result,
    })


@app.get("/api/about")
async def about():
    return {
        "name": "Inam – Tamil Plagiarism & Source Verification",
        "available": ["PDF/DOCX/TXT extraction", "Tamil Unicode normalization", "4+ word exact phrase comparison", "page/unit evidence"],
        "planned": ["Internet-wide search", "semantic similarity", "OCR", "PDF report export"],
    }
