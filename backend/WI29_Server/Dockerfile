#
# Stage 1: build the UI (app/) into dist/ so docker compose up --build always
# ships the current frontend, instead of relying on a developer running
# `npm run build` by hand first.
FROM node:22-slim AS frontend-build

WORKDIR /ui

COPY package.json package-lock.json ./
RUN npm ci

COPY index.html vite.config.ts tsconfig.json ./
COPY public ./public
COPY app ./app
RUN npm run build

# Stage 2: the actual server image
FROM python:3.11-slim

WORKDIR /app



# lsof is needed by kill_process_on_port(); not included in the slim base image
RUN apt-get update && apt-get install -y --no-install-recommends lsof \
    && rm -rf /var/lib/apt/lists/*

COPY backend/WI29_Server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


# The backend is a set of packages under /app/backend: CommonErrors (shared errors), UserLogin (accounts) and
# WI29_Server (files, sessions, HTTP). Each has domain / application / infrastructure layers.
COPY backend/CommonErrors ./backend/CommonErrors
COPY backend/UserLogin ./backend/UserLogin
COPY backend/WI29_Server ./backend/WI29_Server
COPY --from=frontend-build /ui/dist ./dist
ENV PYTHONPATH=/app/backend

# The private/free port here is the one used within the main.py of WI29_Server
EXPOSE 8000

# Must do this to ensure that the logs (in Docker) actually tell you the tunneling service's public URL
ENV PYTHONUNBUFFERED=1  

CMD ["python", "-m", "WI29_Server.main"]
