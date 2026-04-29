from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_socketio import SocketIO, emit, join_room, leave_room
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

# ───────────────────────────────────────────
# ИНИЦИАЛИЗАЦИЯ
# ───────────────────────────────────────────

app = Flask(__name__)
app.config['SECRET_KEY'] = 'interesthub2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///edtech.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
socketio = SocketIO(app, cors_allowed_origins='*')

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Пожалуйста, войдите в систему.'
login_manager.login_message_category = 'info'


# ───────────────────────────────────────────
# МОДЕЛИ БАЗЫ ДАННЫХ
# ───────────────────────────────────────────

class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    submissions = db.relationship('Submission', backref='author', lazy=True)
    sent_messages = db.relationship('PrivateMessage', foreign_keys='PrivateMessage.sender_id', backref='sender',
                                    lazy=True)
    received_messages = db.relationship('PrivateMessage', foreign_keys='PrivateMessage.receiver_id', backref='receiver',
                                        lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Submission(db.Model):
    __tablename__ = 'submissions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Room(db.Model):
    __tablename__ = 'rooms'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    messages = db.relationship('RoomMessage', backref='room', lazy=True)


class RoomMessage(db.Model):
    __tablename__ = 'room_messages'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref='room_messages')


class PrivateMessage(db.Model):
    __tablename__ = 'private_messages'

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    body = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# ───────────────────────────────────────────
# FLASK-LOGIN
# ───────────────────────────────────────────

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ───────────────────────────────────────────
# РЕГИСТРАЦИЯ
# ───────────────────────────────────────────

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if not email or not password or not username:
            flash('Заполните все поля.', 'danger')
            return redirect(url_for('register'))

        if password != confirm:
            flash('Пароли не совпадают.', 'danger')
            return redirect(url_for('register'))

        if len(password) < 6:
            flash('Пароль должен быть не менее 6 символов.', 'danger')
            return redirect(url_for('register'))

        if User.query.filter_by(email=email).first():
            flash('Этот email уже зарегистрирован.', 'warning')
            return redirect(url_for('register'))

        if User.query.filter_by(username=username).first():
            flash('Это имя пользователя уже занято.', 'warning')
            return redirect(url_for('register'))

        user = User(email=email, username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        flash('Регистрация прошла успешно! Войдите.', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


# ───────────────────────────────────────────
# ВХОД / ВЫХОД
# ───────────────────────────────────────────

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):
            login_user(user)
            flash(f'Добро пожаловать, {user.username}!', 'success')
            return redirect(request.args.get('next') or url_for('index'))

        flash('Неверный email или пароль.', 'danger')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Вы вышли из системы.', 'info')
    return redirect(url_for('login'))


# ───────────────────────────────────────────
# ГЛАВНАЯ
# ───────────────────────────────────────────

@app.route('/', methods=['GET', 'POST'])
@login_required
def index():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        subject = request.form.get('subject', '').strip()
        message = request.form.get('message', '').strip()

        if not all([name, subject, message]):
            flash('Заполните все поля анкеты.', 'danger')
            return redirect(url_for('index'))

        submission = Submission(
            user_id=current_user.id,
            name=name, subject=subject, message=message
        )
        db.session.add(submission)
        db.session.commit()
        flash('Анкета успешно отправлена!', 'success')
        return redirect(url_for('index'))

    my_submissions = Submission.query.filter_by(
        user_id=current_user.id
    ).order_by(Submission.created_at.desc()).all()

    return render_template('index.html', submissions=my_submissions)


# ───────────────────────────────────────────
# ГРУППОВОЙ ЧАТ
# ───────────────────────────────────────────

@app.route('/chat')
@login_required
def chat():
    rooms = Room.query.order_by(Room.created_at.desc()).all()
    return render_template('chat.html', rooms=rooms)


@app.route('/chat/create', methods=['POST'])
@login_required
def create_room():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Введите название комнаты.', 'danger')
        return redirect(url_for('chat'))

    if Room.query.filter_by(name=name).first():
        flash('Комната с таким названием уже существует.', 'warning')
        return redirect(url_for('chat'))

    room = Room(name=name, created_by=current_user.id)
    db.session.add(room)
    db.session.commit()
    return redirect(url_for('chat_room', room_id=room.id))


@app.route('/chat/<int:room_id>')
@login_required
def chat_room(room_id):
    room = Room.query.get_or_404(room_id)
    messages = RoomMessage.query.filter_by(room_id=room_id) \
        .order_by(RoomMessage.created_at.asc()).all()
    return render_template('chat_room.html', room=room, messages=messages)


# ───────────────────────────────────────────
# ЛИЧНЫЕ СООБЩЕНИЯ
# ───────────────────────────────────────────

@app.route('/messages')
@login_required
def messages():
    users = User.query.filter(User.id != current_user.id).all()
    unread = PrivateMessage.query.filter_by(
        receiver_id=current_user.id, is_read=False
    ).count()
    return render_template('messages.html', users=users, unread=unread)


@app.route('/messages/<int:user_id>')
@login_required
def private_chat(user_id):
    other = User.query.get_or_404(user_id)

    PrivateMessage.query.filter_by(
        sender_id=user_id,
        receiver_id=current_user.id,
        is_read=False
    ).update({'is_read': True})
    db.session.commit()

    msgs = PrivateMessage.query.filter(
        db.or_(
            db.and_(PrivateMessage.sender_id == current_user.id,
                    PrivateMessage.receiver_id == user_id),
            db.and_(PrivateMessage.sender_id == user_id,
                    PrivateMessage.receiver_id == current_user.id)
        )
    ).order_by(PrivateMessage.created_at.asc()).all()

    return render_template('private_chat.html', other=other, msgs=msgs)


# ───────────────────────────────────────────
# SOCKET.IO — ГРУППОВОЙ ЧАТ
# ───────────────────────────────────────────

@socketio.on('join')
def on_join(data):
    room = data['room']
    join_room(room)
    emit('status', {'msg': f'{current_user.username} вошёл в комнату.'}, to=room)


@socketio.on('leave')
def on_leave(data):
    room = data['room']
    leave_room(room)
    emit('status', {'msg': f'{current_user.username} покинул комнату.'}, to=room)


@socketio.on('send_message')
def handle_message(data):
    room_id = data['room_id']
    body = data['body'].strip()
    if not body:
        return

    msg = RoomMessage(room_id=room_id, user_id=current_user.id, body=body)
    db.session.add(msg)
    db.session.commit()

    emit('new_message', {
        'username': current_user.username,
        'body': body,
        'time': msg.created_at.strftime('%H:%M'),
    }, to=str(room_id))


# ───────────────────────────────────────────
# SOCKET.IO — ЛИЧНЫЕ СООБЩЕНИЯ
# ───────────────────────────────────────────

@socketio.on('join_private')
def on_join_private(data):
    ids = sorted([current_user.id, data['other_id']])
    room = f'private_{ids[0]}_{ids[1]}'
    join_room(room)


@socketio.on('send_private')
def handle_private(data):
    receiver_id = data['receiver_id']
    body = data['body'].strip()
    if not body:
        return

    msg = PrivateMessage(sender_id=current_user.id, receiver_id=receiver_id, body=body)
    db.session.add(msg)
    db.session.commit()

    ids = sorted([current_user.id, receiver_id])
    room = f'private_{ids[0]}_{ids[1]}'

    emit('new_private_message', {
        'sender': current_user.username,
        'sender_id': current_user.id,
        'body': body,
        'time': msg.created_at.strftime('%H:%M')
    }, to=room)


# ───────────────────────────────────────────
# ЗАПУСК
# ───────────────────────────────────────────

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        print('✅ База данных SQLite инициализирована.')
    socketio.run(app, debug=True)
