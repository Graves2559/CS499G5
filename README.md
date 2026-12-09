
# Installation (one-time)
docker-compose.yml is to allow you to click the button in the Docker application to run it, without having to interact with the terminal to execute the program.

One `docker compose up --build` starts everything:

| Service | Address | Purpose |
|---|---|---|
| wi29-server | http://localhost:8000 | FastAPI server + the built UI |
| UserCredentials (postgres) | localhost:5432 | Users, key records, and a small index of journal entries (metadata + `media_id`) (databases `user_db`, `keyrecord_db`, `indexDB`) |
| IMG_VID_TXT (mongo) | localhost:27018 | Image/text/video content (GridFS, database `UserFiles`) |
| ollama | localhost:11434 | LLM summarizer backend (see "LLM summarization" below) |
| pgadmin | http://localhost:5050 | Postgres web GUI |

## Frontend

1. Install and start **Docker Desktop**. Nothing else needs to be installed to run the stack (no local Postgres, MongoDB or Node.js) — `backend/WI29_Server/Dockerfile` builds the UI itself in a `node:22-slim` stage and copies its `dist/` output into the server image, so `docker compose up --build` always ships the current frontend.
2. (Optional) To change passwords or ports, copy `backend/Database/.env.example` to `.env` in this folder and edit it. Without it, the defaults below are used.

## LLM summarization

The `ollama` service runs the actual model server; `OLLAMA_PULL_MODEL` in `.env` defaults to `false` so starting the stack never triggers a large, unexpected download on its own. The summarizer returns "Ollama could not be reached" (or an empty model list) until you opt in:

1. Set `OLLAMA_PULL_MODEL=true` in `.env` (see `backend/Database/.env.example`).
2. `docker compose up -d --build ollama` once, to pull `OLLAMA_MODEL` (default `llama3.1:8b`, ~4.7GB — the first pull can take a while). It's kept afterwards in the `ollama_data` volume, so this is a one-time cost.
3. CPU-only inference inside Docker (no GPU passthrough on Mac) is slow — expect tens of seconds per summary, not instant.
4. To add Qwen as a selectable summarizer, run `docker compose exec ollama ollama pull qwen2.5:7b` once.
5. In the app, select OCR and summary models in Input's gear icon (⚙). Run OCR on an image or PDF; enter text or use **Summarize** below OCR output to call the selected LLM.

### Use native Windows Ollama (GPU)

The default `docker compose up -d --build` keeps using the Ollama container so teammates can run the app without installing Ollama. On this Windows machine, start the native Ollama app and run `.\scripts\start-native-ollama.ps1` from PowerShell to use it instead. The script starts Postgres/MongoDB, stops the Ollama container, builds the app with a temporary host override, and checks that the container can reach Ollama.

If that connectivity check fails, set the Windows Ollama `OLLAMA_HOST` environment variable to `0.0.0.0:11434`, restart Ollama, and allow Docker/WSL traffic through Windows Firewall before rerunning the script. Binding to `0.0.0.0` can expose Ollama's unauthenticated API to your network; restrict firewall access to trusted traffic. To return to the teammate-compatible Docker setup, quit native Ollama first (it uses port 11434), then run `docker compose up -d --build` (do not use `down -v`).

## Accounts and saved files

- Sign up in the Login dialog (username, email, password and a confirmation). Signing up emails a 6-digit verification code (expires in 10 minutes, 5 wrong guesses allowed, a "Resend code" button is throttled to 3 per minute); entering it signs you in. Without an `SMTP_HOST` in `.env`, codes are printed to the server logs instead of actually emailed (`docker logs wi29-server`) -- useful for local development. Sign in afterwards with your username or email. Passwords need at least 8 characters with an uppercase letter, a lowercase letter, a number and a symbol; they are stored only as hashes. Each user sees only their own files.
- An **admin** account is created the first time the server starts: username `adminUsername`, password `password`. Change it with `ADMIN_USERNAME` / `ADMIN_PASSWORD` in `.env` before the first start. The server is reachable through a public Cloudflare tunnel, so do not keep the default password when sharing the URL.
- When signed in, folders, uploads and text (Settings → Files) are saved: content in MongoDB, an index row per item in Postgres (`indexDB`). Signed out, files are temporary.
- **Sorting and favorites** (Settings → Files): sort by Name, Date modified or Favorite, ascending or descending (folders always come first, as in `Sorter.py`). Use a file's ••• menu to add it to favorites; favorites show a ★ and are listed in the virtual **Favorites** folder. Only files can be favorites, and nothing can be created in Favorites. Editing a file's name or description updates its date modified; toggling a favorite does not. A file's ••• menu also has **Delete**, which removes the file and its stored content; folders (including Favorites, Input and Output) cannot be deleted.
- A failed send never uses up the resend cooldown: the code is emailed before the pending signup is saved, so if SMTP rejects it you can simply try again (the real reason is logged by `wi29-server`; check it with `docker logs wi29-server`). The "Resend code" countdown matches the server's 60-second cooldown.
- **Recent chats** (sidebar): every Run or Summarize is saved as a chat -- its input text or file name, the recognized text and the summary. Signed in, chats are stored on the server (Postgres `indexDB`, table `chats`, created automatically; the newest 50 are kept) and follow you across browsers; signed out, they are kept in this browser's localStorage. Click a chat to reopen it, the trash icon to delete it, or **New chat** to start fresh.
- **Encrypting files** (Settings → Files → ••• → Encrypt, signed in): **Encrypt never asks for a key.** The first Encrypt creates your account's symmetric key and shows it to you once -- copy it, it is never stored on the server. After that, every Encrypt is one click in any session: the server stores only your account's X25519 *public* key and seals each file's own data key under it (`keyrecord_db.key_records.public_key`), while the private key stays wrapped under your symmetric key. Each file's content is encrypted at rest with real AES-256-GCM (`Security/infrastructure/Cypher.py`) -- the stored bytes are the actual ciphertext, never the plaintext. **Download always gets the file exactly as stored**: for an encrypted file that is the real ciphertext (`application/octet-stream`), never a silently-decrypted copy -- use **Decrypt** first (which does need your key) to download a usable, decrypted copy instead. **Decrypt always asks you to type your key**, never pre-filled. Saving over an encrypted file (e.g. re-running a summary into the same output) keeps it encrypted automatically. Settings → General shows **Create key** before the first key exists and **Reset key** afterwards. Password reset is not connected yet.
- **Resetting the symmetric key** (Settings → General → Reset key) follows 3 cases, each needing a confirmation code sent to your bound email first. **(1) You know your current key:** every encrypted file is decrypted and re-encrypted under the brand-new key. **(2) You have your one-time master recovery code** (shown after every reset): same full rotation, and a fresh master code replaces the used one. **(3) You know neither:** prove your identity (security questions, or phone fallback) through three explicit warnings; you get a new key for everything encrypted from now on, while files encrypted so far **stay encrypted under their old key** -- they are not deleted, and become readable again only if that old key or master code ever turns up.

## Connecting to the databases

| | Postgres | MongoDB |
|---|---|---|
| From your computer | `localhost:5432`, user `postgres`, password `changeme` | `mongodb://localhost:27018` (MongoDB Compass) |
| From inside Docker | `postgres:5432` | `mongo:27017` |

- Postgres connection string: `postgresql://postgres:changeme@localhost:5432/<user_db | keyrecord_db | indexDB>`
- pgAdmin login: `admin@example.com` / `changeme`. The server **UserCredentials** is already registered; enter the Postgres password (`changeme`) when asked.
- In MongoDB Compass, name the connection **IMG_VID_TXT**. The database is **UserFiles**.
- MongoDB uses port **27018** on your computer, so it does not collide with a locally installed MongoDB on 27017. Connecting a GUI to 27017 shows your local database, not the Docker one.


# Run

1. [Terminal] (go to the directory of (in this case) CS499G5) (related: cd, ls)
2. [Terminal] run: docker compose up --build

Stop with `docker compose down` (keeps the data) or `docker compose down -v` (also deletes the Postgres, Mongo and pgAdmin data).

# Repository structure

The tree below shows the checked-in source and configuration layout. Local environments and generated output (such as `.venv/`, `node_modules/`, and `dist/`) are intentionally omitted.

```
CS499G5/
  app/                 React + TypeScript frontend
    application/       frontend use cases and gateway interfaces
    components/        UI components
    domain/            frontend rules
    hooks/             shared UI hooks
    infrastructure/    API and download adapters
    main.tsx, page.tsx, types.ts, globals.css
  backend/
    AI/                OCR and LLM workflow
      application/     workflow, OCR/LLM services, ports, model catalog
      domain/          model and result types
      infrastructure/  OCR engines, model routing, Ollama adapter
      interface/       AI API routes and schemas
      Training/        CRNN training script
    CommonErrors/      shared application errors
    Database/          Postgres Dockerfile, initialization SQL, pgAdmin config
    FolderStructure_User/ file and folder storage model and utilities
    MongoDB_files/     MongoDB/GridFS-related modules and documentation
    Security/          encryption and key-management layers
    UserLogin/         account and verification layers
    WI29_Server/       FastAPI server, file/auth services, adapters, and routes
    tests/             backend unit, architecture, and end-to-end tests
    conftest.py, pytest.ini
  public/              static frontend assets
  scripts/             architecture check and native Ollama helper
  TTS/                 speech-related scripts
  crnn_iam_refined_checkpoint.pt
  docker-compose.yml   application and service orchestration
  package.json         frontend scripts and dependencies
  index.html, tsconfig.json, vite.config.ts
```

# Architecture

The primary backend application follows clean architecture: source code dependencies point inward.

```
backend/
  AI/                  OCR and LLM
    application/
    domain/
    infrastructure/
    interface/
    Training/
  CommonErrors/        shared errors (no HTTP knowledge)
  UserLogin/           account rules, use cases, and Postgres adapter
  Security/            encryption/key domain, services, and adapters
  WI29_Server/         file and account use cases, HTTP, and storage adapters
    domain/
    application/
    infrastructure/
    interface/
    Container.py       composition root for concrete services
    httpAPI.py         constructs the FastAPI app; main.py starts the server
  Database/            Postgres schemas and database image configuration
  tests/               unit, architecture, and end-to-end tests
```

- **domain** imports nothing from the other layers and does no I/O; **application** imports only the domain, the shared `CommonErrors` and the ports it defines (it reaches another context such as accounts through a port, never by importing its classes); **infrastructure** and **interface** implement/consume those ports and never import each other; only `Container.py` builds concrete infrastructure. `backend/tests/test_architecture.py` fails if an import breaks any of this.
- Use cases are tested against small in-memory fakes (`backend/tests/Fakes.py`), with no database: from the `backend` folder run `python -m pytest tests` (needs `pytest`). Swapping Postgres or MongoDB means writing a new class for a port and changing `Container.py`.
- Business rules live in the use cases, not in the routes: for example, every sign-in gives the user their default folders (the `onSignedIn` hook that `Container.py` passes to `AuthService`), and listing files creates any that are missing.
- Frontend (`app/`), same direction of dependencies:
  - `domain/`: pure rules (sorting, unique names, upload checks); `types.ts` holds the shared data types.
  - `application/`: `ports.ts` (the `AuthGateway` / `FilesGateway` interfaces) and the hooks `useAuth` / `useFiles` (state and use cases). They never call `fetch`.
  - `infrastructure/`: `api.ts` (the only code that calls the server, implements the gateways) and `download.ts`.
  - `components/` and `hooks/useFileUrl.ts`: rendering only; components never import `infrastructure/api`.
  - `page.tsx` is the composition point: it passes `api` into the hooks.
  - `npm run check:architecture` fails on any import that points the wrong way.
- Errors: the application raises `CommonErrors.Errors` types; `interface/ErrorHandlers.py` is the one place that picks the HTTP status (e.g. duplicate username/email is **409**).

# Notes

- The schema is in `backend/Database/init/`. Postgres only runs these files on an **empty** volume. The server applies the pending-email verification column migration automatically when it connects to an existing `user_db`. Do not run `docker compose down -v` unless you intend to delete all stored database data.
- Content in Mongo is linked to Postgres by `index_entries.media_id` (= the GridFS file `_id`). See `backend/WI29_Server/infrastructure/MongoContentStore.py` and `PostgresFileRepositories.py`.
- If port 5432, 27018 or 5050 is already used on your computer, change it in `.env` (`POSTGRES_PORT`, `MONGO_PORT`, `PGADMIN_PORT`) or stop the other program. Port 8000 is set in `docker-compose.yml`.
- The default passwords (`changeme`) are for local development only.


# PROBLEMS AND SOLUTIONS

1. If your docker doesn't appear, try on the terminal: open -a Docker

