import os
import uuid
from werkzeug.utils import secure_filename
from app.config import Config
from app.database import query_db, execute_db
from app.services.audit_service import log_activity
from datetime import datetime

def submit_leave(student_user_id, meeting_id, submission_type, reason, file_storage=None):
    """
    UC-09 & FR-09: Mahasiswa mengajukan izin atau sakit dengan bukti dokumen.
    """
    student = query_db("SELECT * FROM students WHERE user_id = ?", (student_user_id,), one=True)
    if not student:
        return False, "Profil mahasiswa tidak ditemukan."

    meeting = query_db('''
        SELECT m.*, sc.class_id, c.course_name 
        FROM meetings m
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        JOIN courses c ON sc.course_id = c.course_id
        WHERE m.meeting_id = ?
    ''', (meeting_id,), one=True)

    if not meeting:
        return False, "Data pertemuan perkuliahan tidak ditemukan."

    # Pastikan terdaftar di kelas (BR-03)
    enrollment = query_db(
        "SELECT * FROM class_enrollments WHERE class_id = ? AND student_id = ? AND status = 'ACTIVE'",
        (meeting['class_id'], student['student_id']),
        one=True
    )
    if not enrollment:
        return False, "Anda tidak terdaftar sebagai peserta kelas pada perkuliahan ini."

    # Cek duplikasi pengajuan untuk pertemuan yang sama
    existing = query_db(
        "SELECT * FROM leave_submissions WHERE student_id = ? AND meeting_id = ?",
        (student['student_id'], meeting_id),
        one=True
    )
    if existing:
        return False, f"Anda telah membuat pengajuan untuk pertemuan ini (Status: {existing['submission_status']})."

    # Simpan file dokumen pendukung (surat dokter / dispensasi)
    doc_filename = None
    if file_storage and file_storage.filename:
        ext = file_storage.filename.rsplit('.', 1)[-1].lower() if '.' in file_storage.filename else ''
        if ext not in Config.ALLOWED_EXTENSIONS:
            return False, f"Format berkas tidak didukung. Gunakan: {', '.join(Config.ALLOWED_EXTENSIONS)}"
        
        safe_name = f"doc_{student['nim']}_m{meeting_id}_{uuid.uuid4().hex[:6]}.{ext}"
        os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
        file_path = os.path.join(Config.UPLOAD_FOLDER, safe_name)
        file_storage.save(file_path)
        doc_filename = safe_name

    submission_id = execute_db('''
        INSERT INTO leave_submissions (
            student_id, meeting_id, submission_type, reason, document_path, submission_status
        ) VALUES (?, ?, ?, ?, ?, 'PENDING')
    ''', (student['student_id'], meeting_id, submission_type, reason.strip(), doc_filename))

    log_activity(student_user_id, f"Mengajukan {submission_type} pertemuan {meeting['meeting_number']}", "Leave", "SUBMISSION", submission_id)
    return True, "Pengajuan izin/sakit berhasil dikirim dan menunggu verifikasi dosen."

def verify_leave(lecturer_user_id, submission_id, decision, note=""):
    """
    UC-10 & FR-10: Dosen memverifikasi (menyetujui/menolak) pengajuan izin/sakit.
    Jika disetujui, status kehadiran otomatis diperbarui menjadi PERMITTED atau SICK (BR-07).
    """
    lecturer = query_db("SELECT lecturer_id FROM lecturers WHERE user_id = ?", (lecturer_user_id,), one=True)
    if not lecturer:
        return False, "Hanya dosen yang berwenang memverifikasi pengajuan."

    sub = query_db('''
        SELECT ls.*, m.schedule_id, m.meeting_number, s.lecturer_id, st.nim, u.full_name
        FROM leave_submissions ls
        JOIN meetings m ON ls.meeting_id = m.meeting_id
        JOIN schedules s ON m.schedule_id = s.schedule_id
        JOIN students st ON ls.student_id = st.student_id
        JOIN users u ON st.user_id = u.user_id
        WHERE ls.submission_id = ?
    ''', (submission_id,), one=True)

    if not sub:
        return False, "Pengajuan tidak ditemukan."

    if sub['lecturer_id'] != lecturer['lecturer_id']:
        return False, "Anda bukan dosen pengampu untuk pertemuan ini."

    new_status = 'APPROVED' if decision.upper() == 'APPROVED' else 'REJECTED'
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    execute_db('''
        UPDATE leave_submissions 
        SET submission_status = ?, verified_by = ?, verified_at = ?, verification_note = ?
        WHERE submission_id = ?
    ''', (new_status, lecturer['lecturer_id'], now_str, note.strip(), submission_id))

    # Jika disetujui, update/insert ke tabel attendances
    if new_status == 'APPROVED':
        att_status = 'SICK' if sub['submission_type'] == 'SICK' else 'PERMITTED'
        # Cari sesi absensi untuk pertemuan ini
        session = query_db("SELECT session_id FROM attendance_sessions WHERE meeting_id = ?", (sub['meeting_id'],), one=True)
        if not session:
            # Buat sesi virtual jika belum ada agar data absensi tetap tersambung
            session_id = execute_db('''
                INSERT INTO attendance_sessions (meeting_id, opened_by, qr_type, qr_token, start_at, late_after, expires_at, session_status)
                VALUES (?, ?, 'STATIC', ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'CLOSED')
            ''', (sub['meeting_id'], lecturer['lecturer_id'], f"TOKEN-AUTO-{uuid.uuid4().hex[:6]}"))
        else:
            session_id = session['session_id']

        existing_att = query_db("SELECT attendance_id FROM attendances WHERE session_id = ? AND student_id = ?", (session_id, sub['student_id']), one=True)
        if existing_att:
            execute_db('''
                UPDATE attendances 
                SET attendance_status = ?, recording_method = 'SUBMISSION', notes = ?, recorded_by = ?, updated_at = CURRENT_TIMESTAMP
                WHERE attendance_id = ?
            ''', (att_status, f"Pengajuan disetujui: {note}", lecturer_user_id, existing_att['attendance_id']))
        else:
            execute_db('''
                INSERT INTO attendances (session_id, student_id, attendance_time, attendance_status, recording_method, notes, recorded_by)
                VALUES (?, ?, ?, ?, 'SUBMISSION', ?, ?)
            ''', (session_id, sub['student_id'], now_str, att_status, f"Pengajuan disetujui: {note}", lecturer_user_id))

    log_activity(lecturer_user_id, f"Verifikasi pengajuan {sub['nim']} status {new_status}", "Leave", "SUBMISSION", submission_id)
    return True, f"Pengajuan berhasil diproses dengan status: {new_status}."

def get_submissions_for_student(student_user_id):
    """Mengambil riwayat pengajuan izin/sakit mahasiswa."""
    return query_db('''
        SELECT ls.*, m.meeting_number, m.meeting_date, m.topic, c.course_name, c.course_code
        FROM leave_submissions ls
        JOIN students st ON ls.student_id = st.student_id
        JOIN meetings m ON ls.meeting_id = m.meeting_id
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        JOIN courses c ON sc.course_id = c.course_id
        WHERE st.user_id = ?
        ORDER BY ls.submitted_at DESC
    ''', (student_user_id,))

def get_submissions_for_lecturer(lecturer_user_id):
    """Mengambil daftar pengajuan izin/sakit untuk kelas yang diampu dosen."""
    return query_db('''
        SELECT ls.*, m.meeting_number, m.meeting_date, m.topic, c.course_name, c.course_code,
               cg.class_code, st.nim, u.full_name
        FROM leave_submissions ls
        JOIN meetings m ON ls.meeting_id = m.meeting_id
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        JOIN courses c ON sc.course_id = c.course_id
        JOIN class_groups cg ON sc.class_id = cg.class_id
        JOIN lecturers l ON sc.lecturer_id = l.lecturer_id
        JOIN students st ON ls.student_id = st.student_id
        JOIN users u ON st.user_id = u.user_id
        WHERE l.user_id = ?
        ORDER BY CASE WHEN ls.submission_status = 'PENDING' THEN 1 ELSE 2 END, ls.submitted_at DESC
    ''', (lecturer_user_id,))

