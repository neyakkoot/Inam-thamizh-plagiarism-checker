# Inam – Tamil Plagiarism Checker: Product Decisions & Delivery Plan

## Confirmed product decisions

- Access: Public; users may access the service from the internet.
- Authentication: Required. Users must create an account and sign in before scanning.
- Report history: Enabled. Authenticated users can view their own previous reports.
- Primary audience: Tamil students, teachers, researchers, and publishers.
- Language priority: Tamil-first interface.

## Target architecture

- Frontend: Existing HTML, CSS, and JavaScript application.
- API: Existing Python FastAPI application.
- Authentication: Supabase Auth (email/password, email verification, password reset).
- Database: Supabase PostgreSQL for user-owned report metadata and report history.
- Web discovery: SearXNG deployed as a separately reachable service.
- Hosting: Deploy the frontend and FastAPI API to internet-accessible hosting. GitHub Pages alone cannot run the Python API.

## Security and privacy requirements

- Require a valid Supabase access token for scan and report-history API endpoints.
- Verify access tokens on the server; never trust a user ID supplied by the browser.
- Enforce row-level security so users can read only their own report records.
- Never commit Supabase service-role keys, database passwords, or other secrets.
- Keep uploaded documents private; define retention and deletion behavior before public launch.
- Apply upload limits, request rate limits, and safe source-fetching restrictions.
- Do not describe a similarity score as proof of plagiarism. Show source evidence and limitations.

## Delivery stages

1. Complete and test full webpage-text extraction and exact phrase comparison.
2. Create and configure the Supabase project; add email authentication and protected API routes.
3. Store report metadata and results with user ownership; build the report-history dashboard.
4. Deploy SearXNG and FastAPI, configure environment variables and CORS, and connect the public frontend.
5. Conduct security, privacy, usability, and multi-user tests before public launch.

## Current status

The repository has a FastAPI prototype, document extraction, SearXNG search discovery, and an initial safe webpage extraction helper. Search-result webpages are not yet fetched and compared as part of the scan workflow. Authentication, report persistence, and public deployment are not yet implemented.

No credentials or secrets belong in this repository.
