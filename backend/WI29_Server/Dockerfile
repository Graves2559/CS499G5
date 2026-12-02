# syntax=docker/dockerfile:1
FROM python:3.11-slim

WORKDIR /app



# lsof is needed by kill_process_on_port(); not included in the slim base image
RUN apt-get update && apt-get install -y --no-install-recommends lsof \
    && rm -rf /var/lib/apt/lists/*

COPY backend/WI29_Server/requirements.txt .
# Cache mount: pip's download/build cache survives across builds (even when requirements.txt changes and
# this layer has to re-run), so the large ML packages (torch, transformers, onnxruntime, rapidocr) are only
# ever actually downloaded once per machine, not on every rebuild. --no-cache-dir is dropped since that
# would otherwise discard the very cache this is meant to reuse.
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt


# The backend is a set of packages under /app/backend: CommonErrors (shared errors), AI (OCR/LLM
# workflows), FolderStructure_User (the File/Folder domain objects AI operates on), UserLogin (accounts),
# Security (encryption keys) and WI29_Server (files, sessions, HTTP). Each bounded context has domain /
# application / infrastructure layers.
COPY backend/CommonErrors ./backend/CommonErrors
COPY backend/AI ./backend/AI
COPY backend/FolderStructure_User ./backend/FolderStructure_User
COPY backend/UserLogin ./backend/UserLogin
COPY backend/Security ./backend/Security
COPY backend/WI29_Server ./backend/WI29_Server
COPY crnn_iam_refined_checkpoint.pt ./
COPY dist ./dist
ENV PYTHONPATH=/app/backend

# The private/free port here is the one used within the main.py of WI29_Server
EXPOSE 8000

# Must do this to ensure that the logs (in Docker) actually tell you the tunneling service's public URL
ENV PYTHONUNBUFFERED=1  

CMD ["python", "-m", "WI29_Server.main"]
