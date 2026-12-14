from flask import Blueprint, render_template, request, flash, redirect, url_for, session, send_file, Response
from app.blueprints.auth import role_required
from app.database import query_db
from app.services.attendance_service import (
    open_session, close_session, cancel_session, correct_attendance,
    manual_record_attendance, get_realtime_session_attendance
)
from app.services.leave_service import get_submissions_for_lecturer, verify_leave
from app.services.academic_service import get_meetings_by_schedule, create_meeting
from app.services.report_service import (
    get_dashboard_stats, get_class_recap, export_class_recap_excel, export_class_recap_csv,
    get_attendance_percentage_overview
)
from app.config import Config

dosen_bp = Blueprint('dosen', __name__, url_prefix='/dosen')

@dosen_bp.route('/dashboard')
@role_required('DOSEN')
def dashboard():
    user_id = session['user_id']
    stats = get_dashboard_stats('DOSEN', user_id)
    return render_template('dosen/dashboard.html', stats=stats)

@dosen_bp.route('/jadwal')
@role_required('DOSEN')
def jadwal():
    lecturer = query_db("SELECT lecturer_id FROM lecturers WHERE user_id = ?", (session['user_id'],), one=True)
    schedules = query_db('''
        SELECT s.*, c.course_code, c.course_name, c.credits, cg.class_code, cg.class_name, r.room_code, r.building,
               (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id = s.class_id AND ce.status = 'ACTIVE') as student_count,
               (SELECT COUNT(*) FROM meetings m WHERE m.schedule_id = s.schedule_id) as meeting_count
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        WHERE s.lecturer_id = ?
        ORDER BY s.day_of_week, s.start_time
    ''', (lecturer['lecturer_id'],) if lecturer else (0,))
    return render_template('dosen/jadwal.html', schedules=schedules)

@dosen_bp.route('/pertemuan/<int:schedule_id>', methods=['GET', 'POST'])
@role_required('DOSEN')
def pertemuan(schedule_id):
    if request.method == 'POST':
        meeting_number = request.form.get('meeting_number')
        meeting_date = request.form.get('meeting_date')
        topic = request.form.get('topic')
        success, msg = create_meeting(session['user_id'], schedule_id, meeting_number, meeting_date, topic)
        flash(msg, "success" if success else "danger")

    schedule = query_db('''
        SELECT s.*, c.course_code, c.course_name, cg.class_code, cg.class_name, r.room_code
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        WHERE s.schedule_id = ?
    ''', (schedule_id,), one=True)

    meetings = get_meetings_by_schedule(schedule_id)
    return render_template('dosen/pertemuan.html', schedule=schedule, meetings=meetings)

@dosen_bp.route('/sesi/buka/<int:meeting_id>', methods=['GET', 'POST'])
@role_required('DOSEN')
def sesi_buka(meeting_id):
    """UC-04 & FR-04: Membuka sesi absensi perkuliahan."""
    meeting = query_db('''
        SELECT m.*, c.course_name, cg.class_code, r.room_code
        FROM meetings m
        JOIN schedules s ON m.schedule_id = s.schedule_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        WHERE m.meeting_id = ?
    ''', (meeting_id,), one=True)

    if request.method == 'POST':
        qr_type = request.form.get('qr_type', 'DYNAMIC')
        duration = int(request.form.get('duration_minutes', 30))
        late_threshold = int(request.form.get('late_minutes', 15))
        success, msg, session_id = open_session(
            meeting_id, session['user_id'], qr_type, duration, late_threshold
        )
        flash(msg, "success" if success else "danger")
        if success:
            return redirect(url_for('dosen.qr_display', session_id=session_id))

    return render_template('dosen/sesi_buka.html', meeting=meeting)

@dosen_bp.route('/sesi/qr-display/<int:session_id>')
@dosen_bp.route('/qr-display/<int:session_id>')
@role_required('DOSEN')
def qr_display(session_id):
    """Halaman Proyektor QR Code Dinamis."""
    session_data = query_db('''
        SELECT s.*, m.meeting_number, m.topic, c.course_code, c.course_name, cg.class_code, r.room_code
        FROM attendance_sessions s
        JOIN meetings m ON s.meeting_id = m.meeting_id
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        JOIN courses c ON sc.course_id = c.course_id
        JOIN class_groups cg ON sc.class_id = cg.class_id
        JOIN rooms r ON sc.room_id = r.room_id
        WHERE s.session_id = ?
    ''', (session_id,), one=True)

    if not session_data:
        flash("Sesi tidak ditemukan.", "danger")
        return redirect(url_for('dosen.jadwal'))

    return render_template('dosen/qr_display.html', s=session_data)

@dosen_bp.route('/sesi/tutup/<int:session_id>', methods=['POST'])
@role_required('DOSEN')
def sesi_tutup(session_id):
    """UC-06: Menutup sesi absensi."""
    success, msg = close_session(session_id, session['user_id'])
    flash(msg, "success" if success else "danger")
    return redirect(url_for('dosen.realtime', session_id=session_id))

@dosen_bp.route('/sesi/batalkan/<int:session_id>', methods=['POST'])
@role_required('DOSEN')
def sesi_batalkan(session_id):
    """UC-06: Membatalkan sesi absensi."""
    reason = request.form.get('cancellation_reason', 'Dibatalkan oleh dosen')
    success, msg = cancel_session(session_id, session['user_id'], reason)
    flash(msg, "info" if success else "danger")
    return redirect(url_for('dosen.jadwal'))

@dosen_bp.route('/realtime/<int:session_id>', methods=['GET', 'POST'])
@role_required('DOSEN')
def realtime(session_id):
    """UC-07 & FR-07: Pemantauan kehadiran mahasiswa secara real-time."""
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'manual_attendance':
            student_id = request.form.get('student_id')
            status = request.form.get('status')
            notes = request.form.get('notes', 'Pencatatan manual')
            success, msg = manual_record_attendance(session['user_id'], session_id, student_id, status, notes)
            flash(msg, "success" if success else "danger")
        elif action == 'koreksi':
            att_id = request.form.get('attendance_id')
            new_status = request.form.get('new_status')
            reason = request.form.get('reason')
            success, msg = correct_attendance(session['user_id'], att_id, new_status, reason)
            flash(msg, "success" if success else "danger")

    data = get_realtime_session_attendance(session_id)
    if not data:
        flash("Sesi tidak ditemukan.", "danger")
        return redirect(url_for('dosen.jadwal'))

    return render_template('dosen/realtime.html', data=data)

@dosen_bp.route('/verifikasi-izin', methods=['GET', 'POST'])
@role_required('DOSEN')
def verifikasi_izin():
    """UC-10 & FR-10: Verifikasi pengajuan izin dan sakit mahasiswa."""
    if request.method == 'POST':
        sub_id = request.form.get('submission_id')
        decision = request.form.get('decision')
        note = request.form.get('verification_note', '')
        success, msg = verify_leave(session['user_id'], sub_id, decision, note)
        flash(msg, "success" if success else "danger")

    submissions = get_submissions_for_lecturer(session['user_id'])
    return render_template('dosen/verifikasi_izin.html', submissions=submissions)

@dosen_bp.route('/mahasiswa-kritis')
@role_required('DOSEN')
def mahasiswa_kritis():
    """Daftar mahasiswa di kelas dosen yang kehadirannya di bawah ambang batas (kategori merah)."""
    lecturer = query_db("SELECT lecturer_id FROM lecturers WHERE user_id = ?", (session['user_id'],), one=True)
    rows = []
    if lecturer:
        rows = [r for r in get_attendance_percentage_overview(lecturer_id=lecturer['lecturer_id']) if r['is_warning']]
        rows.sort(key=lambda r: r['percentage'])
    return render_template('dosen/mahasiswa_kritis.html', rows=rows,
                           min_percentage=Config.MIN_ATTENDANCE_PERCENTAGE)

@dosen_bp.route('/rekap/<int:class_id>')
@role_required('DOSEN')
def rekap(class_id):
    """UC-15: Rekapitulasi absensi kelas."""
    recap = get_class_recap(class_id)
    return render_template('dosen/rekap.html', recap=recap)

@dosen_bp.route('/rekap/<int:class_id>/export/excel')
@role_required('DOSEN', 'ADMIN', 'KAPRODI')
def export_excel(class_id):
    """UC-17: Ekspor rekapitulasi ke Excel."""
    output = export_class_recap_excel(class_id)
    if not output:
        flash("Gagal mengekspor laporan.", "danger")
        return redirect(url_for('dosen.jadwal'))
    return send_file(
        output,
        download_name=f"Rekap_Absensi_Kelas_{class_id}.xlsx",
        as_attachment=True,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@dosen_bp.route('/rekap/<int:class_id>/export/csv')
@role_required('DOSEN', 'ADMIN', 'KAPRODI')
def export_csv(class_id):
    """UC-17: Ekspor rekapitulasi ke CSV."""
    csv_data = export_class_recap_csv(class_id)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename=Rekap_Absensi_Kelas_{class_id}.csv"}
    )
