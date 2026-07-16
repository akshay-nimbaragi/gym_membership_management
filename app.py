from flask import Flask, render_template, request, redirect, url_for, session, flash, get_flashed_messages, jsonify
import os
import uuid
import json
import urllib.request
import urllib.error
import hmac
import hashlib
import base64
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector
from dotenv import load_dotenv
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

load_dotenv()
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'change_me_12345')

MYSQL_HOST = os.environ.get('MYSQL_HOST', 'localhost')
MYSQL_PORT = int(os.environ.get('MYSQL_PORT', 3306))
MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
MYSQL_DATABASE = os.environ.get('MYSQL_DATABASE', 'gympro')

RAZORPAY_KEY_ID = os.environ.get('RAZORPAY_KEY_ID', 'rzp_test_your_key_id')
RAZORPAY_KEY_SECRET = os.environ.get('RAZORPAY_KEY_SECRET', 'rzp_test_your_secret')

EMAIL_ADDRESS = os.environ.get('EMAIL_ADDRESS', 'codingwithak6@gmail.com')
EMAIL_PASSWORD = os.environ.get('EMAIL_PASSWORD', 'change_me_email_password')

EMAIL_ADDRESS = os.environ.get('EMAIL_ADDRESS', 'codingwithak6@gmail.com')
EMAIL_PASSWORD = os.environ.get('EMAIL_PASSWORD', 'dkgxlpohloxecfkg')

class MySQLDB:
    def __init__(self, conn):
        self.conn = conn

    def cursor(self, *args, **kwargs):
        return self.conn.cursor(*args, **kwargs)

    def execute(self, query, params=None):
        cursor = self.conn.cursor(dictionary=True)
        cursor.execute(query, params or ())
        return cursor

    def commit(self):
        return self.conn.commit()

    def rollback(self):
        return self.conn.rollback()

    def close(self):
        return self.conn.close()


def get_db():
    conn = mysql.connector.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DATABASE,
        autocommit=False
    )
    return MySQLDB(conn)


def init_db():
    db = get_db()
    cursor = db.cursor()

    cursor.execute('''CREATE TABLE IF NOT EXISTS gyms (
        id INT AUTO_INCREMENT PRIMARY KEY,
        owner_id INT NOT NULL,
        name VARCHAR(255) NOT NULL,
        address TEXT,
        contact VARCHAR(255),
        description TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(200) NOT NULL,
        email VARCHAR(255) NOT NULL UNIQUE,
        phone VARCHAR(20),
        gender VARCHAR(20),
        password VARCHAR(255) NOT NULL,
        role VARCHAR(20) NOT NULL,
        gym_id INT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (gym_id) REFERENCES gyms(id) ON DELETE SET NULL
    ) ENGINE=InnoDB''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS plans (
        id INT AUTO_INCREMENT PRIMARY KEY,
        gym_id INT NOT NULL,
        name VARCHAR(255) NOT NULL,
        duration VARCHAR(100) NOT NULL,
        price DECIMAL(10,2) NOT NULL DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (gym_id) REFERENCES gyms(id) ON DELETE CASCADE
    ) ENGINE=InnoDB''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS coaches (
        id INT AUTO_INCREMENT PRIMARY KEY,
        gym_id INT NOT NULL,
        name VARCHAR(255) NOT NULL,
        specialization VARCHAR(255),
        experience VARCHAR(100),
        fee DECIMAL(10,2) NOT NULL DEFAULT 0,
        availability VARCHAR(255),
        bio TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (gym_id) REFERENCES gyms(id) ON DELETE CASCADE
    ) ENGINE=InnoDB''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS member_coach (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        coach_id INT NOT NULL,
        assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (coach_id) REFERENCES coaches(id) ON DELETE CASCADE
    ) ENGINE=InnoDB''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS members (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        gym_id INT NOT NULL,
        plan_id INT NOT NULL,
        coach_id INT NULL,
        status VARCHAR(50) NOT NULL DEFAULT 'pending',
        payment_status VARCHAR(50) NOT NULL DEFAULT 'pending',
        amount_paid DECIMAL(10,2) DEFAULT 0,
        order_id VARCHAR(255),
        payment_id VARCHAR(255),
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        start_date DATE,
        end_date DATE,
        registered_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (gym_id) REFERENCES gyms(id) ON DELETE CASCADE,
        FOREIGN KEY (plan_id) REFERENCES plans(id) ON DELETE CASCADE,
        FOREIGN KEY (coach_id) REFERENCES coaches(id) ON DELETE SET NULL
    ) ENGINE=InnoDB''')

    db.commit()
    cursor.close()
    db.close()


def create_razorpay_order(amount_paise, currency='INR', receipt=None):
    url = 'https://api.razorpay.com/v1/orders'
    payload = json.dumps({
        'amount': amount_paise,
        'currency': currency,
        'receipt': receipt or f'order_{uuid.uuid4().hex}',
        'payment_capture': 1
    }).encode('utf-8')
    auth_token = base64.b64encode(f'{RAZORPAY_KEY_ID}:{RAZORPAY_KEY_SECRET}'.encode('utf-8')).decode('utf-8')
    request_obj = urllib.request.Request(url, data=payload, headers={
        'Content-Type': 'application/json',
        'Authorization': f'Basic {auth_token}'
    })
    try:
        with urllib.request.urlopen(request_obj, timeout=30) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode('utf-8'))
        except Exception:
            return None


def verify_razorpay_signature(order_id, payment_id, signature):
    payload = f'{order_id}|{payment_id}'.encode('utf-8')
    expected = hmac.new(RAZORPAY_KEY_SECRET.encode('utf-8'), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def days_in_month(year, month):
    if month == 12:
        return 31
    return (datetime(year, month + 1, 1) - timedelta(days=1)).day


def add_months(source_date, months):
    month = source_date.month - 1 + months
    year = source_date.year + month // 12
    month = month % 12 + 1
    day = min(source_date.day, days_in_month(year, month))
    return datetime(year, month, day).date()


def parse_duration(duration):
    text = str(duration or '').strip().lower()
    if 'year' in text:
        return 12
    if 'quarter' in text:
        return 3
    if 'month' in text:
        return 1
    if 'week' in text:
        return 0
    try:
        return int(''.join(ch for ch in text if ch.isdigit()) or 1)
    except ValueError:
        return 1


def calculate_end_date(start_date, duration):
    months = parse_duration(duration)
    if months <= 0:
        return start_date + timedelta(days=7)
    return add_months(start_date, months)


def calculate_days_left(end_date):
    try:
        end = datetime.fromisoformat(end_date).date()
        return max((end - datetime.utcnow().date()).days, 0)
    except Exception:
        return 0


def send_email(to_email, subject, body):
    try:
        msg = MIMEMultipart()
        msg['From'] = EMAIL_ADDRESS
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))

        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
        server.sendmail(EMAIL_ADDRESS, to_email, msg.as_string())
        server.quit()
    except Exception:
        pass


@app.context_processor
def inject_flashes():
    return dict(get_flashed_messages=get_flashed_messages, session=session)


def get_notifications(user_id, role):
    db = get_db()
    notifications = []
    today = datetime.utcnow().date().isoformat()

    if role == 'member':
        membership = db.execute('SELECT m.*, p.name as plan_name FROM members m JOIN plans p ON m.plan_id = p.id WHERE m.user_id = %s ORDER BY m.end_date DESC LIMIT 1', (user_id,)).fetchone()
        pending = db.execute('SELECT COUNT(*) as count FROM members WHERE user_id = %s AND status = %s', (user_id, 'pending')).fetchone()['count']
        if pending:
            notifications.append('Your membership request is pending approval.')
        if membership:
            days_left = calculate_days_left(membership['end_date'])
            if membership['status'] == 'accepted' and days_left <= 7:
                notifications.append(f'Membership will expire in {days_left} day(s).')
            if membership['status'] == 'expired':
                notifications.append('Your membership has expired. Register again to continue access.')
    else:
        pending = db.execute('SELECT COUNT(*) as count FROM members WHERE status = %s', ('pending',)).fetchone()['count']
        if pending:
            notifications.append(f'There are {pending} pending member approvals.')
    db.close()
    return notifications


@app.route('/')
def home():
    if 'user_id' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('member_dashboard'))
    return redirect(url_for('login'))


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        phone = request.form['phone']
        gender = request.form['gender']
        password = generate_password_hash(request.form['password'])
        role = request.form['role']

        db = get_db()
        cursor = db.cursor()
        try:
            cursor.execute('INSERT INTO users (name, email, phone, gender, password, role) VALUES (%s, %s, %s, %s, %s, %s)',
                           (name, email, phone, gender, password, role))
            db.commit()
            flash('Account created successfully!', 'success')
            return redirect(url_for('login'))
        except mysql.connector.IntegrityError:
            flash('Email already exists!', 'error')
        finally:
            cursor.close()
            db.close()
    return render_template('signup.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        db = get_db()
        cursor = db.cursor(dictionary=True)
        cursor.execute('SELECT * FROM users WHERE email = %s', (email,))
        user = cursor.fetchone()
        cursor.close()
        db.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['name'] = user['name']
            session['email'] = user['email']
            return redirect(url_for('home'))
        flash('Invalid credentials!', 'error')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/admin/dashboard')
def admin_dashboard():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    gym = db.execute('SELECT * FROM gyms WHERE owner_id = %s', (session['user_id'],)).fetchone()
    if not gym:
        db.close()
        return redirect(url_for('register_gym'))

    total_members = db.execute('SELECT COUNT(*) as count FROM members WHERE gym_id = %s AND status = %s', (gym['id'], 'accepted')).fetchone()['count']
    pending_requests = db.execute('SELECT COUNT(*) as count FROM members WHERE gym_id = %s AND status = %s', (gym['id'], 'pending')).fetchone()['count']
    revenue = db.execute('''
        SELECT SUM(p.price + COALESCE(c.fee, 0)) as revenue
        FROM members m
        JOIN plans p ON m.plan_id = p.id
        LEFT JOIN coaches c ON m.coach_id = c.id
        WHERE m.gym_id = %s AND m.status = 'accepted' AND m.payment_status = 'paid'
    ''', (gym['id'],)).fetchone()['revenue'] or 0
    db.close()

    return render_template('admin_dashboard.html', gym=gym, total_members=total_members,
                           pending_requests=pending_requests, revenue=revenue)


@app.route('/admin/register_gym', methods=['GET', 'POST'])
def register_gym():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    if request.method == 'POST':
        name = request.form['name']
        address = request.form['address']
        contact = request.form['contact']
        description = request.form['description']

        db = get_db()
        cursor = db.cursor()
        cursor.execute('INSERT INTO gyms (owner_id, name, address, contact, description) VALUES (%s, %s, %s, %s, %s)',
                       (session['user_id'], name, address, contact, description))
        db.commit()
        cursor.close()
        db.close()

        flash('Gym registered successfully! You can now manage your gym from the dashboard.', 'success')
        return redirect(url_for('admin_dashboard'))

    return render_template('register_gym.html')


@app.route('/admin/edit_gym', methods=['GET', 'POST'])
def edit_gym():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute('SELECT * FROM gyms WHERE owner_id = %s', (session['user_id'],))
    gym = cursor.fetchone()
    if request.method == 'POST':
        name = request.form['name']
        address = request.form['address']
        contact = request.form['contact']
        description = request.form['description']

        cursor.execute('UPDATE gyms SET name = %s, address = %s, contact = %s, description = %s WHERE owner_id = %s',
                       (name, address, contact, description, session['user_id']))
        db.commit()
        cursor.close()
        db.close()

        flash('Gym updated successfully!', 'success')
        return redirect(url_for('admin_dashboard'))

    cursor.close()
    db.close()
    return render_template('edit_gym.html', gym=gym)


@app.route('/admin/plans')
def admin_plans():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute('SELECT id FROM gyms WHERE owner_id = %s', (session['user_id'],))
    gym = cursor.fetchone()
    plans = []
    if gym:
        cursor.execute('SELECT * FROM plans WHERE gym_id = %s', (gym['id'],))
        plans = cursor.fetchall()
    cursor.close()
    db.close()

    return render_template('admin_plans.html', plans=plans)


@app.route('/admin/add_plan', methods=['GET', 'POST'])
def add_plan():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    if request.method == 'POST':
        name = request.form['name']
        duration = request.form['duration']
        price = float(request.form['price'] or 0)

        db = get_db()
        cursor = db.cursor(dictionary=True)
        cursor.execute('SELECT id FROM gyms WHERE owner_id = %s', (session['user_id'],))
        gym = cursor.fetchone()
        if gym:
            cursor.execute('INSERT INTO plans (gym_id, name, duration, price) VALUES (%s, %s, %s, %s)',
                           (gym['id'], name, duration, price))
            db.commit()
        cursor.close()
        db.close()

        flash('Plan added successfully!', 'success')
        return redirect(url_for('admin_plans'))

    return render_template('add_plan.html')


@app.route('/admin/edit_plan/<int:plan_id>', methods=['GET', 'POST'])
def edit_plan(plan_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute('SELECT * FROM plans WHERE id = %s', (plan_id,))
    plan = cursor.fetchone()
    if request.method == 'POST':
        name = request.form['name']
        duration = request.form['duration']
        price = float(request.form['price'] or 0)

        cursor.execute('UPDATE plans SET name = %s, duration = %s, price = %s WHERE id = %s',
                       (name, duration, price, plan_id))
        db.commit()
        cursor.close()
        db.close()

        flash('Plan updated successfully!', 'success')
        return redirect(url_for('admin_plans'))

    cursor.close()
    db.close()
    return render_template('edit_plan.html', plan=plan)


@app.route('/admin/delete_plan/<int:plan_id>')
def delete_plan(plan_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor()
    cursor.execute('DELETE FROM plans WHERE id = %s', (plan_id,))
    db.commit()
    cursor.close()
    db.close()

    flash('Plan deleted successfully!', 'success')
    return redirect(url_for('admin_plans'))


@app.route('/admin/coaches')
def admin_coaches():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute('SELECT id FROM gyms WHERE owner_id = %s', (session['user_id'],))
    gym = cursor.fetchone()
    coaches = []
    if gym:
        cursor.execute('SELECT * FROM coaches WHERE gym_id = %s', (gym['id'],))
        coaches = cursor.fetchall()
    cursor.close()
    db.close()

    return render_template('admin_coaches.html', coaches=coaches)


@app.route('/admin/add_coach', methods=['GET', 'POST'])
def add_coach():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    if request.method == 'POST':
        name = request.form['name']
        specialization = request.form['specialization']
        experience = request.form['experience']
        fee = float(request.form['fee'] or 0)
        availability = request.form['availability']
        bio = request.form['bio']

        db = get_db()
        cursor = db.cursor(dictionary=True)
        cursor.execute('SELECT id FROM gyms WHERE owner_id = %s', (session['user_id'],))
        gym = cursor.fetchone()
        if gym:
            cursor.execute('INSERT INTO coaches (gym_id, name, specialization, experience, fee, availability, bio) VALUES (%s, %s, %s, %s, %s, %s, %s)',
                           (gym['id'], name, specialization, experience, fee, availability, bio))
            db.commit()
        cursor.close()
        db.close()

        flash('Coach added successfully!', 'success')
        return redirect(url_for('admin_coaches'))

    return render_template('add_coach.html')


@app.route('/admin/edit_coach/<int:coach_id>', methods=['GET', 'POST'])
def edit_coach(coach_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute('SELECT * FROM coaches WHERE id = %s', (coach_id,))
    coach = cursor.fetchone()
    if request.method == 'POST':
        name = request.form['name']
        specialization = request.form['specialization']
        experience = request.form['experience']
        fee = float(request.form['fee'] or 0)
        availability = request.form['availability']
        bio = request.form['bio']

        cursor.execute('UPDATE coaches SET name = %s, specialization = %s, experience = %s, fee = %s, availability = %s, bio = %s WHERE id = %s',
                       (name, specialization, experience, fee, availability, bio, coach_id))
        db.commit()
        cursor.close()
        db.close()

        flash('Coach updated successfully!', 'success')
        return redirect(url_for('admin_coaches'))

    cursor.close()
    db.close()
    return render_template('edit_coach.html', coach=coach)


@app.route('/admin/delete_coach/<int:coach_id>')
def delete_coach(coach_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor()
    cursor.execute('DELETE FROM coaches WHERE id = %s', (coach_id,))
    db.commit()
    cursor.close()
    db.close()

    flash('Coach deleted successfully!', 'success')
    return redirect(url_for('admin_coaches'))


@app.route('/admin/members')
def admin_members():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute('SELECT id FROM gyms WHERE owner_id = %s', (session['user_id'],))
    gym = cursor.fetchone()
    members = []
    if gym:
        query = '''
            SELECT m.id, u.name, u.email, u.phone, p.name AS plan_name, m.payment_status, m.status, g.name AS gym_name,
                   COALESCE(m.start_date, '') AS start_date, COALESCE(m.end_date, '') AS end_date
            FROM members m
            JOIN users u ON m.user_id = u.id
            JOIN plans p ON m.plan_id = p.id
            JOIN gyms g ON m.gym_id = g.id
            WHERE m.gym_id = %s
            ORDER BY m.registered_at DESC
        '''
        cursor.execute(query, (gym['id'],))
        members = cursor.fetchall()
    cursor.close()
    db.close()
    return render_template('admin_members.html', members=members)


@app.route('/admin/accept_member/<int:member_id>')
def accept_member(member_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute('SELECT m.user_id, m.plan_id, m.gym_id, u.email, u.name FROM members m JOIN users u ON m.user_id = u.id WHERE m.id = %s', (member_id,))
        member = cursor.fetchone()
        if member:
            today = datetime.utcnow().date()
            cursor.execute('SELECT duration FROM plans WHERE id = %s', (member['plan_id'],))
            plan = cursor.fetchone()
            end_date = calculate_end_date(today, plan['duration']) if plan else today
            cursor.execute('UPDATE members SET status = %s, start_date = %s, end_date = %s WHERE id = %s',
                           ('accepted', today.isoformat(), end_date.isoformat(), member_id))
            cursor.execute('UPDATE users SET gym_id = %s WHERE id = %s', (member['gym_id'], member['user_id']))
            db.commit()
            send_email(member['email'], 'Registration Accepted', 'Your registration has been accepted. You can now start at the gym.')
            flash('Member accepted and membership activated.', 'success')
    except mysql.connector.Error:
        flash('Database is busy. Please try again shortly.', 'error')
    finally:
        cursor.close()
        db.close()
    return redirect(url_for('admin_members'))


@app.route('/admin/deny_member/<int:member_id>')
def deny_member(member_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute('SELECT u.email FROM members m JOIN users u ON m.user_id = u.id WHERE m.id = %s', (member_id,))
        member = cursor.fetchone()
        if member:
            cursor.execute('UPDATE members SET status = %s WHERE id = %s', ('denied', member_id))
            db.commit()
            send_email(member['email'], 'Registration Denied', 'Your registration has been denied.')
            flash('Member denied.', 'success')
    except mysql.connector.Error:
        flash('Database is busy. Please try again shortly.', 'error')
    finally:
        cursor.close()
        db.close()
    return redirect(url_for('admin_members'))


@app.route('/member/dashboard')
def member_dashboard():
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    db = get_db()
    today = datetime.utcnow().date().isoformat()
    db.execute('UPDATE members SET status = %s WHERE status = %s AND end_date < %s', ('expired', 'active', today))
    db.commit()

    gyms = db.execute('SELECT * FROM gyms').fetchall()
    joined_gyms = db.execute('''
        SELECT g.*, p.name as plan_name, m.status AS member_status, m.start_date, m.end_date, m.payment_status, m.id as member_id
        FROM members m
        JOIN gyms g ON m.gym_id = g.id
        JOIN plans p ON m.plan_id = p.id
        WHERE m.user_id = %s
    ''', (session['user_id'],)).fetchall()
    
    # Build gym_coaches_map: for each joined gym, get coaches
    gym_coaches_map = {}
    if joined_gyms:
        for jg in joined_gyms:
            coaches = db.execute('SELECT * FROM coaches WHERE gym_id = %s', (jg['id'],)).fetchall()
            gym_coaches_map[jg['id']] = coaches
    
    membership = db.execute('SELECT m.*, p.name as plan_name, p.duration, p.price FROM members m JOIN plans p ON m.plan_id = p.id WHERE m.user_id = %s ORDER BY m.end_date DESC LIMIT 1', (session['user_id'],)).fetchone()
    coach = db.execute('''
        SELECT c.* FROM member_coach mc
        JOIN coaches c ON mc.coach_id = c.id
        WHERE mc.user_id = %s
    ''', (session['user_id'],)).fetchone()
    db.close()

    days_left = calculate_days_left(membership['end_date']) if membership else 0
    return render_template('member_dashboard.html', gyms=gyms, joined_gyms=joined_gyms,
                           membership=membership, coach=coach, days_left=days_left,
                           gym_coaches_map=gym_coaches_map)


@app.route('/member/gym/<int:gym_id>')
def view_gym(gym_id):
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    db = get_db()
    gym = db.execute('SELECT * FROM gyms WHERE id = %s', (gym_id,)).fetchone()
    plans = db.execute('SELECT * FROM plans WHERE gym_id = %s', (gym_id,)).fetchall()
    coaches = db.execute('SELECT * FROM coaches WHERE gym_id = %s', (gym_id,)).fetchall()
    membership = db.execute('SELECT * FROM members WHERE user_id = %s AND gym_id = %s', (session['user_id'], gym_id)).fetchone()
    current_coach = db.execute('''
        SELECT c.id FROM member_coach mc
        JOIN coaches c ON mc.coach_id = c.id
        WHERE mc.user_id = %s
    ''', (session['user_id'],)).fetchone()
    db.close()
    current_coach_id = current_coach['id'] if current_coach else None
    return render_template('view_gym.html', gym=gym, plans=plans, coaches=coaches, membership=membership, current_coach_id=current_coach_id)


@app.route('/member/register/<int:gym_id>/<int:plan_id>')
def register_plan(gym_id, plan_id):
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    db = get_db()
    gym = db.execute('SELECT * FROM gyms WHERE id = %s', (gym_id,)).fetchone()
    plan = db.execute('SELECT * FROM plans WHERE id = %s', (plan_id,)).fetchone()
    coaches = db.execute('SELECT * FROM coaches WHERE gym_id = %s', (gym_id,)).fetchall()
    existing = db.execute('SELECT * FROM members WHERE user_id = %s AND gym_id = %s', (session['user_id'], gym_id)).fetchone()
    db.close()
    return render_template('register_plan.html', gym=gym, plan=plan, existing=existing, coaches=coaches)


@app.route('/member/pay/<int:gym_id>/<int:plan_id>', methods=['POST'])
def pay_for_membership(gym_id, plan_id):
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    db = get_db()
    gym = db.execute('SELECT * FROM gyms WHERE id = %s', (gym_id,)).fetchone()
    if not gym:
        db.close()
        flash('Gym not found.', 'error')
        return redirect(url_for('member_dashboard'))

    plan = db.execute('SELECT * FROM plans WHERE id = %s', (plan_id,)).fetchone()
    if not plan:
        db.close()
        flash('Plan not found.', 'error')
        return redirect(url_for('member_dashboard'))

    coach_id = request.form.get('coach_id')
    coach = None
    if coach_id:
        coach = db.execute('SELECT * FROM coaches WHERE id = %s', (coach_id,)).fetchone()
        if not coach:
            db.close()
            flash('Selected coach not found.', 'error')
            return redirect(url_for('register_plan', gym_id=gym_id, plan_id=plan_id))

    selected_plan_price = float(plan['price'])
    selected_coach_fee = float(coach['fee']) if coach else 0.0
    total_amount = int((selected_plan_price + selected_coach_fee) * 100)

    order = create_razorpay_order(total_amount, currency='INR')
    if not order or 'id' not in order:
        db.close()
        flash('Unable to create payment order. Please try again later.', 'error')
        return redirect(url_for('register_plan', gym_id=gym_id, plan_id=plan_id))

    start_date = datetime.utcnow().date()
    end_date = calculate_end_date(start_date, plan['duration'])
    amount_to_pay = selected_plan_price + selected_coach_fee
    db.execute(
        'INSERT INTO members (user_id, gym_id, plan_id, coach_id, status, payment_status, amount_paid, order_id, payment_id, start_date, end_date, registered_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
        (session['user_id'], gym_id, plan_id, coach['id'] if coach else None,
         'pending', 'pending', amount_to_pay, order['id'], None,
         start_date.isoformat(), end_date.isoformat(), datetime.utcnow().isoformat(), datetime.utcnow().isoformat())
    )
    db.commit()
    db.close()

    return render_template('payment.html', razorpay_key_id=RAZORPAY_KEY_ID, order=order, gym=gym, plan=plan, coach=coach, total_amount=total_amount)


@app.route('/member/payment_success', methods=['POST'])
def payment_success():
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    payment_id = request.form.get('razorpay_payment_id')
    order_id = request.form.get('razorpay_order_id')
    signature = request.form.get('razorpay_signature')

    if not payment_id or not order_id or not signature:
        flash('Invalid payment response.', 'error')
        return redirect(url_for('member_dashboard'))

    if not verify_razorpay_signature(order_id, payment_id, signature):
        flash('Payment verification failed.', 'error')
        return redirect(url_for('member_dashboard'))

    db = get_db()
    membership = db.execute('SELECT * FROM members WHERE order_id = %s', (order_id,)).fetchone()
    if not membership:
        db.close()
        flash('Membership not found for this order.', 'error')
        return redirect(url_for('member_dashboard'))

    db.execute('UPDATE members SET status = %s, payment_status = %s, payment_id = %s, updated_at = %s WHERE id = %s',
               ('accepted', 'paid', payment_id, datetime.utcnow().isoformat(), membership['id']))
    db.commit()
    db.close()

    flash('Payment successful and membership activated.', 'success')
    return redirect(url_for('member_dashboard'))


@app.route('/member/payment_failed')
def payment_failed():
    flash('Payment failed or was cancelled. Please try again.', 'error')
    return redirect(url_for('member_dashboard'))


@app.route('/member/add_coach/<int:gym_id>/<int:coach_id>', methods=['POST'])
def add_coach_payment(gym_id, coach_id):
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    db = get_db()
    coach = db.execute('SELECT * FROM coaches WHERE id = %s AND gym_id = %s', (coach_id, gym_id)).fetchone()
    if not coach:
        db.close()
        flash('Coach not found.', 'error')
        return redirect(url_for('member_dashboard'))

    membership = db.execute('SELECT * FROM members WHERE user_id = %s AND gym_id = %s ORDER BY end_date DESC LIMIT 1',
                            (session['user_id'], gym_id)).fetchone()
    if not membership or not (membership.get('status') in ('accepted', 'active') or membership.get('payment_status') == 'paid'):
        db.close()
        flash('You must have an active gym membership to take a coach.', 'error')
        return redirect(url_for('member_dashboard'))

    coach_fee_paise = int(float(coach['fee']) * 100)
    order = create_razorpay_order(coach_fee_paise, receipt=f'coach_{uuid.uuid4().hex}')
    if not order or 'id' not in order:
        db.close()
        flash('Unable to create payment order for coach. Please try again later.', 'error')
        return redirect(url_for('member_dashboard'))

    # store pending coach payment details in session until payment is verified
    session['pending_coach_payment'] = {
        'gym_id': gym_id,
        'coach_id': coach_id,
        'order_id': order['id'],
        'amount': coach_fee_paise
    }
    db.close()

    return render_template('payment.html',
                           key_id=RAZORPAY_KEY_ID,
                           order_id=order['id'],
                           amount=coach_fee_paise,
                           description=f"Coach: {coach['name']}",
                           payment_type='coach')


@app.route('/member/coach_payment_success', methods=['POST'])
def coach_payment_success():
    if 'user_id' not in session or session.get('role') != 'member':
        return redirect(url_for('login'))

    order_id = request.form.get('razorpay_order_id')
    payment_id = request.form.get('razorpay_payment_id')
    signature = request.form.get('razorpay_signature')

    if not all([order_id, payment_id, signature]):
        flash('Invalid payment response.', 'error')
        return redirect(url_for('member_dashboard'))

    if not verify_razorpay_signature(order_id, payment_id, signature):
        flash('Payment verification failed.', 'error')
        return redirect(url_for('member_dashboard'))

    pending = session.pop('pending_coach_payment', None)
    if not pending or pending.get('order_id') != order_id:
        flash('No pending coach payment found or order mismatch.', 'error')
        return redirect(url_for('member_dashboard'))

    gym_id = pending.get('gym_id')
    coach_id = pending.get('coach_id')

    db = get_db()
    # validate that user has an active/accepted membership for this gym and has paid
    membership = db.execute('SELECT * FROM members WHERE user_id = %s AND gym_id = %s ORDER BY end_date DESC LIMIT 1', (session['user_id'], gym_id)).fetchone()
    if not membership or not (membership.get('payment_status') == 'paid' or membership.get('status') in ('accepted', 'active')):
        db.close()
        flash('You must have an active paid membership in this gym to take a coach.', 'error')
        return redirect(url_for('member_dashboard'))

    try:
        # assign coach (avoid duplicate assignments)
        exists = db.execute('SELECT * FROM member_coach WHERE user_id = %s AND coach_id = %s', (session['user_id'], coach_id)).fetchone()
        if not exists:
            db.execute('INSERT INTO member_coach (user_id, coach_id) VALUES (%s, %s)', (session['user_id'], coach_id))
        # also update members table to record the coach_id for this membership
        db.execute('UPDATE members SET coach_id = %s, updated_at = %s WHERE id = %s', (coach_id, datetime.utcnow().isoformat(), membership['id']))
        db.commit()
    except Exception:
        db.rollback()
        flash('Failed to assign coach after payment. Please contact support.', 'error')
        db.close()
        return redirect(url_for('member_dashboard'))

    db.close()
    flash('Coach assigned successfully! Payment received.', 'success')
    return redirect(url_for('member_dashboard'))


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
