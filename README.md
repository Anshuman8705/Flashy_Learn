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
| `GEMINI_MODEL` | Defaults to `gemini-2.5-flash`; choose a model supported by your Google project. |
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

The historical `try html/` files are retained as prototypes. The running application uses `templates/` and `static/inline-cards.js`.
