# Rayno Learn

A NEET preparation platform: Telegram bot + Mini App, student dashboard, timed test series,
analytics, streaks/leaderboards/achievements, an automated PDF → MCQ review pipeline, and a
completely separate role-protected admin portal.

Built for a Render deployment (FastAPI + PostgreSQL + React/Vite).

---

## What works today

| Area | Status |
| --- | --- |
| Telegram bot (webhook) with Mini App button, admin commands, PDF intake | ✅ |
| Telegram private-channel document storage (optional, graceful fallback) | ✅ |
| Telegram Mini App auth (HMAC initData validation) | ✅ |
| Student dashboard: goal, streak, subject progress, weak chapters, activity trend | ✅ |
| Practice engine: filters, custom sets, mark/clear, autosave, server scoring, explanations | ✅ |
| Test series: server-enforced timer, attempt limits, negative marking, immutable snapshots | ✅ |
| Analytics: accuracy, subject/chapter breakdown, time, recommendations, insufficient-data states | ✅ |
| Difficulty ratings (one active rating per student/question) + admin insight view | ✅ |
| Leaderboards (daily/weekly/monthly/all-time, practice vs verified test scores), privacy opt-in | ✅ |
| Streaks, daily goals, points caps, achievements | ✅ |
| Plans/entitlements enforced server-side, manual grants, coupons-ready schema | ✅ |
| Separate admin app: questions, review queue, sources, imports, tests, plans, users, audit | ✅ |
| PDF pipeline: pypdf extraction, heuristic MCQ parsing, SHA-256 dedupe, provenance, review queue | ✅ |
| AI Studio (provider-independent OpenAI-compatible / Gemini adapter) | ✅ when keys configured |
| Student community MCQ submissions with moderation | ✅ |
| Tests (pytest + TestClient) for leakage, scoring, review, entitlements, attempt limits | ✅ |

### Content automation

* **Dataset import**: `MMLU` (MIT, Hugging Face) science and medical items are pulled through the
  public datasets server, mapped onto the syllabus by keyword, and stored with the dataset config,
  split, row index, licence and a stable fingerprint. Re-running never duplicates a question.
  Start it from Admin → Imports, `POST /api/v1/admin/ingest/mmlu`, or let the service top itself up
  at startup (`AUTO_INGEST_ENABLED`, `AUTO_INGEST_TARGET`).
* **PDF import from Telegram**: an admin sends a PDF to the bot, taps a subject, and extraction
  starts immediately. Answer keys are parsed when present; unclear parses and duplicates go to the
  review queue instead of being published silently.
* **Bot commands**: `/status` (rank, streak, accuracy, bank size), `/leaderboard` (weekly top 10),
  `/streak`, `/practice`, `/tests`, `/help`.

### Known limitations (documented, not hidden)

- **Scan-only PDFs**: pages with no text layer are flagged `needs_ocr` but OCR (Tesseract) is not
  bundled in this deployment. Add an OCR worker before importing scanned papers.
- **DOCX/HTML** uploads are rejected; convert to PDF first.
- **Payments** are not enabled. Plans and manual grants exist; a payment provider adapter
  (signature verification + idempotency) is the next phase.
- **Rate limiting** is in-process. Multi-instance deployments should move it to Redis.
- **Render free tier** services sleep after inactivity; the Telegram webhook wakes the service,
  so the first message after a sleep can take ~50s. Free PostgreSQL expires 30 days after creation.
- **Demo questions** (12 original items, clearly labelled `is_demo`) are seeded so the student flow
  can be exercised. Archive them from the admin portal before launch.
- No embeddings-based semantic dedupe yet; duplicate detection uses normalised text similarity,
  plus an exact fingerprint for imported rows.
- Imported MMLU items are US high-school/college science questions. They are genuine and
  licence-clean, but not every item maps onto the NEET syllabus — review the bank before launch and
  archive what does not fit (Admin → Question bank, filter by source).

---

## Repository layout

```
apps/
  api/app/
    main.py            FastAPI app, SPA hosting, startup hooks
    config.py          Environment-driven settings
    database.py        Engine/session, schema bootstrap
    models.py          SQLAlchemy models (users, questions, attempts, plans, ...)
    schemas.py         Pydantic request models
    security.py        PBKDF2 passwords, JWT, Telegram initData HMAC, rate limiter
    routes/            auth, student, practice, tests, analytics, admin, telegram
    services/          scoring, entitlements, streaks, leaderboard, analytics,
                       content pipeline, AI adapter, Telegram storage, attempts
    seed.py            Syllabus, plans, achievements, demo content, admin bootstrap
    static/            Built React bundle (committed for one-step deploys)
  bot/bot.py           aiogram dispatcher: student + admin commands, PDF intake
web/                   React + TypeScript + Vite + Tailwind (student app + admin portal)
tests/                 pytest suite (API + unit)
```

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env
# minimum for local use:
#   SECRET_KEY=dev-secret
#   DATABASE_URL=sqlite:///./rayno.db
#   ALLOW_DEV_LOGIN=true
#   ADMIN_EMAIL=admin@local
#   ADMIN_PASSWORD=YourStrongPassword

uvicorn apps.api.app.main:app --reload --port 8000
```

Open <http://localhost:8000/app> and use “Developer options” to sign in without Telegram.
Admin portal: <http://localhost:8000/admin>.

Frontend dev server (optional):

```bash
cd web && pnpm install && pnpm dev   # proxies /api to :8000
```

Rebuild committed assets after UI changes:

```bash
cd web && pnpm build     # writes to apps/api/app/static
```

Run the test suite:

```bash
pytest
```

## Telegram setup

1. **Bot**: create a bot with [@BotFather](https://t.me/BotFather), copy the token into
   `TELEGRAM_BOT_TOKEN`.
2. **Webhook**: set `PUBLIC_BASE_URL=https://<service>.onrender.com` and a random
   `TELEGRAM_WEBHOOK_SECRET`. On startup the app registers
   `https://<service>/api/v1/telegram/webhook/<secret>` automatically.
3. **Mini App**: in BotFather run `/newapp` (or `/setmenubutton`) and point it to
   `https://<service>/app`. The bot also shows an inline “Open Rayno Learn” button.
4. **Admins**: put numeric Telegram ids in `TELEGRAM_ADMIN_IDS`. The first id becomes the seeded
   admin's `telegram_id`. Admin commands: `/admin`, `/import_status`, `/storage_status`,
   `/review_queue`, `/question_stats`, `/failed_jobs`, `/system_status`.
5. **Storage channel (optional)**: create a private channel, add the bot as admin with “Post
   messages”, set `TELEGRAM_STORAGE_CHANNEL_ID` (e.g. `-1001234567890`). PDFs sent to the bot are
   stored there and only the file reference is kept in PostgreSQL.
6. **Import flow**: send a PDF to the bot → open Admin → Imports → *Process*, choose a
   permission-cleared source, subject and chapter. Extraction creates draft questions and review
   items with provenance; approve them in the review queue.

## Content rights

* New sources default to `pending` and **cannot be imported** until an admin records permission
  evidence and sets the status to `approved` or `licensed`.
* Every question keeps `source_id`, source title/page/number, import job, extraction method and
  reviewer trail.
* Restricted questions can be taken down without deleting audit history.

## Environment variables

See [`.env.example`](.env.example) for the full list. Critical ones:

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | JWT signing key (required in production) |
| `DATABASE_URL` | `postgresql://…` or `sqlite:///./rayno.db` |
| `PUBLIC_BASE_URL` | Public service URL, used to register the Telegram webhook |
| `TELEGRAM_BOT_TOKEN` | BotFather token |
| `TELEGRAM_WEBHOOK_SECRET` | Secret path segment for the webhook |
| `TELEGRAM_ADMIN_IDS` | Comma-separated numeric ids for admin commands |
| `TELEGRAM_STORAGE_CHANNEL_ID` | Private channel for original files |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Seeds the super admin on first boot |
| `AI_PROVIDER` / `AI_API_KEY` / `AI_MODEL` | Optional AI question generation |

## Deployment (Render)

Live: <https://rayno-learn.onrender.com>

* Student app: <https://rayno-learn.onrender.com/app> (also the bot's menu button)
* Admin portal: <https://rayno-learn.onrender.com/admin>
* Health check: <https://rayno-learn.onrender.com/healthz>

`render.yaml` documents the service configuration. The committed frontend bundle means the build
only needs Python; rebuild with `cd web && pnpm build` when the UI changes.

The schema is created and seeded automatically on first boot (idempotent), including the super
admin from `ADMIN_EMAIL`/`ADMIN_PASSWORD`. Telegram webhook registration happens on startup
whenever `PUBLIC_BASE_URL`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET` are set.

Operational notes:

* The free PostgreSQL instance (`rayno-learn-db`, oregon) expires 30 days after creation — upgrade
  before it is deleted, and take a backup first.
* Free web services sleep after inactivity; the Telegram webhook wakes the service, so the first
  request can take ~50 seconds.
* `TELEGRAM_STORAGE_CHANNEL_ID` is optional. Without it, files uploaded to the bot are fetched on
  demand through `getFile`, so the import flow still works.
* Rotate `SECRET_KEY` only with a planned re-login for every user (it invalidates issued tokens).

## Security notes

* Passwords use PBKDF2-SHA256 (210k iterations); no plaintext secrets are stored.
* Mini App identity is verified with the documented HMAC scheme and a 24h freshness window;
  `initDataUnsafe` is never trusted.
* Answer keys never appear in student attempt payloads before submission.
* All admin actions are written to `audit_logs` with actor, target and before/after summaries.
* Premium entitlements are checked on the server for every gated action.
