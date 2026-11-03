import os, sys, tempfile, json
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ['FLASK_SECRET_KEY'] = 'test-only-secret-not-for-deployment-123456789'
os.environ['SESSION_COOKIE_SECURE'] = 'false'
os.environ['GEMINI_API_KEY'] = 'test-only-key-never-sent-to-google'
testdir = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(testdir.name)/'test.db').replace('\\', '/')
import app as module
from app import app, db, User, Flashcard, Bookmark, Score
app.config['TESTING'] = True
c = app.test_client()

def check(response, status=200):
    assert response.status_code == status, (response.status_code, response.get_data(as_text=True)[:400])

for route in ['/', '/login', '/signup', '/aboutus', '/classroom', '/classroomindex']:
    check(c.get(route))
for route in ['/home','/profile','/topichome','/bookmarks','/newcard']:
    check(c.get(route))
check(c.get('/streamall'),302)
form = dict(name='Setup Test',email='setup@example.test',password='Test-password-123',confirm_password='Test-password-123')
check(c.post('/signup',data=form),302)
check(c.post('/signup',data=form),302)
check(c.post('/login',data=form),302)
check(c.post('/savecard',data={}),302)
topic = "Newton's Laws".title()
check(c.post('/savecard',data=dict(topic=topic,question="What's Newton's first law?",answer='Objects maintain motion.')),302)
with app.app_context():
    card_id = Flashcard.query.one().id
for route in ['/home','/profile','/topichome','/bookmarks','/newcard','/streamall',f'/topic/{topic}',f'/stream/{topic}',f'/view_card/{card_id}',f'/flashcard/{card_id}']:
    check(c.get(route))
check(c.post(f'/update_status/{card_id}',data={'status':'Good'}))
check(c.post('/save_stream_status',json={'card_id':card_id,'status':'Excellent'}))
check(c.post('/save_stream_status',json={'card_id':card_id,'status':'nonsense'}),400)
check(c.post('/update_topic_color',json={'topic':topic,'color':'#123456'}))
check(c.post('/save_score',json={'topic':'All Topics','score':2}))
check(c.post('/save_score',json={'topic':topic,'score':'bad'}),400)
check(c.post(f'/update_bookmark/{card_id}',json={'bookmarked':True}))
assert b'Newton' in c.get('/bookmarks').data
check(c.post(f'/update_bookmark/{card_id}',json={'bookmarked':False}))
check(c.post(f'/add_bookmark/{card_id}'))
check(c.delete(f'/remove_bookmark/{card_id}'))
check(c.post('/generate-flashcards',json={}),400)
check(c.post('/generate-flashcards',json=[]),400)
module.generate_ai_content = lambda topic: SimpleNamespace(text=json.dumps([dict(question='Question',answer='Answer')]))
check(c.post('/generate-flashcards',json={'topic':'Physics'}))
with app.app_context():
    assert Flashcard.query.count() == 2
    assert Score.query.one().score == 2
other = app.test_client()
otherform = dict(form,email='other@example.test')
check(other.post('/signup',data=otherform),302)
check(other.post('/login',data=otherform),302)
check(other.get(f'/flashcard/{card_id}'),404)
check(other.post(f'/update_bookmark/{card_id}',json={'bookmarked':True}),404)
check(c.post(f'/add_bookmark/{card_id}'))
check(c.delete(f'/delete_card/{card_id}'))
with app.app_context():
    assert Bookmark.query.count() == 0
    db.session.remove()
    db.engine.dispose()
check(c.get('/logout'),302)
print('PASS: public pages, authentication, duplicate signup, manual cards, topics, card views, ratings, stream scores, bookmarks, deletion, user isolation, mocked AI persistence, invalid input.')
testdir.cleanup()
