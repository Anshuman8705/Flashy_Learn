"""Load deployment configuration without committed credentials."""
import os


def load_config(environ=None):
    env = os.environ if environ is None else environ
    secret = env.get('FLASK_SECRET_KEY', '').strip()
    if len(secret) < 32 or secret.lower() in {'your-secret-key-here', 'replace-with-a-random-secret-at-least-32-characters'}:
        raise RuntimeError('Set FLASK_SECRET_KEY to a private, randomly generated value of at least 32 characters.')
    return {
        'SECRET_KEY': secret,
        'SQLALCHEMY_DATABASE_URI': env.get('DATABASE_URL', 'sqlite:///database.db'),
        'SQLALCHEMY_TRACK_MODIFICATIONS': False,
        'GEMINI_API_KEY': env.get('GEMINI_API_KEY', '').strip(),
        'GEMINI_MODEL': env.get('GEMINI_MODEL', 'gemini-2.5-flash'),
        'SESSION_COOKIE_HTTPONLY': True,
        'SESSION_COOKIE_SAMESITE': 'Lax',
        'SESSION_COOKIE_SECURE': env.get('SESSION_COOKIE_SECURE', 'true').lower() == 'true',
    }
