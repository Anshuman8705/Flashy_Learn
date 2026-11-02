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

if __name__ == '__main__':
    unittest.main()
