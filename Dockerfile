# person8 — Cloud Run image. Installs the package (src layout) so `person8.*`
# absolute imports resolve, then serves the ADK web UI on Cloud Run's $PORT.
FROM python:3.11-slim

WORKDIR /app

# Build deps first (pyproject needs README + LICENSE; hatch builds from src/).
# [ingest] adds docx/xlsx/pdf extraction for the onboarding sweep.
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[ingest]"

# Demo material for the hosted onboarding flow: the container has no user
# files, so scan_directories/ingest_documents point at /app/demo_workspace
# (sample project working docs the agent scans/ingests on camera).
COPY demo_workspace ./demo_workspace

# Cloud Run injects PORT (default 8080). adk web must bind 0.0.0.0.
ENV PORT=8080
EXPOSE 8080
# PERSON8_SESSION_SERVICE_URI (e.g. a database URI) makes sessions + user-memory
# durable. Falls back to ADK's in-memory service when unset (local/dev).
CMD ["sh", "-c", "adk web src --host 0.0.0.0 --port ${PORT} ${PERSON8_SESSION_SERVICE_URI:+--session_service_uri \"$PERSON8_SESSION_SERVICE_URI\"}"]
