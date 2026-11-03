from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from models import db, User, Flashcard, Score, TopicColor
from werkzeug.security import generate_password_hash, check_password_hash
import os
import secrets
from datetime import timedelta
from sqlalchemy import func
import json
from functools import wraps
from ai_generation import generate_with_fallback, GenerationUnavailable, GenerationConfigurationError
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).with_name(".env"))

def generate_ai_content(topic):
    key = app.config['GEMINI_API_KEY']
    if not key:
        raise ValueError('Set GEMINI_API_KEY in .env to enable AI generation.')
    return generate_with_fallback(
        key, app.config['GEMINI_MODEL'], app.config['GEMINI_FALLBACK_MODEL'],
        generate_flashcard_prompt(topic),
    )


def generate_flashcard_prompt(topic):
    return f"""Create 20 flashcards about {topic}. 
    Return ONLY a JSON array with each flashcard having a question and answer field.
    Format:
    [
        {{"question": "Question 1", "answer": "Answer 1"}},
        {{"question": "Question 2", "answer": "Answer 2"}},
        {{"question": "Question 3", "answer": "Answer 3"}}
    ]"""

from config import load_config

app = Flask(__name__, static_folder='public/static', static_url_path='/static')
app.config.update(load_config())
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)

# Initialize database
db.init_app(app)


@app.before_request
def ensure_learning_session():
    # A private browser session provides ownership without asking users to register.
    learning_endpoints = {
        'index', 'home', 'generate_flashcards', 'topichome', 'update_topic_color',
        'stream', 'save_stream_status', 'save_score', 'show_flashcard', 'streamall',
        'view_topic', 'newcard', 'savecard', 'profile', 'view_card', 'update_status',
        'delete_card', 'bookmarks', 'add_bookmark', 'remove_bookmark', 'update_bookmark',
        'classroomindex', 'classrooms.join', 'classrooms.detail', 'classrooms.import_cards',
    }
    if request.endpoint not in learning_endpoints or session.get('teacher_id'):
        return
    if session.get('user_id') and db.session.get(User, session['user_id']):
        return
    identifier = secrets.token_hex(16)
    learner = User(name='Learner ' + identifier[:6], email=identifier + '@guest.invalid',
                   password=generate_password_hash(secrets.token_urlsafe(32)))
    db.session.add(learner)
    db.session.commit()
    session['user_id'] = learner.id
    session['user_name'] = learner.name
    session['guest'] = True
    session.permanent = True


@app.route('/')
def index():
    if session.get('teacher_id'):
        return redirect(url_for('classrooms.dashboard'))
    return home()

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')

        if not email or not password:
            flash('Please fill in all fields', 'error')
            return redirect(url_for('login'))

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password, password):
            session.clear()
            session['user_id'] = user.id
            session['user_name'] = user.name
            session['user_email'] = user.email
            flash('Welcome back!', 'success')
            return redirect(url_for('home'))

        flash('Invalid email or password', 'error')
        return redirect(url_for('login'))

    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if not name or not email or not password or not confirm_password:
            flash('Please fill in all fields', 'error')
            return redirect(url_for('signup'))

        if password != confirm_password:
            flash('Passwords do not match', 'error')
            return redirect(url_for('signup'))

        if User.query.filter_by(email=email).first():
            flash('An account with this email already exists.', 'error')
            return redirect(url_for('signup'))

        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')

        new_user = User(name=name, email=email, password=hashed_password)
        db.session.add(new_user)
        db.session.commit()

        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('login'))

    return render_template('signup.html')

@app.route('/home')
def home():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    user = User.query.get(user_id)
    user.name = user.name.title()
    flashcards = Flashcard.query.filter_by(user_id=user_id).order_by(Flashcard.id.desc()).all()
    
    return render_template('home.html', user=user, flashcards=flashcards)


@app.route('/generate-flashcards', methods=['POST'])
def generate_flashcards():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'Expected a JSON object'}), 400
    topic = str(data.get('topic') or '').strip().title()
    
    if not topic:
        return jsonify({'error': 'Topic is required'}), 400

    if not app.config['GEMINI_API_KEY']:
        return jsonify({'error': 'AI generation is not configured. Set GEMINI_API_KEY on the server.'}), 503

    try:
        # Generate prompt and get response from Gemini
        response = generate_ai_content(topic)
        
        # Extract the text content
        content = response.text
        
        # Clean up the response
        content = content.replace('```json', '').replace('```', '').strip()
        
        # Parse JSON
        flashcards = json.loads(content)
        
        # Validate flashcard format
        if not isinstance(flashcards, list) or not flashcards or any(
            not isinstance(card, dict) or not isinstance(card.get('question'), str)
            or not card['question'].strip() or not isinstance(card.get('answer'), str)
            or not card['answer'].strip() for card in flashcards
        ):
            raise ValueError("Invalid response format")
            
        # Save flashcards to database
        for card in flashcards:
            new_card = Flashcard(
                user_id=session['user_id'],
                topic=topic,
                question=card['question'],
                answer=card['answer'],
                status='Not Rated'
            )
            db.session.add(new_card)
        
        db.session.commit()
        
        return jsonify({
            'message': 'Flashcards generated successfully',
            'topic': topic,
            'flashcards': flashcards
        })
        
    except GenerationUnavailable:
        db.session.rollback()
        return jsonify({'error': 'Gemini is busy or temporarily unavailable. Please try again shortly.'}), 503, {'Retry-After': '30'}
    except GenerationConfigurationError:
        db.session.rollback()
        return jsonify({'error': 'The AI service configuration needs attention. Please contact the site owner.'}), 503
    except Exception as e:
        app.logger.error('Flashcard generation failed: %s', type(e).__name__)
        db.session.rollback()
        return jsonify({
            'error': 'Failed to generate flashcards. Please try again.'
        }), 500
    
@app.route('/topichome')
def topichome():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    
    # Get topic stats and colors
    topic_stats = db.session.query(
        Flashcard.topic,
        func.count(Flashcard.id).label('count'),
        TopicColor.color
    ).filter_by(
        user_id=user_id
    ).outerjoin(
        TopicColor,
        db.and_(
            TopicColor.topic == Flashcard.topic,
            TopicColor.user_id == Flashcard.user_id
        )
    ).group_by(
        Flashcard.topic, TopicColor.color
    ).all()
    
    topics = [
        {
            'topic': topic, 
            'count': count,
            'color': color or '#FF6600'  # Default orange if no color set
        }
        for topic, count, color in topic_stats
    ]
    
    return render_template('topicshome.html', topics=topics, bookmark_count=Bookmark.query.filter_by(user_id=user_id).count())

@app.route('/update_topic_color', methods=['POST'])
def update_topic_color():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
        
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'Expected a JSON object'}), 400
    topic = data.get('topic')
    color = data.get('color')
    
    if not topic or not color:
        return jsonify({'error': 'Missing required data'}), 400
        
    topic_color = TopicColor.query.filter_by(
        user_id=session['user_id'],
        topic=topic
    ).first()
    
    if topic_color:
        topic_color.color = color
    else:
        topic_color = TopicColor(
            user_id=session['user_id'],
            topic=topic,
            color=color
        )
        db.session.add(topic_color)
    
    db.session.commit()
    return jsonify({'success': True})

@app.route('/stream/<topic>')
def stream(topic):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    flashcards = Flashcard.query.filter_by(
        user_id=session['user_id'],
        topic=topic
    ).all()
    
    if not flashcards:
        flash('No flashcards available for this topic', 'error')
        return redirect(url_for('topichome'))
    
    # Convert flashcards to JSON-serializable format
    flashcards_data = []
    for card in flashcards:
        flashcards_data.append({
            'id': card.id,
            'question': card.question,
            'answer': card.answer,
            'status': card.status
        })
    
    return render_template('stream.html', 
                         topic=topic,
                         flashcards=flashcards_data)

@app.route('/save_stream_status', methods=['POST'])
def save_stream_status():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
        
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'Expected a JSON object'}), 400
    card_id = data.get('card_id')
    status = data.get('status')
    
    if not card_id or not status:
        return jsonify({'error': 'Missing required data'}), 400
        
    flashcard = Flashcard.query.filter_by(
        id=card_id, 
        user_id=session['user_id']
    ).first_or_404()
    
    if status not in ['Excellent', 'Good', 'Not Good', 'Bad']:
        return jsonify({'error': 'Invalid status'}), 400
    flashcard.status = status
    db.session.commit()
    
    return jsonify({'success': True})

@app.route('/save_score', methods=['POST'])
def save_score():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
        
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'Expected a JSON object'}), 400
    topic = data.get('topic')
    score = data.get('score')
    
    if not topic or score is None:
        return jsonify({'error': 'Missing required data'}), 400
        
    if type(score) is not int or score < 0:
        return jsonify({'error': 'Score must be a nonnegative integer'}), 400

    new_score = Score(
        user_id=session['user_id'],
        topic=topic,
        score=score
    )
    
    db.session.add(new_score)
    db.session.commit()
    
    return jsonify({'success': True})

@app.route('/flashcard/<int:card_id>')
def show_flashcard(card_id):
    return view_card(card_id)


@app.route('/streamall')
def streamall():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get all flashcards for the user
    flashcards = Flashcard.query.filter_by(
        user_id=session['user_id']
    ).all()
    
    if not flashcards:
        flash('No flashcards available', 'error')
        return redirect(url_for('topichome'))
    
    # Convert flashcards to list and shuffle them
    import random
    flashcards = list(flashcards)
    random.shuffle(flashcards)
    
    # Convert flashcards to JSON-serializable format
    flashcards_data = []
    for card in flashcards:
        flashcards_data.append({
            'id': card.id,
            'question': card.question,
            'answer': card.answer,
            'status': card.status
        })
    
    return render_template('stream.html', 
                         flashcards=flashcards_data,
                         is_random=True) 

@app.route('/classroom')
@app.route('/classroomindex')
def classroomindex():
    from classrooms import hub
    return hub()


@app.route('/topic/<topic_name>')
def view_topic(topic_name):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    flashcards = Flashcard.query.filter_by(user_id=session['user_id'], topic=topic_name).all()

    # Calculate progress
    total_cards = len(flashcards)
    if total_cards > 0:
        excellent = sum(1 for card in flashcards if card.status == "Excellent")
        good = sum(1 for card in flashcards if card.status == "Good")
        progress_percentage = ((excellent * 2 + good) / (total_cards * 2)) * 100
    else:
        progress_percentage = 0

    return render_template('topic.html', topic=topic_name, flashcards=flashcards, progress_percentage=int(progress_percentage))

@app.route('/newcard')
def newcard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('new_card.html')

@app.route('/savecard', methods=['POST'])
def savecard():
    if 'user_id' not in session:
        flash("You must be logged in to create flashcards.", "error")
        return redirect(url_for('login'))

    question = request.form.get('question')
    answer = request.form.get('answer')
    topic = (request.form.get('topic') or '').strip().title()

    if not question or not answer or not topic:
        flash("All fields are required!", "error")
        return redirect(url_for('newcard'))

    try:
        new_flashcard = Flashcard(
            user_id=session['user_id'],
            question=question.strip(),
            answer=answer.strip(),
            topic=topic.strip()
        )
        db.session.add(new_flashcard)
        db.session.commit()
        flash("Flashcard saved successfully!", "success")
        return redirect(url_for('home'))
    except Exception as e:
        db.session.rollback()
        flash(f"Error saving flashcard: {e}", "error")
        return redirect(url_for('newcard'))

@app.route('/profile')
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    user = User.query.get(user_id)
    user.name = user.name.title()
    flashcards = Flashcard.query.filter_by(user_id=user_id).all()
    total_cards = len(flashcards)

    excellent_count = sum(1 for card in flashcards if getattr(card, 'status', None) == 'Excellent')
    good_count = sum(1 for card in flashcards if getattr(card, 'status', None) == 'Good')
    not_good_count = sum(1 for card in flashcards if getattr(card, 'status', None) == 'Not Good')
    bad_count = sum(1 for card in flashcards if getattr(card, 'status', None) == 'Bad')

    if total_cards > 0:
        excellent_percentage = round((excellent_count / total_cards) * 100, 2)
        good_percentage = round((good_count / total_cards) * 100, 2)
        not_good_percentage = round((not_good_count / total_cards) * 100, 2)
        bad_percentage = round((bad_count / total_cards) * 100, 2)
    else:
        excellent_percentage = good_percentage = not_good_percentage = bad_percentage = 0

    return render_template(
        'profile.html',
        user=user,
        total_cards=total_cards,
        excellent_percentage=excellent_percentage,
        good_percentage=good_percentage,
        not_good_percentage=not_good_percentage,
        bad_percentage=bad_percentage
    )

@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully", "success")
    return redirect(url_for('home'))

@app.route('/view_card/<int:card_id>')
def view_card(card_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    flashcard = Flashcard.query.filter_by(id=card_id, user_id=session['user_id']).first_or_404()
    topic_color = TopicColor.query.filter_by(
        user_id=session['user_id'],
        topic=flashcard.topic
    ).first()
    
    return render_template('card.html', 
                         flashcard=flashcard, 
                         bookmarked=Bookmark.query.filter_by(user_id=session['user_id'], flashcard_id=card_id).first() is not None,
                         card_color=topic_color.color if topic_color else '#FF6600')


@app.route('/update_status/<int:card_id>', methods=['POST'])
def update_status(card_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401

    status = request.form.get('status')
    if status not in ['Excellent', 'Good', 'Not Good', 'Bad']:
        return jsonify({'error': 'Invalid status'}), 400

    flashcard = Flashcard.query.filter_by(id=card_id, user_id=session['user_id']).first_or_404()
    if status not in ['Excellent', 'Good', 'Not Good', 'Bad']:
        return jsonify({'error': 'Invalid status'}), 400
    flashcard.status = status
    db.session.commit()

    return jsonify({'success': True})

@app.route('/aboutus')
def aboutus():
    return render_template('aboutus.html') 

@app.route('/delete_card/<int:card_id>', methods=['DELETE'])
def delete_card(card_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401

    flashcard = Flashcard.query.filter_by(id=card_id, user_id=session['user_id']).first_or_404()
    
    try:
        Bookmark.query.filter_by(flashcard_id=card_id).delete()
        db.session.delete(flashcard)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
    
# Add this to models.py
class Bookmark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    flashcard_id = db.Column(db.Integer, db.ForeignKey('flashcard.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    # Relationships
    user = db.relationship('User', backref=db.backref('bookmarks', lazy=True))
    flashcard = db.relationship('Flashcard', backref=db.backref('bookmarks', lazy=True))

# Add these routes to your main app.py
@app.route('/bookmarks')
def bookmarks():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    bookmarked_cards = db.session.query(Flashcard).join(Bookmark).filter(
        Bookmark.user_id == session['user_id']
    ).all()
    
    return render_template('bookmark.html', flashcards=bookmarked_cards)

@app.route('/add_bookmark/<int:card_id>', methods=['POST'])
def add_bookmark(card_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    # Check if flashcard exists and belongs to user
    flashcard = Flashcard.query.filter_by(
        id=card_id, 
        user_id=session['user_id']
    ).first_or_404()
    
    # Check if already bookmarked
    existing_bookmark = Bookmark.query.filter_by(
        user_id=session['user_id'],
        flashcard_id=card_id
    ).first()
    
    if existing_bookmark:
        return jsonify({'error': 'Already bookmarked'}), 400
    
    try:
        bookmark = Bookmark(
            user_id=session['user_id'],
            flashcard_id=card_id
        )
        db.session.add(bookmark)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Bookmark added successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@app.route('/remove_bookmark/<int:card_id>', methods=['DELETE'])
def remove_bookmark(card_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    bookmark = Bookmark.query.filter_by(
        user_id=session['user_id'],
        flashcard_id=card_id
    ).first_or_404()
    
    try:
        db.session.delete(bookmark)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Bookmark removed successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
@app.route('/update_bookmark/<int:card_id>', methods=['POST'])
def update_bookmark(card_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    Flashcard.query.filter_by(id=card_id, user_id=session['user_id']).first_or_404()
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or type(data.get('bookmarked')) is not bool:
        return jsonify({'error': 'A boolean bookmarked value is required'}), 400
    bookmark = Bookmark.query.filter_by(user_id=session['user_id'], flashcard_id=card_id).first()
    if data['bookmarked'] and not bookmark:
        db.session.add(Bookmark(user_id=session['user_id'], flashcard_id=card_id))
    elif not data['bookmarked'] and bookmark:
        db.session.delete(bookmark)
    db.session.commit()
    return jsonify({'success': True, 'bookmarked': data['bookmarked']})

@app.route('/delete-topic', methods=['POST'])
def delete_topic():
    if not session.get('user_id'):
        return jsonify({'error': 'Your learning session has expired. Refresh the page.'}), 401
    token = request.headers.get('X-CSRF-Token', '')
    expected = session.get('classroom_csrf', '')
    if not expected or not secrets.compare_digest(token, expected):
        return jsonify({'error': 'Your form expired. Refresh the page and try again.'}), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('topic'), str) or not data['topic'].strip():
        return jsonify({'error': 'Choose a saved topic to delete.'}), 400
    if data.get('confirmed') is not True:
        return jsonify({'error': 'Confirm the topic deletion first.'}), 400
    topic = data['topic']
    user_id = session['user_id']
    from classrooms import ClassroomImport
    try:
        card_ids = [card.id for card in Flashcard.query.filter_by(user_id=user_id, topic=topic).all()]
        if not card_ids:
            return jsonify({'error': 'This topic no longer exists. Refresh the page.'}), 404
        Bookmark.query.filter(Bookmark.flashcard_id.in_(card_ids), Bookmark.user_id == user_id).delete(synchronize_session=False)
        ClassroomImport.query.filter(ClassroomImport.flashcard_id.in_(card_ids), ClassroomImport.user_id == user_id).delete(synchronize_session=False)
        Flashcard.query.filter_by(user_id=user_id, topic=topic).delete(synchronize_session=False)
        TopicColor.query.filter_by(user_id=user_id, topic=topic).delete(synchronize_session=False)
        Score.query.filter_by(user_id=user_id, topic=topic).delete(synchronize_session=False)
        db.session.commit()
        return jsonify({'success': True, 'topic': topic, 'deleted_count': len(card_ids)})
    except Exception:
        db.session.rollback()
        app.logger.exception('Topic deletion failed')
        return jsonify({'error': 'Could not delete the topic. Please try again.'}), 500


from classrooms import bp as classrooms_blueprint
app.register_blueprint(classrooms_blueprint)

@app.cli.command('init-db')
def init_db_command():
    """Create missing tables; serialize concurrent PostgreSQL builds."""
    from sqlalchemy import text
    with db.engine.begin() as connection:
        if connection.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(71483920)'))
        db.metadata.create_all(bind=connection)
    print('Database tables ready.')


@app.get('/health')
def health():
    return jsonify({'status': 'ok'})


# Local SQLite remains zero-setup; hosted databases are initialized explicitly.
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite:'):
    with app.app_context():
        db.create_all()

if __name__ == '__main__':
    from waitress import serve
    serve(app, host='127.0.0.1', port=int(os.getenv('PORT', '5000')))
