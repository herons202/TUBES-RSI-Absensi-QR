import sqlite3
import os
from flask import current_app, g
from werkzeug.security import generate_password_hash
from app.config import Config

def _database_type():
    database_type = current_app.config.get('DB_TYPE', Config.DB_TYPE).lower()
    if database_type not in ('sqlite', 'mysql'):
        raise ValueError("DB_TYPE harus bernilai 'sqlite' atau 'mysql'.")
    return database_type

def _prepare_query(query):
    if _database_type() == 'mysql':
        query = query.replace('?', '%s')
        query = query.replace(
            "strftime('%Y-%m', m.meeting_date)",
            "DATE_FORMAT(m.meeting_date, '%Y-%m')"
        )
    return query

def get_db():
    """Mengembalikan koneksi database per request."""
    if 'db' not in g:
        if _database_type() == 'mysql':
            import mysql.connector
            g.db = mysql.connector.connect(
                host=current_app.config.get('MYSQL_HOST', Config.MYSQL_HOST),
                port=current_app.config.get('MYSQL_PORT', Config.MYSQL_PORT),
                user=current_app.config.get('MYSQL_USER', Config.MYSQL_USER),
                password=current_app.config.get('MYSQL_PASSWORD', Config.MYSQL_PASSWORD),
                database=current_app.config.get('MYSQL_DATABASE', Config.MYSQL_DATABASE),
            )
        else:
            g.db = sqlite3.connect(
                current_app.config.get('DB_PATH', Config.DB_PATH),
                detect_types=sqlite3.PARSE_DECLTYPES
            )
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON;")
    return g.db

def _cursor(db):
    if _database_type() == 'mysql':
        return db.cursor(dictionary=True)
    return db.cursor()

def close_db(e=None):
    """Menutup koneksi database pada akhir request."""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def query_db(query, args=(), one=False):
    """Helper untuk menjalankan query SELECT."""
    cur = _cursor(get_db())
    cur.execute(_prepare_query(query), args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=(), commit=True):
    """Helper untuk INSERT, UPDATE, DELETE. Mengembalikan lastrowid."""
    db = get_db()
    cur = _cursor(db)
    cur.execute(_prepare_query(query), args)
    if commit:
        db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id

def init_db(app=None):
    """Inisialisasi skema tabel dan seed data master jika database baru."""
    app_config = app.config if app else current_app.config
    database_type = app_config.get('DB_TYPE', Config.DB_TYPE).lower()
    if database_type not in ('sqlite', 'mysql'):
        raise ValueError("DB_TYPE harus bernilai 'sqlite' atau 'mysql'.")
    if database_type == 'mysql':
        _init_mysql_db(app_config)
        _ensure_extra_tables_mysql(app_config)
        return

    db = sqlite3.connect(app_config.get('DB_PATH', Config.DB_PATH))
    db.execute("PRAGMA foreign_keys = ON;")
    cursor = db.cursor()

    # Periksa apakah tabel roles sudah dibuat
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='roles';")
    table_exists = cursor.fetchone()

    if not table_exists:
        print("[Database] Membangun skema tabel sesuai spesifikasi...")
        cursor.executescript('''
        CREATE TABLE IF NOT EXISTS roles (
          role_id INTEGER PRIMARY KEY AUTOINCREMENT,
          role_name TEXT NOT NULL UNIQUE,
          description TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
          user_id INTEGER PRIMARY KEY AUTOINCREMENT,
          identity_number TEXT NOT NULL UNIQUE,
          full_name TEXT NOT NULL,
          email TEXT NOT NULL UNIQUE,
          password_hash TEXT NOT NULL,
          phone TEXT,
          role_id INTEGER NOT NULL,
          account_status TEXT NOT NULL DEFAULT 'ACTIVE',
          failed_login_attempts INTEGER NOT NULL DEFAULT 0,
          last_login_at TIMESTAMP,
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY (role_id) REFERENCES roles(role_id)
        );

        CREATE TABLE IF NOT EXISTS study_programs (
          study_program_id INTEGER PRIMARY KEY AUTOINCREMENT,
          program_code TEXT NOT NULL UNIQUE,
          program_name TEXT NOT NULL,
          degree_level TEXT NOT NULL,
          is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS students (
          student_id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL UNIQUE,
          nim TEXT NOT NULL UNIQUE,
          study_program_id INTEGER NOT NULL,
          cohort_year INTEGER NOT NULL,
          current_class TEXT,
          FOREIGN KEY (user_id) REFERENCES users(user_id),
          FOREIGN KEY (study_program_id) REFERENCES study_programs(study_program_id)
        );

        CREATE TABLE IF NOT EXISTS lecturers (
          lecturer_id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL UNIQUE,
          nip TEXT NOT NULL UNIQUE,
          study_program_id INTEGER,
          FOREIGN KEY (user_id) REFERENCES users(user_id),
          FOREIGN KEY (study_program_id) REFERENCES study_programs(study_program_id)
        );

        CREATE TABLE IF NOT EXISTS academic_periods (
          period_id INTEGER PRIMARY KEY AUTOINCREMENT,
          academic_year TEXT NOT NULL,
          semester TEXT NOT NULL,
          start_date TEXT NOT NULL,
          end_date TEXT NOT NULL,
          is_active INTEGER NOT NULL DEFAULT 0,
          UNIQUE (academic_year, semester)
        );

        CREATE TABLE IF NOT EXISTS courses (
          course_id INTEGER PRIMARY KEY AUTOINCREMENT,
          course_code TEXT NOT NULL UNIQUE,
          course_name TEXT NOT NULL,
          credits INTEGER NOT NULL,
          study_program_id INTEGER NOT NULL,
          is_active INTEGER NOT NULL DEFAULT 1,
          FOREIGN KEY (study_program_id) REFERENCES study_programs(study_program_id)
        );

        CREATE TABLE IF NOT EXISTS class_groups (
          class_id INTEGER PRIMARY KEY AUTOINCREMENT,
          class_code TEXT NOT NULL,
          class_name TEXT NOT NULL,
          period_id INTEGER NOT NULL,
          capacity INTEGER NOT NULL DEFAULT 40,
          UNIQUE (class_code, period_id),
          FOREIGN KEY (period_id) REFERENCES academic_periods(period_id)
        );

        CREATE TABLE IF NOT EXISTS rooms (
          room_id INTEGER PRIMARY KEY AUTOINCREMENT,
          room_code TEXT NOT NULL UNIQUE,
          room_name TEXT NOT NULL,
          building TEXT,
          capacity INTEGER NOT NULL,
          latitude REAL,
          longitude REAL,
          is_active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS schedules (
          schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
          course_id INTEGER NOT NULL,
          lecturer_id INTEGER NOT NULL,
          class_id INTEGER NOT NULL,
          room_id INTEGER NOT NULL,
          day_of_week TEXT NOT NULL,
          start_time TEXT NOT NULL,
          end_time TEXT NOT NULL,
          is_active INTEGER NOT NULL DEFAULT 1,
          UNIQUE (course_id, class_id),
          FOREIGN KEY (course_id) REFERENCES courses(course_id),
          FOREIGN KEY (lecturer_id) REFERENCES lecturers(lecturer_id),
          FOREIGN KEY (class_id) REFERENCES class_groups(class_id),
          FOREIGN KEY (room_id) REFERENCES rooms(room_id)
        );

        CREATE TABLE IF NOT EXISTS class_enrollments (
          enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
          class_id INTEGER NOT NULL,
          student_id INTEGER NOT NULL,
          enrolled_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          status TEXT NOT NULL DEFAULT 'ACTIVE',
          UNIQUE (class_id, student_id),
          FOREIGN KEY (class_id) REFERENCES class_groups(class_id),
          FOREIGN KEY (student_id) REFERENCES students(student_id)
        );

        CREATE TABLE IF NOT EXISTS meetings (
          meeting_id INTEGER PRIMARY KEY AUTOINCREMENT,
          schedule_id INTEGER NOT NULL,
          meeting_number INTEGER NOT NULL,
          meeting_date TEXT NOT NULL,
          topic TEXT,
          meeting_status TEXT NOT NULL DEFAULT 'PLANNED',
          UNIQUE (schedule_id, meeting_number),
          FOREIGN KEY (schedule_id) REFERENCES schedules(schedule_id)
        );

        CREATE TABLE IF NOT EXISTS attendance_sessions (
          session_id INTEGER PRIMARY KEY AUTOINCREMENT,
          meeting_id INTEGER NOT NULL UNIQUE,
          opened_by INTEGER NOT NULL,
          qr_type TEXT NOT NULL DEFAULT 'DYNAMIC',
          qr_token TEXT NOT NULL UNIQUE,
          start_at TEXT NOT NULL,
          late_after TEXT NOT NULL,
          expires_at TEXT NOT NULL,
          location_validation INTEGER NOT NULL DEFAULT 0,
          latitude REAL,
          longitude REAL,
          radius_meters INTEGER,
          session_status TEXT NOT NULL DEFAULT 'ACTIVE',
          closed_at TEXT,
          cancellation_reason TEXT,
          FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id),
          FOREIGN KEY (opened_by) REFERENCES lecturers(lecturer_id)
        );

        CREATE TABLE IF NOT EXISTS attendances (
          attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
          session_id INTEGER NOT NULL,
          student_id INTEGER NOT NULL,
          attendance_time TEXT,
          attendance_status TEXT NOT NULL DEFAULT 'NOT_RECORDED',
          recording_method TEXT NOT NULL,
          latitude REAL,
          longitude REAL,
          distance_meters REAL,
          notes TEXT,
          recorded_by INTEGER,
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE (session_id, student_id),
          FOREIGN KEY (session_id) REFERENCES attendance_sessions(session_id),
          FOREIGN KEY (student_id) REFERENCES students(student_id),
          FOREIGN KEY (recorded_by) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS leave_submissions (
          submission_id INTEGER PRIMARY KEY AUTOINCREMENT,
          student_id INTEGER NOT NULL,
          meeting_id INTEGER NOT NULL,
          submission_type TEXT NOT NULL,
          reason TEXT NOT NULL,
          document_path TEXT,
          submission_status TEXT NOT NULL DEFAULT 'PENDING',
          submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          verified_by INTEGER,
          verified_at TIMESTAMP,
          verification_note TEXT,
          UNIQUE (student_id, meeting_id),
          FOREIGN KEY (student_id) REFERENCES students(student_id),
          FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id),
          FOREIGN KEY (verified_by) REFERENCES lecturers(lecturer_id)
        );

        CREATE TABLE IF NOT EXISTS attendance_change_history (
          history_id INTEGER PRIMARY KEY AUTOINCREMENT,
          attendance_id INTEGER NOT NULL,
          old_status TEXT,
          new_status TEXT NOT NULL,
          reason TEXT NOT NULL,
          changed_by INTEGER NOT NULL,
          changed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY (attendance_id) REFERENCES attendances(attendance_id),
          FOREIGN KEY (changed_by) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
          log_id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER,
          activity TEXT NOT NULL,
          module_name TEXT NOT NULL,
          entity_type TEXT,
          entity_id INTEGER,
          old_data TEXT,
          new_data TEXT,
          ip_address TEXT,
          user_agent TEXT,
          activity_status TEXT NOT NULL,
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE INDEX IF NOT EXISTS idx_meetings_date ON meetings(meeting_date);
        CREATE INDEX IF NOT EXISTS idx_sessions_status_time ON attendance_sessions(session_status, start_at);
        CREATE INDEX IF NOT EXISTS idx_attendance_student_status ON attendances(student_id, attendance_status);
        CREATE INDEX IF NOT EXISTS idx_logs_created ON activity_logs(created_at);
        ''')

        print("[Database] Mengisi data master dan riwayat transaksi dari berkas SQL...")
        default_pwd_hash = generate_password_hash("password123")

        # 1. Roles
        roles_data = [
            (1, 'ADMIN', 'Pengelola sistem'),
            (2, 'DOSEN', 'Pengampu perkuliahan'),
            (3, 'MAHASISWA', 'Peserta perkuliahan'),
            (4, 'KAPRODI', 'Pimpinan program studi')
        ]
        cursor.executemany("INSERT INTO roles(role_id, role_name, description) VALUES (?, ?, ?);", roles_data)

        # 2. Program Studi
        cursor.execute("INSERT INTO study_programs(study_program_id, program_code, program_name, degree_level) VALUES (1, 'S1-DS', 'Sains Data', 'S1');")

        # 3. Periode Akademik
        cursor.execute("INSERT INTO academic_periods(period_id, academic_year, semester, start_date, end_date, is_active) VALUES (1, '2026/2027', 'GANJIL', '2026-09-01', '2027-01-31', 1);")

        # 4. Users
        users_data = [
            (1, 'ADM001', 'Admin Akademik', 'admin@university.ac.id', default_pwd_hash, '081200000001', 1),
            (2, 'D1001', 'Dr. Andi Pratama', 'andi@university.ac.id', default_pwd_hash, '081200000002', 2),
            (3, '103052400071', 'Muhammad Randi Anggara', 'randi@student.ac.id', default_pwd_hash, '081200000003', 3),
            (4, '103052400075', 'Muflih Rafif Ibrahim', 'muflih@student.ac.id', default_pwd_hash, '081200000004', 3),
            (5, '103052400048', 'Muhamad Alexander', 'alex@student.ac.id', default_pwd_hash, '081200000005', 3),
            (6, '103052400078', "Chavanraja Raynor Ma'mur", 'chavan@student.ac.id', default_pwd_hash, '081200000006', 3),
            (7, '103052400089', 'Muhammad Nurchasan Ibrahimovic', 'nurchasan@student.ac.id', default_pwd_hash, '081200000007', 3),
            (8, '103052400027', 'Wijdanadam Rafifilmi Nadarosula', 'wijdan@student.ac.id', default_pwd_hash, '081200000008', 3),
            (9, 'KAP001', 'Prof. Dr. Hendra Wijaya', 'kaprodi@university.ac.id', default_pwd_hash, '081200000009', 4)
        ]
        cursor.executemany("INSERT INTO users(user_id, identity_number, full_name, email, password_hash, phone, role_id) VALUES (?, ?, ?, ?, ?, ?, ?);", users_data)

        # 5. Lecturers
        cursor.execute("INSERT INTO lecturers(lecturer_id, user_id, nip, study_program_id) VALUES (1, 2, 'D1001', 1);")

        # 6. Students
        students_data = [
            (1, 3, '103052400071', 1, 2024, 'DS-48-01'),
            (2, 4, '103052400075', 1, 2024, 'DS-48-01'),
            (3, 5, '103052400048', 1, 2024, 'DS-48-01'),
            (4, 6, '103052400078', 1, 2024, 'DS-48-01'),
            (5, 7, '103052400089', 1, 2024, 'DS-48-01'),
            (6, 8, '103052400027', 1, 2024, 'DS-48-01')
        ]
        cursor.executemany("INSERT INTO students(student_id, user_id, nim, study_program_id, cohort_year, current_class) VALUES (?, ?, ?, ?, ?, ?);", students_data)

        # 7. Courses
        cursor.execute("INSERT INTO courses(course_id, course_code, course_name, credits, study_program_id) VALUES (1, 'CDK3FAB3', 'Rekayasa Sistem Informasi', 3, 1);")

        # 8. Class Groups
        cursor.execute("INSERT INTO class_groups(class_id, class_code, class_name, period_id, capacity) VALUES (1, 'DS-48-01-RSI', 'Kelas RSI DS-48-01', 1, 40);")

        # 9. Rooms
        cursor.execute("INSERT INTO rooms(room_id, room_code, room_name, building, capacity, latitude, longitude) VALUES (1, 'KU3.01', 'Ruang Kuliah KU3.01', 'Gedung Kuliah Umum', 40, -6.9730000, 107.6300000);")

        # 10. Schedules
        cursor.execute("INSERT INTO schedules(schedule_id, course_id, lecturer_id, class_id, room_id, day_of_week, start_time, end_time) VALUES (1, 1, 1, 1, 1, 'MONDAY', '08:00:00', '10:30:00');")

        # 11. Class Enrollments
        cursor.executemany("INSERT INTO class_enrollments(class_id, student_id) VALUES (1, ?);", [(s_id,) for s_id in range(1, 7)])

        # 12. Meetings (6 Pertemuan)
        meetings_data = [
            (1, 1, 1, '2026-09-07', 'Pengenalan Rekayasa Sistem Informasi', 'COMPLETED'),
            (2, 1, 2, '2026-09-21', 'Requirement Elicitation', 'COMPLETED'),
            (3, 1, 3, '2026-10-05', 'Use Case dan SRS', 'COMPLETED'),
            (4, 1, 4, '2026-10-19', 'Pemodelan Proses', 'COMPLETED'),
            (5, 1, 5, '2026-11-02', 'Class Diagram dan ERD', 'COMPLETED'),
            (6, 1, 6, '2026-11-16', 'Desain Basis Data', 'COMPLETED')
        ]
        cursor.executemany("INSERT INTO meetings(meeting_id, schedule_id, meeting_number, meeting_date, topic, meeting_status) VALUES (?, ?, ?, ?, ?, ?);", meetings_data)

        # 13. Attendance Sessions
        sessions_data = [
            (1, 1, 1, 'DYNAMIC', 'QR-RSI-001', '2026-09-07 08:00:00', '2026-09-07 08:15:00', '2026-09-07 08:30:00', 1, -6.9730000, 107.6300000, 100, 'CLOSED', '2026-09-07 08:30:00'),
            (2, 2, 1, 'DYNAMIC', 'QR-RSI-002', '2026-09-21 08:00:00', '2026-09-21 08:15:00', '2026-09-21 08:30:00', 1, -6.9730000, 107.6300000, 100, 'CLOSED', '2026-09-21 08:30:00'),
            (3, 3, 1, 'DYNAMIC', 'QR-RSI-003', '2026-10-05 08:00:00', '2026-10-05 08:15:00', '2026-10-05 08:30:00', 1, -6.9730000, 107.6300000, 100, 'CLOSED', '2026-10-05 08:30:00'),
            (4, 4, 1, 'DYNAMIC', 'QR-RSI-004', '2026-10-19 08:00:00', '2026-10-19 08:15:00', '2026-10-19 08:30:00', 1, -6.9730000, 107.6300000, 100, 'CLOSED', '2026-10-19 08:30:00'),
            (5, 5, 1, 'DYNAMIC', 'QR-RSI-005', '2026-11-02 08:00:00', '2026-11-02 08:15:00', '2026-11-02 08:30:00', 1, -6.9730000, 107.6300000, 100, 'CLOSED', '2026-11-02 08:30:00'),
            (6, 6, 1, 'DYNAMIC', 'QR-RSI-006', '2026-11-16 08:00:00', '2026-11-16 08:15:00', '2026-11-16 08:30:00', 1, -6.9730000, 107.6300000, 100, 'CLOSED', '2026-11-16 08:30:00')
        ]
        cursor.executemany("INSERT INTO attendance_sessions(session_id, meeting_id, opened_by, qr_type, qr_token, start_at, late_after, expires_at, location_validation, latitude, longitude, radius_meters, session_status, closed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", sessions_data)

        # 14. Attendances (36 Transaksi Absensi)
        attendances_data = [
            (1, 1, '2026-09-07 08:05:10', 'PRESENT', 'QR', 28.5, 3),
            (1, 2, '2026-09-07 08:07:22', 'PRESENT', 'QR', 34.2, 4),
            (1, 3, '2026-09-07 08:16:03', 'LATE', 'QR', 42.0, 5),
            (1, 4, '2026-09-07 08:09:41', 'PRESENT', 'QR', 30.3, 6),
            (1, 5, '2026-09-07 08:11:00', 'PRESENT', 'QR', 25.4, 7),
            (1, 6, None, 'SICK', 'SUBMISSION', None, 2),

            (2, 1, '2026-09-21 08:04:10', 'PRESENT', 'QR', 21.5, 3),
            (2, 2, '2026-09-21 08:05:22', 'PRESENT', 'QR', 31.2, 4),
            (2, 3, '2026-09-21 08:06:03', 'PRESENT', 'QR', 40.0, 5),
            (2, 4, '2026-09-21 08:18:41', 'LATE', 'QR', 27.3, 6),
            (2, 5, None, 'PERMITTED', 'SUBMISSION', None, 2),
            (2, 6, '2026-09-21 08:10:00', 'PRESENT', 'QR', 29.4, 8),

            (3, 1, '2026-10-05 08:03:10', 'PRESENT', 'QR', 22.5, 3),
            (3, 2, '2026-10-05 08:17:22', 'LATE', 'QR', 35.2, 4),
            (3, 3, '2026-10-05 08:06:03', 'PRESENT', 'QR', 38.0, 5),
            (3, 4, '2026-10-05 08:08:41', 'PRESENT', 'QR', 24.3, 6),
            (3, 5, '2026-10-05 08:09:00', 'PRESENT', 'QR', 26.4, 7),
            (3, 6, None, 'ABSENT', 'MANUAL', None, 2),

            (4, 1, '2026-10-19 08:05:10', 'PRESENT', 'QR', 20.5, 3),
            (4, 2, '2026-10-19 08:07:22', 'PRESENT', 'QR', 36.2, 4),
            (4, 3, '2026-10-19 08:19:03', 'LATE', 'QR', 41.0, 5),
            (4, 4, '2026-10-19 08:08:41', 'PRESENT', 'QR', 32.3, 6),
            (4, 5, '2026-10-19 08:10:00', 'PRESENT', 'QR', 28.4, 7),
            (4, 6, '2026-10-19 08:12:00', 'PRESENT', 'QR', 33.4, 8),

            (5, 1, '2026-11-02 08:05:10', 'PRESENT', 'QR', 19.5, 3),
            (5, 2, '2026-11-02 08:07:22', 'PRESENT', 'QR', 30.2, 4),
            (5, 3, '2026-11-02 08:08:03', 'PRESENT', 'QR', 37.0, 5),
            (5, 4, None, 'SICK', 'SUBMISSION', None, 2),
            (5, 5, '2026-11-02 08:10:00', 'PRESENT', 'QR', 24.4, 7),
            (5, 6, '2026-11-02 08:16:00', 'LATE', 'QR', 31.4, 8),

            (6, 1, '2026-11-16 08:04:10', 'PRESENT', 'QR', 18.5, 3),
            (6, 2, '2026-11-16 08:05:22', 'PRESENT', 'QR', 29.2, 4),
            (6, 3, '2026-11-16 08:06:03', 'PRESENT', 'QR', 35.0, 5),
            (6, 4, '2026-11-16 08:07:41', 'PRESENT', 'QR', 25.3, 6),
            (6, 5, '2026-11-16 08:18:00', 'LATE', 'QR', 23.4, 7),
            (6, 6, None, 'ABSENT', 'MANUAL', None, 2)
        ]
        cursor.executemany("INSERT INTO attendances(session_id, student_id, attendance_time, attendance_status, recording_method, distance_meters, recorded_by) VALUES (?, ?, ?, ?, ?, ?, ?);", attendances_data)

        # 15. Leave submissions contoh (Izin & Sakit)
        cursor.execute("""
        INSERT INTO leave_submissions (student_id, meeting_id, submission_type, reason, document_path, submission_status, verified_by, verified_at, verification_note)
        VALUES (6, 1, 'SICK', 'Demam tinggi dan istirahat dokter', 'surat_dokter_6_1.pdf', 'APPROVED', 1, '2026-09-07 08:35:00', 'Disetujui berdasarkan surat dokter');
        """)
        cursor.execute("""
        INSERT INTO leave_submissions (student_id, meeting_id, submission_type, reason, document_path, submission_status, verified_by, verified_at, verification_note)
        VALUES (5, 2, 'PERMISSION', 'Mewakili universitas lomba sains data nasional', 'surat_dispensasi_5_2.pdf', 'APPROVED', 1, '2026-09-21 08:35:00', 'Disetujui dispensasi lomba');
        """)

        # 16. Activity logs awal
        cursor.execute("""
        INSERT INTO activity_logs (user_id, activity, module_name, entity_type, entity_id, activity_status)
        VALUES (1, 'Inisialisasi Sistem dan Data Master', 'System', 'SYSTEM', 1, 'SUCCESS');
        """)

        db.commit()
        print("[Database] Inisialisasi basis data selesai dan valid.")

    _ensure_extra_tables_sqlite(db)
    db.close()

def _ensure_extra_tables_sqlite(db):
    """Tabel tambahan yang juga dibuat pada database lama (migrasi ringan)."""
    db.execute('''
        CREATE TABLE IF NOT EXISTS attendance_percentage_overrides (
          override_id INTEGER PRIMARY KEY AUTOINCREMENT,
          student_id INTEGER NOT NULL,
          schedule_id INTEGER NOT NULL,
          percentage REAL NOT NULL,
          reason TEXT,
          updated_by INTEGER,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          UNIQUE (student_id, schedule_id),
          FOREIGN KEY (student_id) REFERENCES students(student_id),
          FOREIGN KEY (schedule_id) REFERENCES schedules(schedule_id),
          FOREIGN KEY (updated_by) REFERENCES users(user_id)
        )
    ''')
    db.commit()

def _ensure_extra_tables_mysql(app_config):
    import mysql.connector

    db = mysql.connector.connect(
        host=app_config.get('MYSQL_HOST', Config.MYSQL_HOST),
        port=app_config.get('MYSQL_PORT', Config.MYSQL_PORT),
        user=app_config.get('MYSQL_USER', Config.MYSQL_USER),
        password=app_config.get('MYSQL_PASSWORD', Config.MYSQL_PASSWORD),
        database=app_config.get('MYSQL_DATABASE', Config.MYSQL_DATABASE),
    )
    cursor = db.cursor()
    try:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS attendance_percentage_overrides (
              override_id INT AUTO_INCREMENT PRIMARY KEY,
              student_id INT NOT NULL,
              schedule_id INT NOT NULL,
              percentage DECIMAL(5,1) NOT NULL,
              reason VARCHAR(255),
              updated_by INT,
              updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
              UNIQUE KEY uq_override_student_schedule (student_id, schedule_id)
            )
        ''')
        # Pastikan akun demo Kaprodi tersedia (database hasil impor SQL tidak memuatnya)
        cursor.execute("SELECT role_id FROM roles WHERE role_name = 'KAPRODI'")
        kaprodi_role = cursor.fetchone()
        if not kaprodi_role:
            cursor.execute("INSERT INTO roles (role_name, description) VALUES ('KAPRODI', 'Pimpinan program studi')")
            kaprodi_role_id = cursor.lastrowid
        else:
            kaprodi_role_id = kaprodi_role[0]
        cursor.execute("SELECT user_id FROM users WHERE identity_number = 'KAP001' OR email = 'kaprodi@university.ac.id'")
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO users (identity_number, full_name, email, password_hash, role_id) VALUES (%s, %s, %s, %s, %s)",
                ('KAP001', 'Prof. Dr. Hendra Wijaya', 'kaprodi@university.ac.id',
                 generate_password_hash('password123'), kaprodi_role_id)
            )
            print("[Database] Akun Kaprodi KAP001 dibuat (password: password123).")
        db.commit()
    finally:
        cursor.close()
        db.close()

def _init_mysql_db(app_config):
    import mysql.connector

    db = mysql.connector.connect(
        host=app_config.get('MYSQL_HOST', Config.MYSQL_HOST),
        port=app_config.get('MYSQL_PORT', Config.MYSQL_PORT),
        user=app_config.get('MYSQL_USER', Config.MYSQL_USER),
        password=app_config.get('MYSQL_PASSWORD', Config.MYSQL_PASSWORD),
        database=app_config.get('MYSQL_DATABASE', Config.MYSQL_DATABASE),
    )
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT COUNT(*) AS table_count FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name = 'roles'"
        )
        if cursor.fetchone()['table_count']:
            return

        schema_path = os.path.join(
            Config.BASE_DIR, '103052400071_MUHAMMAD RANDI ANGGARA_DB SQL.sql'
        )
        with open(schema_path, encoding='utf-8') as schema_file:
            sql_source = schema_file.read()

        schema_source = sql_source.split('-- DATA MASTER', 1)[0]
        schema_statements = _split_sql_statements(schema_source)
        for statement in schema_statements:
            upper_statement = statement.lstrip().upper()
            if upper_statement.startswith(('DROP DATABASE', 'CREATE DATABASE', 'USE ')):
                continue
            cursor.execute(statement)

        seed_source = sql_source.split('-- DATA MASTER', 1)[1].split(
            '-- QUERY OPERASIONAL', 1
        )[0]
        for statement in _split_sql_statements(seed_source):
            cursor.execute(statement)

        default_password_hash = generate_password_hash('password123')
        cursor.execute('UPDATE users SET password_hash = %s', (default_password_hash,))
        cursor.execute(
            'SELECT user_id FROM users WHERE identity_number = %s',
            ('KAP001',)
        )
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO users "
                "(identity_number, full_name, email, password_hash, role_id) "
                "VALUES (%s, %s, %s, %s, "
                "(SELECT role_id FROM roles WHERE role_name = 'KAPRODI'))",
                ('KAP001', 'Prof. Dr. Hendra Wijaya', 'kaprodi@university.ac.id',
                 default_password_hash)
            )
        db.commit()
        print("[Database] Skema MySQL dan data demo berhasil diinisialisasi.")
    except Exception:
        db.rollback()
        raise
    finally:
        cursor.close()
        db.close()

def _split_sql_statements(sql_source):
    lines = (
        line for line in sql_source.splitlines()
        if not line.lstrip().startswith('--')
    )
    return [
        statement.strip()
        for statement in '\n'.join(lines).split(';')
        if statement.strip()
    ]

