"""Classroom accounts, membership, and shared learning material."""
import re
import secrets
from functools import wraps

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from models import db, User, Flashcard

class Teacher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password = db.Column(db.Text, nullable=False)

class Classroom(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey('teacher.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False, default='')
    code = db.Column(db.String(8), nullable=False, unique=True)
    teacher = db.relationship(Teacher)

class Enrollment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    classroom_id = db.Column(db.Integer, db.ForeignKey('classroom.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    user = db.relationship(User)
    __table_args__ = (db.UniqueConstraint('classroom_id', 'user_id'),)

class ClassroomCard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    classroom_id = db.Column(db.Integer, db.ForeignKey('classroom.id'), nullable=False, index=True)
    topic = db.Column(db.String(100), nullable=False)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)

class ClassroomImport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    classroom_card_id = db.Column(db.Integer, db.ForeignKey('classroom_card.id'), nullable=False)
    flashcard_id = db.Column(db.Integer, nullable=False)
    __table_args__ = (db.UniqueConstraint('user_id', 'classroom_card_id'),)

bp = Blueprint('classrooms', __name__)

def csrf_token():
    if 'classroom_csrf' not in session:
        session['classroom_csrf'] = secrets.token_urlsafe(32)
    return session['classroom_csrf']

@bp.app_context_processor
def classroom_context():
    return {'classroom_csrf': csrf_token}

def payload():
    data = request.get_json(silent=True) if request.is_json else request.form
    return data if isinstance(data, dict) or hasattr(data, 'getlist') else {}

def field(data, name):
    value = data.get(name, '')
    return value.strip() if isinstance(value, str) else ''

def result(message, endpoint='classroomindex', status=200, **values):
    target = url_for(endpoint, **values)
    if request.is_json:
        return jsonify({'error' if status >= 400 else 'message': message, 'redirect': target}), status
    flash(message, 'error' if status >= 400 else 'success')
    return redirect(target)

@bp.before_request
def protect_classroom_forms():
    if request.method == 'POST':
        token = request.headers.get('X-CSRF-Token') or field(payload(), 'csrf_token')
        expected = session.get('classroom_csrf', '')
        if not expected or not secrets.compare_digest(token, expected):
            return result('Your form expired. Please try again.', status=400)

def teacher_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get('teacher_id') or not db.session.get(Teacher, session['teacher_id']):
            return result('Please log in as a teacher.', status=401)
        return view(*args, **kwargs)
    return wrapped

def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get('user_id') or not db.session.get(User, session['user_id']):
            return result('Open the learning page to start your session.', 'home', status=401)
        return view(*args, **kwargs)
    return wrapped

def owned_class(class_id):
    return Classroom.query.filter_by(id=class_id, teacher_id=session['teacher_id']).first_or_404()

@bp.route('/teacher/signup', methods=['POST'])
def signup():
    data = payload()
    name, email = field(data, 'name'), field(data, 'email').lower()
    password = data.get('password', '')
    if not name or len(name) > 100 or len(email) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        return result('Enter your name and a valid email address.', status=400)
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        return result('Use a password between 8 and 256 characters.', status=400)
    if password != data.get('confirm_password'):
        return result('Passwords do not match.', status=400)
    teacher = Teacher(name=name, email=email, password=generate_password_hash(password))
    db.session.add(teacher)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return result('A teacher account with this email already exists.', status=409)
    return result('Teacher account created. You can now log in.', status=201)

@bp.route('/teacher/login', methods=['POST'])
def login():
    data = payload()
    teacher = Teacher.query.filter_by(email=field(data, 'email').lower()).first()
    password = data.get('password', '')
    if not isinstance(password, str) or not teacher or not check_password_hash(teacher.password, password):
        return result('Invalid teacher email or password.', status=401)
    session.clear()
    session['teacher_id'] = teacher.id
    return result('Welcome back, ' + teacher.name + '!', 'classrooms.dashboard')

@bp.route('/teacher/logout', methods=['POST'])
def logout():
    session.clear()
    return result('You have logged out.')

@bp.route('/teacher/dashboard')
@teacher_required
def dashboard():
    teacher = db.session.get(Teacher, session['teacher_id'])
    classes = Classroom.query.filter_by(teacher_id=teacher.id).order_by(Classroom.id.desc()).all()
    return render_template('teacher_dashboard.html', teacher=teacher, classes=classes)

@bp.route('/teacher/classes', methods=['POST'])
@teacher_required
def create_class():
    data = payload()
    name, description = field(data, 'name'), field(data, 'description')
    if not name or len(name) > 100 or len(description) > 1000:
        return result('Enter a class name (up to 100 characters) and description (up to 1000).', 'classrooms.dashboard', status=400)
    for _ in range(5):
        code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))
        classroom = Classroom(teacher_id=session['teacher_id'], name=name, description=description, code=code)
        db.session.add(classroom)
        try:
            db.session.commit()
            return result('Class created. Share the code with your students.', 'classrooms.detail', status=201, class_id=classroom.id)
        except IntegrityError:
            db.session.rollback()
    return result('Could not create a unique class code. Please try again.', 'classrooms.dashboard', status=503)

@bp.route('/join-class', methods=['POST'])
@student_required
def join():
    code = field(payload(), 'class_code').upper()
    classroom = Classroom.query.filter_by(code=code).first() if re.fullmatch(r'[A-Z2-9]{8}', code) else None
    if not classroom:
        return result('Class code not found. Check the code with your teacher.', status=404)
    existing = Enrollment.query.filter_by(classroom_id=classroom.id, user_id=session['user_id']).first()
    if not existing:
        db.session.add(Enrollment(classroom_id=classroom.id, user_id=session['user_id']))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
    return result('You are enrolled in ' + classroom.name + '.', 'classrooms.detail', class_id=classroom.id)

@bp.route('/classrooms/<int:class_id>')
def detail(class_id):
    classroom = db.session.get(Classroom, class_id)
    if not classroom:
        abort(404)
    is_teacher = session.get('teacher_id') == classroom.teacher_id
    membership = Enrollment.query.filter_by(classroom_id=class_id, user_id=session.get('user_id')).first() if session.get('user_id') else None
    if not is_teacher and not membership:
        abort(404)
    cards = ClassroomCard.query.filter_by(classroom_id=class_id).order_by(ClassroomCard.id).all()
    members = Enrollment.query.filter_by(classroom_id=class_id).order_by(Enrollment.id).all() if is_teacher else []
    return render_template('classroom_detail.html', classroom=classroom, is_teacher=is_teacher, cards=cards, members=members)

@bp.route('/teacher/classes/<int:class_id>/cards', methods=['POST'])
@teacher_required
def add_card(class_id):
    owned_class(class_id)
    data = payload()
    topic, question, answer = (field(data, key) for key in ('topic', 'question', 'answer'))
    if not topic or len(topic) > 100 or not question or len(question) > 5000 or not answer or len(answer) > 10000:
        return result('Provide a topic, question and answer within the form limits.', 'classrooms.detail', status=400, class_id=class_id)
    db.session.add(ClassroomCard(classroom_id=class_id, topic=topic, question=question, answer=answer))
    db.session.commit()
    return result('Flashcard shared with your class.', 'classrooms.detail', status=201, class_id=class_id)

@bp.route('/classrooms/<int:class_id>/study', methods=['POST'])
@student_required
def import_cards(class_id):
    Enrollment.query.filter_by(classroom_id=class_id, user_id=session['user_id']).first_or_404()
    cards = ClassroomCard.query.filter_by(classroom_id=class_id).all()
    added = 0
    try:
        for card in cards:
            prior = ClassroomImport.query.filter_by(user_id=session['user_id'], classroom_card_id=card.id).first()
            personal = db.session.get(Flashcard, prior.flashcard_id) if prior else None
            if personal and personal.user_id == session['user_id'] and personal.question == card.question and personal.answer == card.answer:
                continue
            personal = Flashcard(user_id=session['user_id'], topic=card.topic, question=card.question, answer=card.answer)
            db.session.add(personal)
            db.session.flush()
            if prior:
                prior.flashcard_id = personal.id
            else:
                db.session.add(ClassroomImport(user_id=session['user_id'], classroom_card_id=card.id, flashcard_id=personal.id))
            added += 1
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return result('Cards are being added by another request. Please try again.', 'classrooms.detail', status=409, class_id=class_id)
    return result(f'{added} new card(s) added to your personal topics. Study them there to save your own ratings.', 'topichome')

def hub():
    teacher = db.session.get(Teacher, session['teacher_id']) if session.get('teacher_id') else None
    if teacher:
        return redirect(url_for('classrooms.dashboard'))
    student = db.session.get(User, session['user_id']) if session.get('user_id') else None
    classes = (Classroom.query.join(Enrollment).filter(Enrollment.user_id == student.id).order_by(Classroom.id.desc()).all() if student else [])
    return render_template('classroomindex.html', student=student, classes=classes)
