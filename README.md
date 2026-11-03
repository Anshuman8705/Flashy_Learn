# Flashy Learn

A Flask flashcard app powered by Google Gemini. Open the app, enter a topic, and generate cards without signing up.

## Features

- Generate 20 question-and-answer flashcards with Gemini.
- Flip every generated card directly on the home page, with previous/next and keyboard navigation.
- Restore all saved cards on refresh and choose a topic without leaving the page.
- Delete a saved topic after confirming its name and card count; removes its bookmarks and topic scores too.
- Save bookmarks, personal ratings, and study scores.
- Teacher accounts, class creation, eight-character join codes, student rosters, and shared flashcards.
- Learners join classes without an account and can copy shared cards into their own study topics.

Cards belong to a private browser session lasting up to 30 days of inactivity. Clearing cookies or switching browsers starts a separate session. Existing account login/signup routes remain available for older accounts. Teacher login is separate.

## Local setup

Python 3.11+ is recommended; this version was tested with Python 3.14.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Place the generated value in `FLASK_SECRET_KEY` in your private `.env`. Add a **new** `GEMINI_API_KEY` to enable AI generation. Without a Gemini key, manual cards and classrooms still work; generation returns a configuration error.

```powershell
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000/ or use `start.bat` after setup. On macOS/Linux use `.venv/bin/python` instead. SQLite tables are created automatically in `instance/database.db`. Existing tables and records are retained.

## Configuration

The app loads `.env` beside `app.py`; process environment variables take precedence.

| Variable | Purpose |
| --- | --- |
| `FLASK_SECRET_KEY` | Private random value of at least 32 characters; required at startup. Changing it invalidates sessions. |
| `GEMINI_API_KEY` | Your newly issued Google Gemini API key. |
| `GEMINI_MODEL` | Defaults to `gemini-3.8-flash`; choose a model supported by your Google project. |
| `SESSION_COOKIE_SECURE` | Defaults to `true` if unset. The example sets `false` for local HTTP only; use `true` with HTTPS. |
| `DATABASE_URL` | Optional SQLAlchemy database URI; defaults to `sqlite:///database.db`. |
| `PORT` | Local server port, default `5000`. |

A Google API key was previously committed to this repository. **Revoke/rotate that key in its owning Google account. Removing it from the latest code does not revoke it or remove it from Git history. Never reuse it.** No credentials, local databases, backups, or test accounts are included in this update.

The server binds to localhost. Sharing with students on other devices requires a separately configured network-accessible deployment. This remains a local prototype, not a production-hardened public service.

## Classroom workflow

1. Open Classroom, create a teacher account, and log in.
2. Create a class and share its join code.
3. Add flashcards and view the enrolled learners.
4. Learners open Classroom and enter the code, without registering.
5. Learners reveal answers or add the class cards to personal topics. Repeated imports skip existing copies; progress stays personal.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe test_project.py
.\.venv\Scripts\python.exe -m pip check
```

Automated checks use isolated databases and mock AI responses; they never call Google. They cover configuration, guest generation, teacher accounts, enrollment, access controls, shared-card imports, confirmed topic deletion, rollback, and the existing flashcard workflows. The separate smoke script is excluded from pytest collection to keep database lifecycles independent.

The historical `try html/` files are retained as prototypes. The running application uses `templates/` and `public/static/inline-cards.js`.


## Deploy to Vercel

The repository uses Vercel's native Flask support, Python 3.14, and `public/` static asset serving. No frontend build or WSGI adapter is needed.

1. Import `Anshuman8705/Flashy_Learn` in Vercel. Keep the repository root as the Root Directory and select the Flask framework if it is not detected. Keep the build command from `vercel.json`; leave Output Directory unset.
2. Connect a hosted PostgreSQL database (for example Neon through Vercel Marketplace). Set `DATABASE_URL` to the provider's pooled PostgreSQL connection string, retaining its SSL parameters. SQLite is rejected on Vercel because its filesystem cannot persist application data.
3. Add environment variables before deploying:
   - `FLASK_SECRET_KEY`: a private random value of at least 32 characters. Generate it with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it stable across deployments.
   - `GEMINI_API_KEY`: a newly issued Google Gemini API key.
   - `GEMINI_MODEL`: `gemini-3.8-flash` (optional default).
   - `SESSION_COOKIE_SECURE`: `true`.
4. Deploy. The build command runs `python -m flask --app app init-db` to create missing tables. It preserves existing data and uses a PostgreSQL transaction lock to serialize simultaneous initializations. Database credentials must be available during both build and runtime. Failed database initialization fails the build.
5. Check `/health`, generate a topic, refresh to verify persistence, then create a teacher account and test joining its class from a different browser session. Generation requires a working Gemini key and quota; automated tests mock that API.

Use separate databases and secrets for Preview and Production, since preview builds also initialize tables. Do not point local automated tests at a real database. A disposable PostgreSQL database named `flashylearn_test` can be tested with `TEST_DATABASE_URL` and `python -m pytest -q`.

Local SQLite data is **not automatically transferred** to the hosted database. `init-db` creates missing tables; it does not migrate existing table definitions. Use a fresh database for the first deployment. If upgrading an earlier PostgreSQL installation with a short password column, migrate that column to TEXT before use.

PostgreSQL connections use psycopg and no per-process connection pool; the provider's pooled URL handles serverless concurrency. Runtime imports do not perform PostgreSQL schema changes. `/health` checks that the app starts, without creating a learner or testing database/provider connectivity.

Deployment preparation does not provision a database or publish the app. See [Vercel Flask documentation](https://vercel.com/docs/frameworks/backend/flask).


### Generation retries and fallback

`GEMINI_MODEL` defaults to `gemini-3.8-flash`. `GEMINI_FALLBACK_MODEL` defaults to `gemini-3.5-flash-lite`, a [documented text/structured-output model](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite). Set the fallback variable to another model available to your Google project, or an empty value to disable fallback. Existing Vercel primary-model settings still take precedence; no new variable is required to enable the default fallback.

Generation makes at most two attempts per distinct model, with 20-second request timeouts and short backoffs (1 second on the primary, 2 on the fallback). SDK retries are disabled to avoid multiplying attempts. Transient HTTP errors (408, 429, 500, 502, 503, 504) and transport failures trigger retries; a missing model (404) immediately advances to the fallback. Credential and other non-transient request failures stop immediately. Cards are saved only after a successful, validated response, so retrying does not insert duplicate decks within a request.

When both models fail, the page displays a temporary-unavailability message and the endpoint returns 503 with Retry-After. Fallback shares the same Google API key and may still be affected by project quota or provider outages; it cannot guarantee availability. After deploying, verify one live generation and refresh persistence. Automated retry tests mock Google and incur no API usage.
