from flask import Blueprint, render_template, request, flash, redirect, url_for, session
from app.blueprints.auth import role_required
from app.database import query_db
from app.services.attendance_service import record_attendance_via_qr
from app.services.leave_service import submit_leave, get_submissions_for_student
from app.services.report_service import get_student_course_attendance

mahasiswa_bp = Blueprint('mahasiswa', __name__, url_prefix='/mahasiswa')

@mahasiswa_bp.route('/dashboard')
@role_required('MAHASISWA')
def dashboard():
    user_id = session['user_id']
    att_data = get_student_course_attendance(user_id)
    
    # Ambil jadwal aktif hari ini
    today_schedules = query_db('''
        SELECT s.*, c.course_code, c.course_name, c.credits, r.room_code, r.building,
               u.full_name as lecturer_name, cg.class_code,
               (SELECT sess.session_id FROM meetings m 
                JOIN attendance_sessions sess ON m.meeting_id = sess.meeting_id
                WHERE m.schedule_id = s.schedule_id AND sess.session_status = 'ACTIVE' LIMIT 1) as active_session_id
        FROM class_enrollments ce
        JOIN students st ON ce.student_id = st.student_id
        JOIN schedules s ON ce.class_id = s.class_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        WHERE st.user_id = ?
        ORDER BY s.day_of_week, s.start_time
    ''', (user_id,))

    return render_template('mahasiswa/dashboard.html', att_data=att_data, schedules=today_schedules)

@mahasiswa_bp.route('/jadwal')
@role_required('MAHASISWA')
def jadwal():
    user_id = session['user_id']
    schedules = query_db('''
        SELECT s.*, c.course_code, c.course_name, c.credits, r.room_code, r.building,
               u.full_name as lecturer_name, cg.class_code, cg.class_name
        FROM class_enrollments ce
        JOIN students st ON ce.student_id = st.student_id
        JOIN schedules s ON ce.class_id = s.class_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        WHERE st.user_id = ?
        ORDER BY CASE s.day_of_week
            WHEN 'MONDAY' THEN 1
            WHEN 'TUESDAY' THEN 2
            WHEN 'WEDNESDAY' THEN 3
            WHEN 'THURSDAY' THEN 4
            WHEN 'FRIDAY' THEN 5
            WHEN 'SATURDAY' THEN 6
            ELSE 7 END, s.start_time
    ''', (user_id,))
    return render_template('mahasiswa/jadwal.html', schedules=schedules)

@mahasiswa_bp.route('/scan', methods=['GET', 'POST'])
@role_required('MAHASISWA')
def scan():
    """UC-05: Antarmuka pemindaian QR Code dan input token alternatif."""
    if request.method == 'POST':
        token = request.form.get('qr_token', '').strip()
        success, msg, data = record_attendance_via_qr(session['user_id'], token)
        if success:
            flash(msg, "success")
            return redirect(url_for('mahasiswa.riwayat'))
        else:
            flash(msg, "danger")

    return render_template('mahasiswa/scan.html')

@mahasiswa_bp.route('/riwayat')
@role_required('MAHASISWA')
def riwayat():
    """UC-11: Melihat riwayat absensi dan persentase kehadiran per mata kuliah."""
    user_id = session['user_id']
    att_data = get_student_course_attendance(user_id)
    return render_template('mahasiswa/riwayat.html', att_data=att_data)

@mahasiswa_bp.route('/izin', methods=['GET', 'POST'])
@role_required('MAHASISWA')
def izin():
    """UC-09: Pengajuan izin atau sakit beserta upload dokumen pendukung."""
    user_id = session['user_id']
    if request.method == 'POST':
        meeting_id = request.form.get('meeting_id')
        sub_type = request.form.get('submission_type')
        reason = request.form.get('reason', '')
        doc_file = request.files.get('document')

        success, msg = submit_leave(user_id, meeting_id, sub_type, reason, doc_file)
        flash(msg, "success" if success else "danger")
        if success:
            return redirect(url_for('mahasiswa.izin'))

    submissions = get_submissions_for_student(user_id)

    # Ambil daftar pertemuan yang bisa diajukan izin/sakit
    meetings = query_db('''
        SELECT m.meeting_id, m.meeting_number, m.meeting_date, m.topic, c.course_name, cg.class_code
        FROM class_enrollments ce
        JOIN students st ON ce.student_id = st.student_id
        JOIN schedules s ON ce.class_id = s.class_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN meetings m ON s.schedule_id = m.schedule_id
        WHERE st.user_id = ?
        ORDER BY m.meeting_date DESC
    ''', (user_id,))

    return render_template('mahasiswa/izin.html', submissions=submissions, meetings=meetings)

