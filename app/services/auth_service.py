from werkzeug.security import generate_password_hash, check_password_hash
from app.database import query_db, execute_db
from app.services.audit_service import log_activity
from datetime import datetime

def authenticate(identifier, password):
    """
    UC-01 & FR-01: Login dengan validasi kredensial, role, dan pembatasan percobaan gagal (NFR-SE-04).
    Identifier dapat berupa NIM, NIP, email, atau identity_number.
    """
    user = query_db(
        '''SELECT u.*, r.role_name 
           FROM users u 
           JOIN roles r ON u.role_id = r.role_id 
           WHERE u.email = ? OR u.identity_number = ?''',
        (identifier, identifier),
        one=True
    )
    
    if not user:
        return False, "Identitas atau kata sandi tidak ditemukan."

    if user['account_status'] == 'LOCKED':
        return False, "Akun terkunci karena percobaan login gagal berulang. Hubungi administrator."

    if user['account_status'] == 'INACTIVE':
        return False, "Akun tidak aktif. Hubungi bagian akademik."

    if not check_password_hash(user['password_hash'], password):
        new_attempts = user['failed_login_attempts'] + 1
        new_status = 'LOCKED' if new_attempts >= 5 else user['account_status']
        execute_db(
            "UPDATE users SET failed_login_attempts = ?, account_status = ? WHERE user_id = ?",
            (new_attempts, new_status, user['user_id'])
        )
        log_activity(user['user_id'], f"Login gagal (percobaan ke-{new_attempts})", "Auth", "USER", user['user_id'], status='FAILED')
        if new_status == 'LOCKED':
            return False, "Akun terkunci karena 5 kali percobaan gagal."
        return False, "Kata sandi salah."

    # Login Berhasil
    execute_db(
        "UPDATE users SET failed_login_attempts = 0, last_login_at = ? WHERE user_id = ?",
        (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), user['user_id'])
    )
    log_activity(user['user_id'], "Login berhasil", "Auth", "USER", user['user_id'], status='SUCCESS')

    # Lengkapi data spesifik per role
    student_info = None
    lecturer_info = None
    if user['role_name'] == 'MAHASISWA':
        student_info = query_db("SELECT * FROM students WHERE user_id = ?", (user['user_id'],), one=True)
    elif user['role_name'] == 'DOSEN':
        lecturer_info = query_db("SELECT * FROM lecturers WHERE user_id = ?", (user['user_id'],), one=True)

    user_dict = dict(user)
    user_dict['student'] = dict(student_info) if student_info else None
    user_dict['lecturer'] = dict(lecturer_info) if lecturer_info else None

    return True, user_dict

def update_profile(user_id, full_name, phone, email):
    """UC-02 & FR-02: Mengelola Profil Pengguna."""
    user = query_db("SELECT * FROM users WHERE user_id = ?", (user_id,), one=True)
    if not user:
        return False, "Pengguna tidak ditemukan."

    # Cek duplikasi email jika berubah
    if email != user['email']:
        existing = query_db("SELECT user_id FROM users WHERE email = ? AND user_id != ?", (email, user_id), one=True)
        if existing:
            return False, "Alamat email sudah digunakan oleh pengguna lain."

    execute_db(
        "UPDATE users SET full_name = ?, phone = ?, email = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
        (full_name, phone, email, user_id)
    )
    log_activity(user_id, "Pembaruan profil mandiri", "Profile", "USER", user_id, 
                 old_data={'full_name': user['full_name'], 'email': user['email']},
                 new_data={'full_name': full_name, 'email': email})
    return True, "Profil berhasil diperbarui."

def change_password(user_id, old_password, new_password):
    """UC-20 / FR-20: Mengubah kata sandi mandiri."""
    user = query_db("SELECT * FROM users WHERE user_id = ?", (user_id,), one=True)
    if not user:
        return False, "Pengguna tidak ditemukan."

    if not check_password_hash(user['password_hash'], old_password):
        return False, "Kata sandi lama salah."

    if len(new_password) < 6:
        return False, "Kata sandi baru minimal 6 karakter."

    new_hash = generate_password_hash(new_password)
    execute_db("UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?", (new_hash, user_id))
    log_activity(user_id, "Ganti kata sandi mandiri", "Auth", "USER", user_id)
    return True, "Kata sandi berhasil diubah."

def reset_password(identifier, new_password="password123"):
    """UC-20 & FR-20: Mengatur ulang kata sandi oleh admin / pemulihan akun."""
    user = query_db(
        "SELECT user_id FROM users WHERE email = ? OR identity_number = ?",
        (identifier, identifier),
        one=True
    )
    if not user:
        return False, "Identitas atau email tidak ditemukan dalam sistem."

    new_hash = generate_password_hash(new_password)
    execute_db(
        "UPDATE users SET password_hash = ?, failed_login_attempts = 0, account_status = 'ACTIVE' WHERE user_id = ?",
        (new_hash, user['user_id'])
    )
    log_activity(user['user_id'], "Reset kata sandi akun", "Auth", "USER", user['user_id'])
    return True, f"Kata sandi untuk pengguna {identifier} berhasil direset menjadi '{new_password}'."

