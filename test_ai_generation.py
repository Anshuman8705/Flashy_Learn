from types import SimpleNamespace
from unittest.mock import MagicMock
import httpx
import pytest
from google.genai import errors
import ai_generation as ai
from test_classrooms import isolated_database
from app import app
from models import db, Flashcard


def failure(code):
    return errors.APIError(code, {'error': {'code': code, 'message': 'test failure'}})


@pytest.fixture
def provider(monkeypatch):
    client = MagicMock()
    client.__enter__.return_value = client
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(ai.genai, 'Client', factory)
    sleep = MagicMock()
    monkeypatch.setattr(ai.time, 'sleep', sleep)
    return client.models.generate_content, factory, sleep


def run():
    return ai.generate_with_fallback('test-key', 'primary', 'fallback', 'prompt')


def test_primary_success_without_retry(provider):
    call, factory, sleep = provider
    call.return_value = SimpleNamespace(text='[]')
    assert run() is call.return_value
    assert call.call_count == 1
    sleep.assert_not_called()
    options = factory.call_args.kwargs['http_options']
    assert options.timeout == 20000
    assert options.retry_options.attempts == 1


@pytest.mark.parametrize('code', [408, 429, 500, 502, 503, 504])
def test_transient_retry_recovers(provider, code):
    call, _, sleep = provider
    response = SimpleNamespace(text='[]')
    call.side_effect = [failure(code), response]
    assert run() is response
    assert [c.kwargs['model'] for c in call.call_args_list] == ['primary', 'primary']
    sleep.assert_called_once_with(1)


def test_fallback_recovers_and_saves_once(provider, monkeypatch):
    call, _, _ = provider
    monkeypatch.setitem(app.config, 'GEMINI_MODEL', 'primary')
    monkeypatch.setitem(app.config, 'GEMINI_FALLBACK_MODEL', 'fallback')
    call.side_effect = [failure(503), failure(503), SimpleNamespace(text='[{"question":"What is light?","answer":"Electromagnetic radiation."}]')]
    client = app.test_client()
    result = client.post('/generate-flashcards', json={'topic': 'Physics'})
    assert result.status_code == 200
    assert [c.kwargs['model'] for c in call.call_args_list] == ['primary', 'primary', 'fallback']
    with app.app_context():
        assert Flashcard.query.count() == 1
    assert 'What is light?' in client.get('/').text


def test_all_models_busy_returns_clear_503_without_cards(provider):
    call, _, sleep = provider
    call.side_effect = failure(503)
    response = app.test_client().post('/generate-flashcards', json={'topic': 'Physics'})
    assert response.status_code == 503
    assert response.headers['Retry-After'] == '30'
    assert 'temporarily unavailable' in response.json['error']
    assert call.call_count == 4
    assert [c.args[0] for c in sleep.call_args_list] == [1, 2]
    with app.app_context():
        assert Flashcard.query.count() == 0


def test_missing_model_immediately_uses_fallback(provider):
    call, _, sleep = provider
    call.side_effect = [failure(404), SimpleNamespace(text='[]')]
    run()
    assert [c.kwargs['model'] for c in call.call_args_list] == ['primary', 'fallback']
    sleep.assert_not_called()


@pytest.mark.parametrize('code', [400, 401, 403])
def test_configuration_failure_does_not_retry(provider, code):
    call, _, sleep = provider
    call.side_effect = failure(code)
    response = app.test_client().post('/generate-flashcards', json={'topic': 'Physics'})
    assert response.status_code == 503
    assert 'configuration' in response.json['error']
    assert call.call_count == 1
    sleep.assert_not_called()


def test_transport_timeout_can_fall_back(provider):
    call, _, _ = provider
    call.side_effect = [httpx.ReadTimeout('timeout'), httpx.ConnectError('offline'), SimpleNamespace(text='[]')]
    run()
    assert call.call_args.kwargs['model'] == 'fallback'


@pytest.mark.parametrize('fallback', ['', 'primary', 'models/primary'])
def test_empty_or_duplicate_fallback_does_not_multiply_requests(provider, fallback):
    call, _, _ = provider
    call.side_effect = failure(503)
    with pytest.raises(ai.GenerationUnavailable):
        ai.generate_with_fallback('key', 'primary', fallback, 'prompt')
    assert call.call_count == 2
