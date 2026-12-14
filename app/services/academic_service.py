from werkzeug.security import generate_password_hash
from app.database import query_db, execute_db
from app.services.audit_service import log_activity

# ==========================================
# UC-12 & FR-12: PENGELOLAAN DATA PENGGUNA
# ==========================================
def get_all_users():
    return query_db('''
        SELECT u.*, r.role_name,
               s.nim, l.nip, sp.program_name
        FROM users u
        JOIN roles r ON u.role_id = r.role_id
        LEFT JOIN students s ON u.user_id = s.user_id
        LEFT JOIN lecturers l ON u.user_id = l.user_id
        LEFT JOIN study_programs sp ON (s.study_program_id = sp.study_program_id OR l.study_program_id = sp.study_program_id)
        ORDER BY u.role_id ASC, u.user_id ASC
    ''')

def create_user(admin_user_id, identity_number, full_name, email, phone, role_id, extra_data=None):
    """Menambahkan user baru dan profil relasinya (Student/Lecturer)."""
    existing = query_db("SELECT user_id FROM users WHERE identity_number = ? OR email = ?", (identity_number, email), one=True)
    if existing:
        return False, "Nomor identitas atau email sudah terdaftar dalam sistem."

    pwd_hash = generate_password_hash("password123")
    user_id = execute_db('''
        INSERT INTO users (identity_number, full_name, email, password_hash, phone, role_id, account_status)
        VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE')
    ''', (identity_number, full_name, email, pwd_hash, phone, role_id))

    extra = extra_data or {}
    if role_id == 3: # MAHASISWA
        prog_id = extra.get('study_program_id', 1)
        cohort = extra.get('cohort_year', 2024)
        c_class = extra.get('current_class', 'DS-48-01')
        execute_db('''
            INSERT INTO students (user_id, nim, study_program_id, cohort_year, current_class)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, identity_number, prog_id, cohort, c_class))
    elif role_id == 2: # DOSEN
        prog_id = extra.get('study_program_id', 1)
        execute_db('''
            INSERT INTO lecturers (user_id, nip, study_program_id)
            VALUES (?, ?, ?)
        ''', (user_id, identity_number, prog_id))

    log_activity(admin_user_id, f"Menambah user baru: {full_name} ({identity_number})", "Admin", "USER", user_id)
    return True, f"Pengguna {full_name} berhasil ditambahkan dengan kata sandi default 'password123'."

def toggle_user_status(admin_user_id, target_user_id):
    """Mengubah status akun pengguna (ACTIVE <-> INACTIVE)."""
    user = query_db("SELECT * FROM users WHERE user_id = ?", (target_user_id,), one=True)
    if not user:
        return False, "Pengguna tidak ditemukan."

    new_status = 'INACTIVE' if user['account_status'] == 'ACTIVE' else 'ACTIVE'
    execute_db("UPDATE users SET account_status = ?, failed_login_attempts = 0 WHERE user_id = ?", (new_status, target_user_id))
    log_activity(admin_user_id, f"Mengubah status akun {user['identity_number']} menjadi {new_status}", "Admin", "USER", target_user_id)
    return True, f"Status akun berhasil diubah menjadi {new_status}."

# ==========================================
# UC-13 & FR-13: PENGELOLAAN DATA AKADEMIK
# ==========================================
def get_academic_summary():
    periods = query_db("SELECT * FROM academic_periods ORDER BY period_id DESC")
    programs = query_db("SELECT * FROM study_programs WHERE is_active = 1")
    courses = query_db('''
        SELECT c.*, sp.program_name 
        FROM courses c 
        JOIN study_programs sp ON c.study_program_id = sp.study_program_id
        ORDER BY c.course_code ASC
    ''')
    classes = query_db('''
        SELECT cg.*, ap.academic_year, ap.semester,
               (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id = cg.class_id AND ce.status = 'ACTIVE') as enrolled_count
        FROM class_groups cg
        JOIN academic_periods ap ON cg.period_id = ap.period_id
        ORDER BY cg.class_code ASC
    ''')
    rooms = query_db("SELECT * FROM rooms ORDER BY room_code ASC")
    return {
        'periods': periods,
        'programs': programs,
        'courses': courses,
        'classes': classes,
        'rooms': rooms
    }

def create_course(admin_user_id, course_code, course_name, credits, study_program_id):
    existing = query_db("SELECT course_id FROM courses WHERE course_code = ?", (course_code,), one=True)
    if existing:
        return False, "Kode mata kuliah sudah ada."
    execute_db("INSERT INTO courses (course_code, course_name, credits, study_program_id) VALUES (?, ?, ?, ?)",
               (course_code, course_name, credits, study_program_id))
    log_activity(admin_user_id, f"Tambah mata kuliah {course_code} - {course_name}", "Academic", "COURSE")
    return True, "Mata kuliah berhasil ditambahkan."

def create_class_group(admin_user_id, class_code, class_name, period_id, capacity=40):
    existing = query_db("SELECT class_id FROM class_groups WHERE class_code = ? AND period_id = ?", (class_code, period_id), one=True)
    if existing:
        return False, "Kode kelas pada periode akademik ini sudah terdaftar."
    execute_db("INSERT INTO class_groups (class_code, class_name, period_id, capacity) VALUES (?, ?, ?, ?)",
               (class_code, class_name, period_id, capacity))
    log_activity(admin_user_id, f"Tambah kelas {class_code}", "Academic", "CLASS")
    return True, "Grup kelas berhasil ditambahkan."

# ==========================================
# UC-14 & FR-14: JADWAL & DETEKSI BENTROK
# ==========================================
def get_all_schedules():
    return query_db('''
        SELECT s.*, c.course_code, c.course_name, c.credits,
               u.full_name as lecturer_name, l.nip,
               cg.class_code, cg.class_name,
               r.room_code, r.room_name, r.building
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        ORDER BY s.day_of_week ASC, s.start_time ASC
    ''')

def check_schedule_clash(day_of_week, start_time, end_time, lecturer_id, room_id, class_id, exclude_schedule_id=None):
    """
    AC-09 & FR-14: Memeriksa bentrok jadwal dosen, ruangan, dan kelas pada hari dan jam yang bersinggungan.
    """
    exclude_clause = "AND schedule_id != ?" if exclude_schedule_id else ""
    params = [day_of_week, start_time, end_time, start_time, end_time]
    if exclude_schedule_id:
        params.append(exclude_schedule_id)

    # 1. Cek bentrok Ruangan
    query_room = f'''
        SELECT s.*, c.course_name, r.room_code 
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN rooms r ON s.room_id = r.room_id
        WHERE s.day_of_week = ? 
          AND ((s.start_time < ? AND s.end_time > ?) OR (s.start_time >= ? AND s.start_time < ?))
          AND s.room_id = ? {exclude_clause}
    '''
    room_conflict = query_db(query_room, params[:5] + [room_id] + ([exclude_schedule_id] if exclude_schedule_id else []), one=True)
    if room_conflict:
        return True, f"Bentrok Ruangan: Ruang {room_conflict['room_code']} sudah digunakan untuk mata kuliah {room_conflict['course_name']} ({room_conflict['start_time']} - {room_conflict['end_time']})."

    # 2. Cek bentrok Dosen
    query_lec = f'''
        SELECT s.*, c.course_name, u.full_name 
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        WHERE s.day_of_week = ? 
          AND ((s.start_time < ? AND s.end_time > ?) OR (s.start_time >= ? AND s.start_time < ?))
          AND s.lecturer_id = ? {exclude_clause}
    '''
    lec_conflict = query_db(query_lec, params[:5] + [lecturer_id] + ([exclude_schedule_id] if exclude_schedule_id else []), one=True)
    if lec_conflict:
        return True, f"Bentrok Dosen: {lec_conflict['full_name']} sudah memiliki jadwal mengajar pada jam tersebut ({lec_conflict['course_name']})."

    # 3. Cek bentrok Kelas
    query_cls = f'''
        SELECT s.*, c.course_name, cg.class_code 
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        WHERE s.day_of_week = ? 
          AND ((s.start_time < ? AND s.end_time > ?) OR (s.start_time >= ? AND s.start_time < ?))
          AND s.class_id = ? {exclude_clause}
    '''
    cls_conflict = query_db(query_cls, params[:5] + [class_id] + ([exclude_schedule_id] if exclude_schedule_id else []), one=True)
    if cls_conflict:
        return True, f"Bentrok Kelas: Kelas {cls_conflict['class_code']} sudah terjadwal untuk mata kuliah lain ({cls_conflict['course_name']})."

    return False, None

def create_schedule(admin_user_id, course_id, lecturer_id, class_id, room_id, day_of_week, start_time, end_time):
    is_clash, clash_msg = check_schedule_clash(day_of_week, start_time, end_time, lecturer_id, room_id, class_id)
    if is_clash:
        return False, clash_msg

    schedule_id = execute_db('''
        INSERT INTO schedules (course_id, lecturer_id, class_id, room_id, day_of_week, start_time, end_time)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (course_id, lecturer_id, class_id, room_id, day_of_week, start_time, end_time))

    # Otomatis buat 16 pertemuan rencana
    log_activity(admin_user_id, f"Membuat jadwal baru ID {schedule_id}", "Schedule", "SCHEDULE", schedule_id)
    return True, "Jadwal perkuliahan berhasil dibuat."

# ==========================================
# MANAJEMEN PERTEMUAN KULIAH (MEETINGS)
# ==========================================
def get_meetings_by_schedule(schedule_id):
    return query_db('''
        SELECT m.*, 
               s.session_id, s.session_status, s.qr_token, s.start_at, s.late_after, s.expires_at,
               (SELECT COUNT(*) FROM attendances a WHERE a.session_id = s.session_id) as attendance_count
        FROM meetings m
        LEFT JOIN attendance_sessions s ON m.meeting_id = s.meeting_id
        WHERE m.schedule_id = ?
        ORDER BY m.meeting_number ASC
    ''', (schedule_id,))

def create_meeting(lecturer_user_id, schedule_id, meeting_number, meeting_date, topic):
    existing = query_db("SELECT meeting_id FROM meetings WHERE schedule_id = ? AND meeting_number = ?", (schedule_id, meeting_number), one=True)
    if existing:
        return False, f"Pertemuan ke-{meeting_number} sudah ada pada jadwal ini."

    meeting_id = execute_db('''
        INSERT INTO meetings (schedule_id, meeting_number, meeting_date, topic, meeting_status)
        VALUES (?, ?, ?, ?, 'PLANNED')
    ''', (schedule_id, meeting_number, meeting_date, topic))
    log_activity(lecturer_user_id, f"Menambah pertemuan ke-{meeting_number} jadwal {schedule_id}", "Academic", "MEETING", meeting_id)
    return True, "Pertemuan kuliah berhasil ditambahkan."

