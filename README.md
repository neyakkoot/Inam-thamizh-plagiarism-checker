# Inam – Tamil Plagiarism & Source Verification System

**இனம் – தமிழ் கருத்து ஒற்றுமை மற்றும் மூல ஆதாரச் சரிபார்ப்புக் கருவி**

Tamil-first research assistance for finding textual overlap and candidate source references in Tamil documents.

https://neyakkoot.github.io/Inam-thamizh-plagiarism-checker/?file=STP+in+ARHEI+Assignment+Title+Sheet_Tamil.pdf&reference_title=&reference_url=&reference_text=

> Similarity is not proof of plagiarism. Quotations, references, common phrases, and coincidental wording require human review. This report is an evidence aid, not an academic misconduct verdict.

## MVP features
- PDF, DOCX and TXT upload.
- Page-wise PDF extraction; paragraph-wise DOCX extraction.
- Tamil Unicode normalization.
- Exact matching of consecutive sequences of four or more words (configurable).
- Compare against reference text supplied by the researcher.
- Evidence with matched phrase, source title, URL and page/paragraph unit.
- JSON report download.

## Important scope boundary
This initial version compares the uploaded document only with reference text supplied by the user. It does **not** search the whole internet. Internet discovery requires a configured search provider/API, with limits due to indexing, access, licensing and rate limits. Semantic similarity, OCR for scanned PDFs and PDF report export are planned features, not yet implemented.

## Local setup
```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```
Open http://127.0.0.1:8000

## Environment
- MAX_UPLOAD_MB: default 50.
- MIN_NGRAM_SIZE: minimum consecutive token count; default 4.

## Deployment
Deploy this FastAPI application to a Python-capable host. GitHub stores source code; GitHub Pages alone cannot run this Python backend. Never commit API keys or confidential research documents.

## Responsible use
Keep original source details and access dates. Allow researchers to exclude quotations, bibliography and common phrases. Similarity percentages must be interpreted with the matched excerpts and manually reviewed.
