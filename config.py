"""Load deployment configuration without committed credentials."""
import os


def load_config(environ=None):
    env = os.environ if environ is None else environ
    secret = env.get('FLASK_SECRET_KEY', '').strip()
    if len(secret) < 32 or secret.lower() in {'your-secret-key-here', 'replace-with-a-random-secret-at-least-32-characters'}:
        raise RuntimeError('Set FLASK_SECRET_KEY to a private, randomly generated value of at least 32 characters.')
    database_url = env.get('DATABASE_URL', '').strip() or 'sqlite:///database.db'
    for prefix in ('postgres://', 'postgresql://'):
        if database_url.startswith(prefix):
            database_url = 'postgresql+psycopg://' + database_url[len(prefix):]
            break
    is_postgres = database_url.startswith('postgresql+psycopg://')
    if env.get('VERCEL') and not is_postgres:
        raise RuntimeError('Vercel requires DATABASE_URL pointing to hosted PostgreSQL.')
    engine_options = {}
    if is_postgres:
        from sqlalchemy.pool import NullPool
        engine_options = {'poolclass': NullPool, 'connect_args': {'connect_timeout': 10}}
    return {
        'SECRET_KEY': secret,
        'SQLALCHEMY_DATABASE_URI': database_url,
        'SQLALCHEMY_TRACK_MODIFICATIONS': False,
        'SQLALCHEMY_ENGINE_OPTIONS': engine_options,
        'GEMINI_API_KEY': env.get('GEMINI_API_KEY', '').strip(),
        'GEMINI_MODEL': env.get('GEMINI_MODEL', '').strip() or 'gemini-3.8-flash',
        'GEMINI_FALLBACK_MODEL': env.get('GEMINI_FALLBACK_MODEL', 'gemini-3.5-flash-lite').strip(),
        'SESSION_COOKIE_HTTPONLY': True,
        'SESSION_COOKIE_SAMESITE': 'Lax',
        'SESSION_COOKIE_SECURE': env.get('SESSION_COOKIE_SECURE', 'true').lower() == 'true',
    }
