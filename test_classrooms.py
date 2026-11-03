r"""Run with .venv\Scripts\python.exe -m pytest test_classrooms.py -q."""
import os
os.environ['DATABASE_URL'] = os.environ.get('TEST_DATABASE_URL', 'sqlite:///:memory:')
os.environ['FLASK_SECRET_KEY'] = 'test-only-secret-not-for-deployment-123456789'
os.environ['SESSION_COOKIE_SECURE'] = 'false'
os.environ['GEMINI_API_KEY'] = 'test-only-key-never-sent-to-google'
import pytest
from app import app, db
from models import User, Flashcard
from classrooms import Teacher, Classroom, Enrollment, ClassroomCard, ClassroomImport
from werkzeug.security import generate_password_hash, check_password_hash

@pytest.fixture(autouse=True)
def isolated_database():
    app.config.update(TESTING=True)
    with app.app_context():
        assert db.engine.url.database in (None, '', ':memory:', 'flashylearn_test'), 'Tests require a disposable test database'
        db.drop_all()
        db.create_all()
    yield
    with app.app_context():
        db.session.remove()
        db.drop_all()

def post(client, path, data):
    client.get('/classroom', follow_redirects=True)
    with client.session_transaction() as session:
        token = session['classroom_csrf']
    return client.post(path, json=data, headers={'X-CSRF-Token':token})

def teacher(email='teacher@example.test'):
    client = app.test_client()
    credentials = {'name':'Teacher One','email':email,'password':'Classroom123!','confirm_password':'Classroom123!'}
    assert post(client,'/teacher/signup',credentials).status_code == 201
    assert post(client,'/teacher/login',credentials).status_code == 200
    return client

def student(email='student@example.test'):
    client = app.test_client()
    data = {'name':'Student One','email':email,'password':'Student123!','confirm_password':'Student123!'}
    assert client.post('/signup',data=data).status_code == 302
    assert client.post('/login',data=data).status_code == 302
    return client

def create_class(client):
    response = post(client,'/teacher/classes',{'name':"Newton's Physics",'description':'Learning together'})
    assert response.status_code == 201
    with app.app_context():
        row = Classroom.query.order_by(Classroom.id.desc()).first()
        return row.id, row.code

def test_teacher_signup_validation_and_hashing():
    client = app.test_client()
    base = {'name':'Ada','email':'Ada@Example.Test','password':'SafePassword123','confirm_password':'SafePassword123'}
    assert post(client,'/teacher/signup',base).status_code == 201
    with app.app_context():
        row = Teacher.query.one()
        assert row.email == 'ada@example.test'
        assert row.password != base['password']
        assert check_password_hash(row.password,base['password'])
    assert post(client,'/teacher/signup',dict(base,email='ada@example.test')).status_code == 409
    for data in [dict(base,email='bad'),dict(base,name=' '),dict(base,password='short'),dict(base,confirm_password='different'),dict(base,password=123),dict(base,name='x'*101)]:
        assert post(client,'/teacher/signup',data).status_code == 400

def test_login_logout_and_role_switch():
    client = teacher()
    assert post(client,'/teacher/login',{'email':'teacher@example.test','password':'wrong'}).status_code == 401
    assert client.get('/teacher/dashboard').status_code == 200
    assert post(client,'/teacher/logout',{}).status_code == 200
    assert client.get('/teacher/dashboard').status_code == 302
    student_client = student()
    assert post(student_client,'/teacher/login',{'email':'teacher@example.test','password':'Classroom123!'}).status_code == 200
    with student_client.session_transaction() as session:
        assert 'teacher_id' in session and 'user_id' not in session
    student_client.post('/login',data={'email':'student@example.test','password':'Student123!'})
    with student_client.session_transaction() as session:
        assert 'user_id' in session and 'teacher_id' not in session

def test_create_classes_and_unique_codes():
    client = teacher()
    first, code = create_class(client)
    second, code2 = create_class(client)
    assert first != second and code != code2 and len(code) == 8
    page = client.get('/teacher/dashboard').text
    assert code in page and code2 in page
    assert post(client,'/teacher/classes',{'name':' '}).status_code == 400
    assert post(client,'/teacher/classes',{'name':'x'*101}).status_code == 400

def test_code_collision_retries(monkeypatch):
    client = teacher()
    monkeypatch.setattr('classrooms.secrets.choice',lambda alphabet:'A')
    _, code = create_class(client)
    assert code == 'AAAAAAAA'
    sequence = iter('AAAAAAAABBBBBBBB')
    monkeypatch.setattr('classrooms.secrets.choice',lambda alphabet: next(sequence))
    _, second = create_class(client)
    assert second == 'BBBBBBBB'

def test_join_case_normalization_and_idempotency():
    owner = teacher()
    class_id, code = create_class(owner)
    pupil = student()
    assert post(pupil,'/join-class',{'class_code':' '+code.lower()+' '}).status_code == 200
    assert post(pupil,'/join-class',{'class_code':code}).status_code == 200
    with app.app_context():
        assert Enrollment.query.count() == 1
    assert 'Newton' in pupil.get('/classroom').text
    assert 'Student One' in owner.get(f'/classrooms/{class_id}').text
    student_page = pupil.get(f'/classrooms/{class_id}').text
    assert 'Share a flashcard' not in student_page
    assert 'student@example.test' not in student_page
    assert code not in student_page

@pytest.mark.parametrize('value',['','BADCODE','ZZZZZZZZ',None,123,'<script>'])
def test_invalid_codes(value):
    pupil = student()
    assert post(pupil,'/join-class',{'class_code':value}).status_code == 404
    with app.app_context():
        assert Enrollment.query.count() == 0

def test_unauthorized_access_and_cross_class_isolation():
    owner = teacher()
    class_id, code = create_class(owner)
    stranger = teacher('stranger@example.test')
    pupil = student()
    guest = app.test_client()
    card = {'topic':'Physics','question':'Force?','answer':'Mass times acceleration'}
    for client in (stranger,pupil,guest):
        assert client.get(f'/classrooms/{class_id}').status_code == 404
    assert post(stranger,f'/teacher/classes/{class_id}/cards',card).status_code == 404
    for client in (pupil,guest):
        assert post(client,'/teacher/classes',{'name':'Denied'}).status_code == 401
        assert post(client,f'/teacher/classes/{class_id}/cards',card).status_code == 401
    assert post(pupil,f'/classrooms/{class_id}/study',{}).status_code == 404
    assert post(guest,'/join-class',{'class_code':code}).status_code == 200
    assert post(owner,'/join-class',{'class_code':code}).status_code == 401

def test_shared_cards_import_and_personal_progress():
    owner = teacher()
    class_id, code = create_class(owner)
    pupil = student()
    post(pupil,'/join-class',{'class_code':code})
    card = {'topic':'Physics','question':"What's inertia?",'answer':'Resistance to a change in motion.'}
    assert post(owner,f'/teacher/classes/{class_id}/cards',card).status_code == 201
    assert 'Resistance to a change in motion.' in pupil.get(f'/classrooms/{class_id}').text
    assert post(pupil,f'/classrooms/{class_id}/study',{}).status_code == 200
    assert post(pupil,f'/classrooms/{class_id}/study',{}).status_code == 200
    with app.app_context():
        personal = Flashcard.query.one()
        card_id = personal.id
        assert personal.question == card['question']
        assert ClassroomImport.query.count() == 1
    assert pupil.post(f'/update_status/{card_id}',data={'status':'Excellent'}).status_code == 200
    assert pupil.get('/stream/Physics').status_code == 200
    second = student('second@example.test')
    post(second,'/join-class',{'class_code':code})
    post(second,f'/classrooms/{class_id}/study',{})
    with app.app_context():
        statuses = [row.status for row in Flashcard.query.order_by(Flashcard.id)]
        assert statuses == ['Excellent','Not Rated']
        assert ClassroomCard.query.count() == 1
    assert pupil.delete(f'/delete_card/{card_id}').status_code == 200
    assert post(pupil,f'/classrooms/{class_id}/study',{}).status_code == 200
    with app.app_context():
        assert Flashcard.query.count() == 2

def test_empty_class_and_bad_card_payloads():
    owner = teacher()
    class_id, code = create_class(owner)
    pupil = student()
    post(pupil,'/join-class',{'class_code':code})
    assert 'No flashcards shared yet.' in pupil.get(f'/classrooms/{class_id}').text
    assert post(pupil,f'/classrooms/{class_id}/study',{}).status_code == 200
    for data in ({},[],{'topic':'x','question':123,'answer':'x'}):
        assert post(owner,f'/teacher/classes/{class_id}/cards',data).status_code == 400

def test_csrf_protection():
    owner = teacher()
    assert owner.post('/teacher/classes',json={'name':'forged'}).status_code == 400
    assert owner.post('/teacher/logout',json={},headers={'X-CSRF-Token':'wrong'}).status_code == 400
    with app.app_context():
        assert Classroom.query.count() == 0

def test_html_forms_redirect_and_escape_user_content():
    owner = teacher()
    owner.get('/teacher/dashboard')
    with owner.session_transaction() as session:
        token = session['classroom_csrf']
    response = owner.post('/teacher/classes',data={'name':'<script>alert(1)</script>','csrf_token':token},follow_redirects=True)
    assert response.status_code == 200
    assert '&lt;script&gt;' in response.text and '<script>alert(1)</script>' not in response.text
    with app.app_context():
        db.session.remove()
        assert Classroom.query.count() == 1

def test_guest_generation_without_login_and_browser_isolation(monkeypatch):
    import app as module
    from types import SimpleNamespace
    import json
    first, second = app.test_client(), app.test_client()
    response = first.get('/')
    assert response.status_code == 200
    assert 'What do you want to learn?' in response.text
    assert 'No signup needed.' in response.text
    with first.session_transaction() as session:
        first_id = session['user_id']
        assert session['guest'] is True
    monkeypatch.setattr(module,'generate_ai_content',lambda topic: SimpleNamespace(text=json.dumps([{'question':'What is gravity?','answer':'Attraction between masses.'}])))
    response = first.post('/generate-flashcards',json={'topic':'Physics'})
    assert response.status_code == 200
    with app.app_context():
        card = Flashcard.query.one()
        card_id = card.id
        assert card.user_id == first_id
    assert 'What is gravity?' in first.get('/').text
    assert 'What is gravity?' not in second.get('/').text
    assert second.get(f'/view_card/{card_id}').status_code == 404
    assert first.post(f'/update_bookmark/{card_id}',json={'bookmarked':True}).status_code == 200
    assert 'What is gravity?' in first.get('/bookmarks').text
    with first.session_transaction() as session:
        assert session['user_id'] == first_id
    assert 'Log Out' not in first.get('/profile').text


def test_first_request_can_generate_cards_without_login(monkeypatch):
    import app as module
    from types import SimpleNamespace
    monkeypatch.setattr(module,'generate_ai_content',lambda topic: SimpleNamespace(text='[{"question":"Q","answer":"A"}]'))
    client=app.test_client()
    assert client.post('/generate-flashcards',json={'topic':'Test'}).status_code == 200
    assert client.get('/stream/Test').status_code == 200


def test_vercel_assets_and_health():
    client = app.test_client()
    assert client.get('/health').json == {'status': 'ok'}
    assert client.get('/static/inline-cards.js').status_code == 200
    with app.app_context():
        assert User.query.count() == 0


def test_schema_init_is_repeatable_and_topics_render():
    runner = app.test_cli_runner()
    assert runner.invoke(args=['init-db']).exit_code == 0
    assert runner.invoke(args=['init-db']).exit_code == 0
    client = app.test_client()
    client.get('/')
    with client.session_transaction() as session:
        user_id = session['user_id']
    with app.app_context():
        db.session.add(Flashcard(user_id=user_id, topic='Physics', question='Q', answer='A'))
        db.session.commit()
    assert client.get('/topichome').status_code == 200
