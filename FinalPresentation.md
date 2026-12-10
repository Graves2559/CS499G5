# ClosedAI: Final Presentation (15 minutes)

*Product pitch for potential customers. Rehearse it so it fits in 15 minutes.*

| Section | Time | Suggested speaker |
| --- | --- | --- |
| A. Problem and Motivation | 2 min | Presenter 1 |
| B. Product Introduction and Value Proposition | 2 min | Presenter 2 |
| C. Live Product Demonstration | 8 min | Presenters 3 and 4 (one drives, one narrates) |
| D. Technical Highlights | 2 min | Presenter 5 |
| E. Conclusion and Future Vision | 1 min | Presenter 1 |

Every team member needs a real speaking part (rubric: Team Participation, 10 points). Reassign the names above to match your team, and let each person talk about the part they built.

---

## A. Problem and Motivation (2 min)

**Hook (say this first):**
"Raise your hand if you have ever photographed a page of notes, a receipt or a contract, and then spent twenty minutes retyping it, or scrolling through it to find the one sentence that mattered."

**The scenario:** Maya is a graduate student. After a week of lectures she has 40 photos of whiteboards, a pile of scanned journal PDFs, and a deadline. She has three bad options:

1. **Retype everything.** Slow, and she makes mistakes.
2. **Upload it to a free online OCR or AI tool.** Her unpublished research and her classmates' names now sit on a stranger's server.
3. **Skim it all and hope.** She misses the key points.

**Who has this problem:** students, researchers, paralegals, clinic staff, small-business owners, and anyone who works with paper or scanned documents.

**Why it matters:**
- Paper and scans cannot be searched, copied, summarized or listened to. They are locked.
- The tools that unlock them mostly send your documents to someone else's cloud.
- People who are blind, have low vision or have dyslexia cannot use an image of text at all unless it is turned into real text and read aloud.

**Needs this gives us:** (1) accurate text from images and PDFs, (2) a fast way to get the gist, (3) accessibility, (4) privacy and control over personal documents.

---

## B. Product Introduction and Value Proposition (2 min)

**One sentence:** ClosedAI turns images, scanned PDFs and plain text into searchable, summarized and spoken text, and it keeps your documents private and under your control.

**What it does (one pipeline):**
- **Read it:** OCR extracts text from photos and scanned PDFs.
- **Shorten it:** a local language model summarizes the text, or follows your own custom prompt ("list the action items", "explain this for a beginner").
- **Understand it:** select any word and press Define to see its definition.
- **Hear it:** text-to-speech reads the output aloud with Play / Pause / Resume and a volume control.
- **Keep it:** results, files and chats are saved to your account. Sensitive files can be encrypted.

**Who benefits:** students and researchers (notes and papers), professionals who handle private documents, and users who rely on text-to-speech.

**What makes it different:**
1. **The AI runs on your own machine.** Summaries come from an Ollama model running in our stack, not a third-party API. Your document does not go to an outside AI service. (The name ClosedAI is a joke on that: the opposite of "open" cloud AI.)
2. **Real encryption, not a checkbox.** Files are encrypted with AES-256-GCM, and the server never stores your key.
3. **One workflow.** Upload, extract, summarize, define, listen and save happen in one place instead of five tools.
4. **Your choice of models.** You pick the OCR model and the summarizer model.

**Why choose it:** it saves time, it is private by design, and it is accessible.

---

## C. Live Product Demonstration (8 min)

**Before you start:** the stack is already running (`docker compose up -d --build`), signed out, with demo files ready (see checklist below). Do not click through setup on stage.

### Scenario: "Maya's study day" (one task, start to finish)

| Min | Action | What to say | Features shown |
| --- | --- | --- | --- |
| 0:00 | Open the app and click **Login → Sign up**. Enter the emailed 6-digit code. | "New users verify their email, and passwords must be strong. Nothing is created until the code is confirmed." | Registration, email verification |
| 1:00 | Upload a photo of a whiteboard or printed notes. Pick the OCR model and click **Run OCR**. | "Maya photographs the board. ClosedAI reads it." | OCR, model choice |
| 2:00 | Show the **Text** output. Select a hard word, then click **Define**. | "She hits a word she does not know, so she defines it without leaving the page." | Define panel |
| 3:00 | Click **Summarize**. | "Forty lines become the key points. This runs on a local model." | Local LLM summary |
| 4:00 | Open **Settings (input gear)**, type a custom prompt such as "List the action items as bullets", and run it. | "She can ask for exactly what she needs." | Custom prompt |
| 5:00 | Click **Play**, then Pause and Resume, and drag the volume in Settings. | "She listens on the walk to class. It also works for users with low vision." | Text-to-speech |
| 5:45 | Switch the dropdown to **PDF** (with the PDF option on) and download it. | "She exports the result as a PDF to share." | PDF output |
| 6:15 | Open **Settings → Files**. Show the saved output, favorite it, then **Encrypt** it. | "It is saved to her account. For a private file she encrypts it, and the server stores only ciphertext." | Saved files, favorites, encryption |
| 7:15 | Open the **Recent** sidebar and reopen the earlier chat. | "Everything is in her history, and it follows her to any browser." | Persisted chats |
| 7:45 | One-line wrap-up. | "Photo to understanding in under two minutes, and it stayed private." | Integration |

**Say out loud during the demo:** the app is one connected system (browser UI, FastAPI server, Postgres, MongoDB, Ollama) and each step above talks to a different part of it.

**Backup plan:** record a screen capture of the full run (required by the instructor) and keep it ready to share. If Ollama is slow, summarize a short text so the demo fits in time, and pre-run the long one.

### Pre-demo checklist
- [ ] `docker compose up -d --build` finished and http://localhost:8000 loads.
- [ ] A summarizer model is pulled: `OLLAMA_PULL_MODEL=true` once, or `docker compose exec ollama ollama pull llama3.1:8b`.
- [ ] A demo account exists, and email codes are readable (`docker logs wi29-server` if no SMTP is set).
- [ ] Sample files ready: a clear photo of printed text, a scanned PDF, a short article for the summary.
- [ ] Browser zoom, volume and microphone tested; all notifications off.
- [ ] Each presenter has tested screen sharing.

---

## D. Technical Highlights (2 min)

**Stack and architecture**
- **Frontend:** React, TypeScript and Vite.
- **Backend:** Python, FastAPI and uvicorn.
- **Data:** Postgres for users, key records, file index and chats; MongoDB (GridFS) for file content.
- **AI:** RapidOCR for printed text (including scanned PDF pages), Ollama running Llama 3.1 and Qwen for summaries, a TrOCR/CRNN handwriting path in progress, and gTTS for speech.
- **Packaging:** one `docker compose up --build` runs everything.

**Clean architecture, enforced.** Dependencies point inward (domain → application → infrastructure/interface), and only `Container.py` builds concrete classes. `npm run check:architecture` fails the build if the frontend breaks the rule. Result: we swapped OCR engines and LLM models without touching the business rules.

**Security design**
- Passwords stored only as hashes; signup needs an emailed verification code with expiry, attempt limits and resend throttling.
- Per-file AES-256-GCM encryption. Each file's key is sealed under the user's X25519 public key, and the private key is wrapped by a symmetric key the server never stores.
- Key reset with three recovery cases (known key, master recovery code, identity proof).

**Interesting implementation decisions**
- One multipart `/api/ai/process` endpoint covers OCR, LLM or both, and a model router picks the engine from a model ID.
- Scanned PDFs are detected per page, and only pages without a text layer go through OCR.
- Custom prompts reuse the same summarization path, so one code path serves default and custom behavior.

**Challenges and how we solved them**
- *Merging many parallel branches:* conflicting frontends dropped features until we diffed the merged tree against the clean parents and repaired it.
- *Slow CPU-only LLM inference:* we run a local model and show clear progress status while it works.
- *Choosing local vs cloud AI:* privacy won, so we ran Ollama in the stack.

**Testing and reliability:** 200+ automated tests. Use cases run against in-memory fakes with no database, plus architecture and end-to-end tests. The server waits for the databases to come up and retries instead of crashing.

---

## E. Conclusion and Future Vision (1 min)

**What we accomplished:** a working end-to-end product. Photo or PDF in; text, summary, definitions and audio out; saved, searchable and optionally encrypted. Accounts with verification, per-user storage, a chat history, and a one-command deployment.

**Honest limitations:**
- Handwriting recognition (TrOCR, CRNN) is not yet selectable in the UI.
- CPU-only summaries take tens of seconds.
- Verification codes print to the server log unless SMTP is configured, SMS is a console stub, and password reset is not connected yet.
- The speech voice comes from gTTS, which needs internet access.

**Future vision:** reliable handwriting OCR, GPU or hosted-private inference for faster summaries, real SMS and email delivery, more languages, and mobile capture.

**Closing line:**
"Documents hold what people know, and too much of it is locked in images. ClosedAI unlocks it quickly, and keeps it yours."

---

## Q&A preparation (5 points)

Likely questions and short answers:

- **Why local AI instead of ChatGPT or similar?** Privacy: documents never leave the stack, and it works without a vendor account or per-use fees. The trade-off is speed on CPU.
- **How accurate is the OCR?** Strong on clean printed text; handwriting is the known weak spot and is the next model to ship.
- **Is the encryption real?** Yes: AES-256-GCM on stored bytes, with keys the server cannot read.
- **What if the AI model is not installed?** The app tells the user, and the model list shows what is available.
- **How is it tested?** 200+ tests, use-case tests with fakes, architecture checks and end-to-end tests.
- **What did *you* build?** Each presenter should prepare two sentences on their own part and be able to point to the file or feature.

## Rubric self-check

| Criterion | Points | Where we address it |
| --- | --- | --- |
| Problem and Motivation | 10 | Section A: Maya's scenario, target users, needs |
| Storytelling and Product Value | 15 | Hook, scenario thread through the demo, closing line |
| Functionality and Live Demo | 35 | Section C: one end-to-end workflow, 8 minutes |
| Technical Depth | 15 | Section D |
| Presentation Quality | 10 | Timed sections, rehearsal, backup video |
| Team Participation | 10 | Speaker table: everyone speaks and demos |
| Q&A | 5 | Prepared answers above |
