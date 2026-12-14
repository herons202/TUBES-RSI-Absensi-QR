from flask import Blueprint, render_template, request, flash, redirect, url_for, session
from app.blueprints.auth import role_required
from app.database import query_db
from app.services.academic_service import (
    get_all_users, create_user, toggle_user_status,
    get_academic_summary, create_course, create_class_group,
    get_all_schedules, create_schedule
)
from app.services.auth_service import reset_password
from app.services.report_service import (
    get_dashboard_stats, get_schedule_plotting_dss,
    get_attendance_percentage_overview, set_percentage_override, clear_percentage_override
)
from app.config import Config

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

@admin_bp.route('/dashboard')
@role_required('ADMIN')
def dashboard():
    stats = get_dashboard_stats('ADMIN', session['user_id'])
    return render_template('admin/dashboard.html', stats=stats)

@admin_bp.route('/users', methods=['GET', 'POST'])
@role_required('ADMIN')
def users():
    """UC-12 & FR-12: Mengelola Data Pengguna."""
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'create_user':
            ident = request.form.get('identity_number', '').strip()
            name = request.form.get('full_name', '').strip()
            email = request.form.get('email', '').strip()
            phone = request.form.get('phone', '').strip()
            role_id = int(request.form.get('role_id'))
            extra = {
                'study_program_id': int(request.form.get('study_program_id', 1)),
                'cohort_year': int(request.form.get('cohort_year', 2024)),
                'current_class': request.form.get('current_class', 'DS-48-01')
            }
            success, msg = create_user(session['user_id'], ident, name, email, phone, role_id, extra)
            flash(msg, "success" if success else "danger")
        elif action == 'toggle_status':
            target_id = request.form.get('target_user_id')
            success, msg = toggle_user_status(session['user_id'], target_id)
            flash(msg, "success" if success else "danger")
        elif action == 'reset_password':
            ident = request.form.get('identity_number')
            success, msg = reset_password(ident, "password123")
            flash(msg, "success" if success else "danger")

    users_list = get_all_users()
    roles = query_db("SELECT * FROM roles ORDER BY role_id ASC")
    programs = query_db("SELECT * FROM study_programs WHERE is_active = 1")
    return render_template('admin/users.html', users=users_list, roles=roles, programs=programs)

@admin_bp.route('/akademik', methods=['GET', 'POST'])
@role_required('ADMIN')
def akademik():
    """UC-13 & FR-13: Mengelola Data Akademik."""
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'create_course':
            code = request.form.get('course_code')
            name = request.form.get('course_name')
            sks = int(request.form.get('credits', 3))
            prog_id = int(request.form.get('study_program_id', 1))
            success, msg = create_course(session['user_id'], code, name, sks, prog_id)
            flash(msg, "success" if success else "danger")
        elif action == 'create_class':
            code = request.form.get('class_code')
            name = request.form.get('class_name')
            pid = int(request.form.get('period_id', 1))
            cap = int(request.form.get('capacity', 40))
            success, msg = create_class_group(session['user_id'], code, name, pid, cap)
            flash(msg, "success" if success else "danger")

    data = get_academic_summary()
    return render_template('admin/akademik.html', data=data)

@admin_bp.route('/jadwal', methods=['GET', 'POST'])
@role_required('ADMIN')
def jadwal():
    """UC-14 & FR-14: Mengelola Jadwal dan Pemeriksaan Bentrok."""
    if request.method == 'POST':
        course_id = int(request.form.get('course_id'))
        lecturer_id = int(request.form.get('lecturer_id'))
        class_id = int(request.form.get('class_id'))
        room_id = int(request.form.get('room_id'))
        day = request.form.get('day_of_week')
        start = request.form.get('start_time')
        end = request.form.get('end_time')

        success, msg = create_schedule(session['user_id'], course_id, lecturer_id, class_id, room_id, day, start, end)
        flash(msg, "success" if success else "danger")

    schedules = get_all_schedules()
    courses = query_db("SELECT * FROM courses WHERE is_active = 1")
    lecturers = query_db("SELECT l.lecturer_id, l.nip, u.full_name FROM lecturers l JOIN users u ON l.user_id = u.user_id")
    classes = query_db("SELECT * FROM class_groups")
    rooms = query_db("SELECT * FROM rooms WHERE is_active = 1")

    return render_template('admin/jadwal.html', schedules=schedules, courses=courses, lecturers=lecturers, classes=classes, rooms=rooms)

@admin_bp.route('/persentase-absensi', methods=['GET', 'POST'])
@role_required('ADMIN')
def persentase_absensi():
    """Admin mengubah persentase kehadiran mahasiswa per mata kuliah secara manual."""
    schedule_id = request.args.get('schedule_id', type=int)
    keyword = request.args.get('q', '').strip()

    if request.method == 'POST':
        action = request.form.get('action')
        student_id = request.form.get('student_id', type=int)
        target_schedule = request.form.get('schedule_id', type=int)
        if not student_id or not target_schedule:
            flash("Data mahasiswa atau jadwal tidak valid.", "danger")
        elif action == 'set':
            reason = request.form.get('reason', '').strip() or None
            success, msg = set_percentage_override(
                session['user_id'], student_id, target_schedule, request.form.get('percentage'), reason
            )
            flash(msg, "success" if success else "danger")
        elif action == 'reset':
            success, msg = clear_percentage_override(session['user_id'], student_id, target_schedule)
            flash(msg, "success" if success else "danger")
        return redirect(url_for('admin.persentase_absensi', schedule_id=schedule_id, q=keyword or None))

    rows = get_attendance_percentage_overview(schedule_id=schedule_id, keyword=keyword or None)
    schedules = query_db('''
        SELECT s.schedule_id, c.course_code, c.course_name, cg.class_code
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        ORDER BY c.course_code, cg.class_code
    ''')
    return render_template('admin/persentase_absensi.html', rows=rows, schedules=schedules,
                           selected_schedule=schedule_id, keyword=keyword,
                           min_percentage=Config.MIN_ATTENDANCE_PERCENTAGE)

@admin_bp.route('/plotting-jadwal')
@role_required('ADMIN')
def plotting_jadwal():
    """Visualisasi & Pendukung Keputusan (DSS) Plotting Jadwal Perkuliahan."""
    room_id = request.args.get('room_id', type=int)
    lecturer_id = request.args.get('lecturer_id', type=int)
    dss_data = get_schedule_plotting_dss(room_id=room_id, lecturer_id=lecturer_id)
    return render_template('admin/plotting_jadwal.html', dss=dss_data)

@admin_bp.route('/hak-akses')
@role_required('ADMIN')
def hak_akses():
    """UC-18 & FR-18: Mengelola Hak Akses (Role-Based Access Control)."""
    roles = query_db("SELECT * FROM roles ORDER BY role_id ASC")
    # Matriks perizinan sistem
    matrix = [
        {"feature": "Login & Kelola Profil Mandiri", "admin": True, "dosen": True, "mahasiswa": True, "kaprodi": True},
        {"feature": "Pindai Presensi via QR Code", "admin": False, "dosen": False, "mahasiswa": True, "kaprodi": False},
        {"feature": "Buka / Tutup Sesi & Buat QR Code", "admin": False, "dosen": True, "mahasiswa": False, "kaprodi": False},
        {"feature": "Input Absensi Manual & Koreksi Status", "admin": True, "dosen": True, "mahasiswa": False, "kaprodi": False},
        {"feature": "Ubah Persentase Kehadiran Mahasiswa", "admin": True, "dosen": False, "mahasiswa": False, "kaprodi": False},
        {"feature": "Pengajuan Izin / Sakit", "admin": False, "dosen": False, "mahasiswa": True, "kaprodi": False},
        {"feature": "Verifikasi Pengajuan Izin / Sakit", "admin": False, "dosen": True, "mahasiswa": False, "kaprodi": False},
        {"feature": "Kelola Data Pengguna (CRUD Akun)", "admin": True, "dosen": False, "mahasiswa": False, "kaprodi": False},
        {"feature": "Kelola Data Akademik & Jadwal", "admin": True, "dosen": False, "mahasiswa": False, "kaprodi": False},
        {"feature": "Lihat Log Audit Aktivitas Sistem", "admin": True, "dosen": False, "mahasiswa": False, "kaprodi": False},
        {"feature": "Dashboard Analitik & Rekap Prodi", "admin": True, "dosen": False, "mahasiswa": False, "kaprodi": True},
        {"feature": "Ekspor Laporan (Excel / CSV / Cetak)", "admin": True, "dosen": True, "mahasiswa": False, "kaprodi": True},
    ]
    return render_template('admin/hak_akses.html', roles=roles, matrix=matrix)

@admin_bp.route('/logs')
@role_required('ADMIN')
def logs():
    """UC-19 & FR-19: Melihat Log Aktivitas Sistem (Audit Trail)."""
    module = request.args.get('module')
    status = request.args.get('status')
    
    where_clauses = []
    params = []
    if module:
        where_clauses.append("l.module_name = ?")
        params.append(module)
    if status:
        where_clauses.append("l.activity_status = ?")
        params.append(status)

    where_str = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    logs_list = query_db(f'''
        SELECT l.*, u.identity_number, u.full_name, r.role_name
        FROM activity_logs l
        LEFT JOIN users u ON l.user_id = u.user_id
        LEFT JOIN roles r ON u.role_id = r.role_id
        {where_str}
        ORDER BY l.log_id DESC
        LIMIT 100
    ''', params)

    modules = query_db("SELECT DISTINCT module_name FROM activity_logs")
    return render_template('admin/logs.html', logs=logs_list, modules=modules)

