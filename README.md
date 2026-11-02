# Flashy Learn

Collaborative hackathon prototype using Python, Flask, SQLAlchemy/SQLite and Gemini to generate topic-based study flashcards. The repository includes accounts, stored cards and study progress features; it is not a production-ready deployment.

## Credential configuration

A Google API key was previously committed. **Revoke/rotate that key in its owning Google account. Removing it from the latest code does not revoke it or remove it from Git history.** Never reuse it. No key-validity check has been performed.

Set these values through your host's environment settings (never commit them):

- `FLASK_SECRET_KEY`: a new private random value with at least 32 characters. Startup fails without it; changing it invalidates existing sessions.
- `GEMINI_API_KEY`: a newly issued provider key. Without it, generation returns HTTP 503.
- `GEMINI_MODEL`: a model available to your Google project. The existing `gemini-pro` default is retained for compatibility and must be checked before deploying.
- `SESSION_COOKIE_SECURE`: defaults to `true` for HTTPS. Set `false` only for local HTTP development.
- `DATABASE_URL`: optional, defaults to the existing SQLite database location.

`.env.example` lists variable names only; the app reads process environment variables and does not automatically load a `.env` file. Generate and store secrets privately using your host's secret manager or a password manager; do not paste them into issues or chat.

Run the isolated configuration checks with `python -m unittest test_config.py`. These checks do not contact Google or validate credentials. This security patch does not claim to repair all pre-existing application, template or database issues.
