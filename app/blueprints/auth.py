from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, g
from app.services.auth_service import authenticate, update_profile, change_password, reset_password

auth_bp = Blueprint('auth', __name__)

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Silakan masuk terlebih dahulu untuk mengakses sistem.", "warning")
            return redirect(url_for('auth.login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                flash("Silakan login terlebih dahulu.", "warning")
                return redirect(url_for('auth.login'))
            user_role = session.get('role_name')
            if user_role not in roles:
                flash(f"Akses ditolak. Halaman ini memerlukan hak akses: {', '.join(roles)}.", "danger")
                # Arahkan ke dashboard sesuai peran
                role_dashboards = {
                    'MAHASISWA': 'mahasiswa.dashboard',
                    'DOSEN': 'dosen.dashboard',
                    'ADMIN': 'admin.dashboard',
                    'KAPRODI': 'kaprodi.dashboard'
                }
                return redirect(url_for(role_dashboards.get(user_role, 'auth.login')))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

@auth_bp.route('/', methods=['GET'])
def index():
    if 'user_id' in session:
        role = session.get('role_name')
        if role == 'MAHASISWA':
            return redirect(url_for('mahasiswa.dashboard'))
        elif role == 'DOSEN':
            return redirect(url_for('dosen.dashboard'))
        elif role == 'ADMIN':
            return redirect(url_for('admin.dashboard'))
        elif role == 'KAPRODI':
            return redirect(url_for('kaprodi.dashboard'))
    return redirect(url_for('auth.login'))

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password = request.form.get('password', '')

        success, result = authenticate(identifier, password)
        if success:
            user = result
            session['user_id'] = user['user_id']
            session['identity_number'] = user['identity_number']
            session['full_name'] = user['full_name']
            session['email'] = user['email']
            session['role_id'] = user['role_id']
            session['role_name'] = user['role_name']
            
            flash(f"Selamat datang kembali, {user['full_name']}!", "success")
            
            next_page = request.args.get('next')
            if next_page and not next_page.startswith('/logout'):
                return redirect(next_page)

            if user['role_name'] == 'MAHASISWA':
                return redirect(url_for('mahasiswa.dashboard'))
            elif user['role_name'] == 'DOSEN':
                return redirect(url_for('dosen.dashboard'))
            elif user['role_name'] == 'ADMIN':
                return redirect(url_for('admin.dashboard'))
            elif user['role_name'] == 'KAPRODI':
                return redirect(url_for('kaprodi.dashboard'))
            return redirect(url_for('auth.index'))
        else:
            flash(result, "danger")

    return render_template('auth/login.html')

@auth_bp.route('/logout')
def logout():
    session.clear()
    flash("Anda telah berhasil keluar dari sistem (UC-21).", "info")
    return redirect(url_for('auth.login'))

@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    user_id = session['user_id']
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'update_profile':
            full_name = request.form.get('full_name', '').strip()
            phone = request.form.get('phone', '').strip()
            email = request.form.get('email', '').strip()
            success, msg = update_profile(user_id, full_name, phone, email)
            if success:
                session['full_name'] = full_name
                session['email'] = email
                flash(msg, "success")
            else:
                flash(msg, "danger")
        elif action == 'change_password':
            old_pwd = request.form.get('old_password', '')
            new_pwd = request.form.get('new_password', '')
            confirm_pwd = request.form.get('confirm_password', '')
            if new_pwd != confirm_pwd:
                flash("Konfirmasi kata sandi baru tidak cocok.", "danger")
            else:
                success, msg = change_password(user_id, old_pwd, new_pwd)
                flash(msg, "success" if success else "danger")

    # Ambil data terbaru
    from app.database import query_db
    user = query_db('''
        SELECT u.*, r.role_name, s.nim, l.nip, s.cohort_year, s.current_class
        FROM users u
        JOIN roles r ON u.role_id = r.role_id
        LEFT JOIN students s ON u.user_id = s.user_id
        LEFT JOIN lecturers l ON u.user_id = l.user_id
        WHERE u.user_id = ?
    ''', (user_id,), one=True)

    return render_template('auth/profile.html', user=user)

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        success, msg = reset_password(identifier)
        flash(msg, "success" if success else "danger")
        if success:
            return redirect(url_for('auth.login'))
    return render_template('auth/reset_password.html')

