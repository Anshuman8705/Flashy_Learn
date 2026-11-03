import pytest
from test_classrooms import isolated_database
from app import app, db, Bookmark
from models import Flashcard, Score, TopicColor

def prepare():
    client=app.test_client()
    client.get('/')
    with client.session_transaction() as session:
        uid=session['user_id']
        token=session['classroom_csrf']
    with app.app_context():
        cards=[Flashcard(user_id=uid,topic=topic,question='Q',answer='A') for topic in ["Newton's Laws","Newton's Laws",'Keep']]
        db.session.add_all(cards)
        db.session.flush()
        db.session.add(Bookmark(user_id=uid,flashcard_id=cards[0].id))
        db.session.add(Score(user_id=uid,topic="Newton's Laws",score=2))
        db.session.add(TopicColor(user_id=uid,topic="Newton's Laws",color='#123456'))
        db.session.commit()
    return client,uid,token

def remove(client,token,body):
    return client.post('/delete-topic',json=body,headers={'X-CSRF-Token':token})

def test_delete_cleanup_isolation_and_refresh():
    client,uid,token=prepare()
    other,other_uid,_=prepare()
    response=remove(client,token,{'topic':"Newton's Laws",'confirmed':True})
    assert response.status_code==200 and response.json['deleted_count']==2
    with app.app_context():
        assert Flashcard.query.filter_by(user_id=uid).one().topic=='Keep'
        assert Flashcard.query.filter_by(user_id=other_uid).count()==3
        assert Bookmark.query.filter_by(user_id=uid).count()==0
        assert Score.query.filter_by(user_id=uid).count()==0
        assert TopicColor.query.filter_by(user_id=uid).count()==0
        assert Bookmark.query.filter_by(user_id=other_uid).count()==1
    assert 'Newton' not in client.get('/').text
    assert remove(client,token,{'topic':"Newton's Laws",'confirmed':True}).status_code==404
    assert remove(client,token,{'topic':'Keep','confirmed':True}).status_code==200
    with app.app_context():
        assert Flashcard.query.filter_by(user_id=uid).count()==0

@pytest.mark.parametrize('body',[{},[],{'topic':''},{'topic':'Keep'},{'topic':'Keep','confirmed':False},{'topic':123,'confirmed':True}])
def test_confirmation_and_validation(body):
    client,uid,token=prepare()
    assert remove(client,token,body).status_code==400
    with app.app_context():
        assert Flashcard.query.filter_by(user_id=uid).count()==3

def test_csrf_and_missing_session():
    client,uid,token=prepare()
    assert remove(client,'wrong',{'topic':'Keep','confirmed':True}).status_code==400
    assert app.test_client().post('/delete-topic',json={'topic':'Keep','confirmed':True}).status_code==401
    with app.app_context():
        assert Flashcard.query.filter_by(user_id=uid).count()==3

def test_rollback_on_database_error(monkeypatch):
    client,uid,token=prepare()
    def fail():
        raise RuntimeError('Simulated commit failure')
    monkeypatch.setattr(db.session,'commit',fail)
    assert remove(client,token,{'topic':"Newton's Laws",'confirmed':True}).status_code==500
    with app.app_context():
        assert Flashcard.query.filter_by(user_id=uid).count()==3
        assert Bookmark.query.filter_by(user_id=uid).count()==1
