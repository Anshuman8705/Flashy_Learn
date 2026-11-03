import unittest
from config import load_config

class ConfigurationTests(unittest.TestCase):
    def test_missing_or_weak_secret_fails(self):
        for secret in ['', 'short', 'your-secret-key-here']:
            with self.assertRaises(RuntimeError):
                load_config({'FLASK_SECRET_KEY': secret})

    def test_secret_stays_private_and_missing_api_key_is_optional(self):
        config = load_config({'FLASK_SECRET_KEY': 'a-test-only-secret-with-at-least-32-characters'})
        self.assertEqual(config['GEMINI_API_KEY'], '')
        self.assertTrue(config['SESSION_COOKIE_SECURE'])
        self.assertTrue(config['SESSION_COOKIE_HTTPONLY'])

    def test_environment_overrides(self):
        config = load_config({'FLASK_SECRET_KEY': 'a-test-only-secret-with-at-least-32-characters',
                              'GEMINI_API_KEY': 'test-only-key', 'GEMINI_MODEL': 'configured-model',
                              'SESSION_COOKIE_SECURE': 'false'})
        self.assertEqual(config['GEMINI_API_KEY'], 'test-only-key')
        self.assertEqual(config['GEMINI_MODEL'], 'configured-model')
        self.assertFalse(config['SESSION_COOKIE_SECURE'])

    def test_vercel_requires_postgres(self):
        for url in ('', 'sqlite:///:memory:'):
            with self.assertRaises(RuntimeError):
                load_config({'FLASK_SECRET_KEY': 'x' * 40, 'VERCEL': '1', 'DATABASE_URL': url})

    def test_postgres_urls_use_psycopg(self):
        for prefix in ('postgres://', 'postgresql://', 'postgresql+psycopg://'):
            config = load_config({'FLASK_SECRET_KEY': 'x' * 40, 'VERCEL': '1',
                                  'DATABASE_URL': prefix + 'user:pass@localhost/test?sslmode=require'})
            self.assertEqual(config['SQLALCHEMY_DATABASE_URI'],
                             'postgresql+psycopg://user:pass@localhost/test?sslmode=require')
            self.assertEqual(config['SQLALCHEMY_ENGINE_OPTIONS']['connect_args']['connect_timeout'], 10)

if __name__ == '__main__':
    unittest.main()
