import uuid
from datetime import datetime, timedelta
from app.database import query_db, execute_db
from app.services.audit_service import log_activity

def _parse_datetime(value):
    if isinstance(value, datetime):
        return value
    return datetime.strptime(str(value).split('.')[0], '%Y-%m-%d %H:%M:%S')

def open_session(meeting_id, lecturer_user_id, qr_type='DYNAMIC', duration_minutes=30, late_minutes=15):
    """
    UC-04 & FR-04: Dosen membuka sesi absensi perkuliahan dan menghasilkan QR Code.
    """
    lecturer = query_db("SELECT lecturer_id FROM lecturers WHERE user_id = ?", (lecturer_user_id,), one=True)
    if not lecturer:
        return False, "Hanya dosen yang berwenang membuka sesi absensi.", None

    meeting = query_db('''
        SELECT m.*, s.lecturer_id, s.room_id
        FROM meetings m
        JOIN schedules s ON m.schedule_id = s.schedule_id
        WHERE m.meeting_id = ?
    ''', (meeting_id,), one=True)

    if not meeting:
        return False, "Data pertemuan tidak ditemukan.", None

    if meeting['lecturer_id'] != lecturer['lecturer_id']:
        return False, "Anda bukan dosen pengampu untuk jadwal perkuliahan ini.", None

    # Periksa apakah sudah ada sesi untuk pertemuan ini
    existing = query_db("SELECT * FROM attendance_sessions WHERE meeting_id = ?", (meeting_id,), one=True)
    if existing and existing['session_status'] == 'ACTIVE':
        return True, "Sesi absensi untuk pertemuan ini sudah aktif.", existing['session_id']

    now = datetime.now()
    late_after = now + timedelta(minutes=int(late_minutes))
    expires_at = now + timedelta(minutes=int(duration_minutes))
    token = f"QR-RSI-{uuid.uuid4().hex[:8].upper()}"

    if existing:
        execute_db('''
            UPDATE attendance_sessions 
            SET opened_by = ?, qr_type = ?, qr_token = ?, start_at = ?, late_after = ?, expires_at = ?,
                location_validation = 0, latitude = NULL, longitude = NULL, radius_meters = NULL, session_status = 'ACTIVE', closed_at = NULL
            WHERE session_id = ?
        ''', (
            lecturer['lecturer_id'], qr_type, token,
            now.strftime('%Y-%m-%d %H:%M:%S'),
            late_after.strftime('%Y-%m-%d %H:%M:%S'),
            expires_at.strftime('%Y-%m-%d %H:%M:%S'),
            existing['session_id']
        ))
        session_id = existing['session_id']
    else:
        session_id = execute_db('''
            INSERT INTO attendance_sessions (
                meeting_id, opened_by, qr_type, qr_token, start_at, late_after, expires_at,
                location_validation, latitude, longitude, radius_meters, session_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, NULL, 'ACTIVE')
        ''', (
            meeting_id, lecturer['lecturer_id'], qr_type, token,
            now.strftime('%Y-%m-%d %H:%M:%S'),
            late_after.strftime('%Y-%m-%d %H:%M:%S'),
            expires_at.strftime('%Y-%m-%d %H:%M:%S')
        ))

    execute_db("UPDATE meetings SET meeting_status = 'ONGOING' WHERE meeting_id = ?", (meeting_id,))
    log_activity(lecturer_user_id, f"Membuka sesi absensi pertemuan {meeting['meeting_number']}", "Attendance", "SESSION", session_id)
    return True, "Sesi absensi berhasil dibuka.", session_id

def refresh_qr_token(session_id, lecturer_user_id):
    """BR-12: Refresh token QR dinamis agar token lama tidak berlaku."""
    session = query_db("SELECT * FROM attendance_sessions WHERE session_id = ?", (session_id,), one=True)
    if not session or session['session_status'] != 'ACTIVE':
        return False, "Sesi tidak aktif atau tidak ditemukan.", None

    new_token = f"QR-RSI-{uuid.uuid4().hex[:8].upper()}"
    execute_db("UPDATE attendance_sessions SET qr_token = ? WHERE session_id = ?", (new_token, session_id))
    return True, "Token QR dinamis diperbarui.", new_token

def close_session(session_id, lecturer_user_id):
    """
    UC-06 & FR-06: Menutup sesi absensi perkuliahan.
    Mahasiswa terdaftar yang belum hadir otomatis tercatat sebagai ALPA (ABSENT).
    """
    session = query_db('''
        SELECT s.*, m.schedule_id, m.meeting_id, sc.class_id 
        FROM attendance_sessions s
        JOIN meetings m ON s.meeting_id = m.meeting_id
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        WHERE s.session_id = ?
    ''', (session_id,), one=True)

    if not session:
        return False, "Sesi tidak ditemukan."

    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    execute_db("UPDATE attendance_sessions SET session_status = 'CLOSED', closed_at = ? WHERE session_id = ?", (now_str, session_id))
    execute_db("UPDATE meetings SET meeting_status = 'COMPLETED' WHERE meeting_id = ?", (session['meeting_id'],))

    # Catat otomatis mahasiswa yang belum melakukan presensi sebagai ABSENT (Alpa)
    enrolled_students = query_db("SELECT student_id FROM class_enrollments WHERE class_id = ? AND status = 'ACTIVE'", (session['class_id'],))
    for est in enrolled_students:
        att = query_db("SELECT attendance_id FROM attendances WHERE session_id = ? AND student_id = ?", (session_id, est['student_id']), one=True)
        if not att:
            execute_db('''
                INSERT INTO attendances (session_id, student_id, attendance_time, attendance_status, recording_method, notes, recorded_by)
                VALUES (?, ?, NULL, 'ABSENT', 'MANUAL', 'Otomatis oleh sistem saat sesi ditutup', ?)
            ''', (session_id, est['student_id'], lecturer_user_id))

    log_activity(lecturer_user_id, f"Menutup sesi absensi ID {session_id}", "Attendance", "SESSION", session_id)
    return True, "Sesi absensi berhasil ditutup. Rekapitulasi pertemuan telah difinalisasi."

def cancel_session(session_id, lecturer_user_id, reason="Dibatalkan oleh dosen"):
    """UC-06: Membatalkan sesi absensi."""
    execute_db(
        "UPDATE attendance_sessions SET session_status = 'CANCELLED', cancellation_reason = ? WHERE session_id = ?",
        (reason, session_id)
    )
    log_activity(lecturer_user_id, f"Membatalkan sesi absensi ID {session_id}. Alasan: {reason}", "Attendance", "SESSION", session_id)
    return True, "Sesi absensi telah dibatalkan."

def record_attendance_via_qr(student_user_id, qr_token):
    """
    UC-05 & FR-05: Validasi presensi via QR Code berdasarkan urutan Activity Diagram:
    1. Format & keberadaan token
    2. Status sesi aktif & batas waktu kedaluwarsa
    3. Kepesertaan mahasiswa dalam kelas (BR-03)
    4. Cek duplikasi absensi (BR-01)
    5. Penentuan status HADIR atau TERLAMBAT berdasarkan server timestamp (BR-05)
    6. Simpan absensi dan jejak audit.
    Presensi cukup dengan memindai QR Code; tidak ada validasi lokasi/koordinat.
    """
    if not qr_token:
        return False, "Token QR tidak boleh kosong.", None

    session = query_db('''
        SELECT s.*, m.schedule_id, sc.class_id, c.course_name, m.meeting_number
        FROM attendance_sessions s
        JOIN meetings m ON s.meeting_id = m.meeting_id
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        JOIN courses c ON sc.course_id = c.course_id
        WHERE s.qr_token = ?
    ''', (qr_token.strip(),), one=True)

    if not session:
        return False, "Token QR tidak valid atau sudah tidak berlaku (BR-12).", None

    if session['session_status'] != 'ACTIVE':
        return False, f"Sesi absensi berstatus {session['session_status']} dan tidak menerima presensi lagi.", None

    now = datetime.now()
    expires_at = _parse_datetime(session['expires_at'])
    if now > expires_at:
        execute_db("UPDATE attendance_sessions SET session_status = 'EXPIRED' WHERE session_id = ?", (session['session_id'],))
        return False, "Batas waktu sesi absensi telah kedaluwarsa (Expired).", None

    # Dapatkan data mahasiswa
    student = query_db("SELECT * FROM students WHERE user_id = ?", (student_user_id,), one=True)
    if not student:
        return False, "Akun Anda tidak terdaftar sebagai profil Mahasiswa.", None

    # Validasi kepesertaan kelas (BR-03)
    enrollment = query_db(
        "SELECT * FROM class_enrollments WHERE class_id = ? AND student_id = ? AND status = 'ACTIVE'",
        (session['class_id'], student['student_id']),
        one=True
    )
    if not enrollment:
        return False, "Anda tidak terdaftar sebagai peserta pada kelas ini (BR-03).", None

    # Validasi duplikasi (BR-01)
    existing_att = query_db(
        "SELECT * FROM attendances WHERE session_id = ? AND student_id = ?",
        (session['session_id'], student['student_id']),
        one=True
    )
    if existing_att and existing_att['attendance_status'] not in ('NOT_RECORDED', None):
        return False, f"Anda sudah tercatat presensi pada sesi ini dengan status {existing_att['attendance_status']} (BR-01).", None

    # Tentukan status Hadir vs Terlambat (BR-05)
    late_after = _parse_datetime(session['late_after'])
    status = 'LATE' if now > late_after else 'PRESENT'
    now_str = now.strftime('%Y-%m-%d %H:%M:%S')

    if existing_att:
        execute_db('''
            UPDATE attendances 
            SET attendance_time = ?, attendance_status = ?, recording_method = 'QR',
                latitude = NULL, longitude = NULL, distance_meters = NULL, recorded_by = ?, updated_at = CURRENT_TIMESTAMP
            WHERE attendance_id = ?
        ''', (now_str, status, student_user_id, existing_att['attendance_id']))
        attendance_id = existing_att['attendance_id']
    else:
        attendance_id = execute_db('''
            INSERT INTO attendances (
                session_id, student_id, attendance_time, attendance_status, recording_method, recorded_by
            ) VALUES (?, ?, ?, ?, 'QR', ?)
        ''', (session['session_id'], student['student_id'], now_str, status, student_user_id))

    status_label = "HADIR" if status == 'PRESENT' else "TERLAMBAT"
    log_activity(student_user_id, f"Presensi QR Pertemuan {session['meeting_number']} status {status_label}", "Attendance", "ATTENDANCE", attendance_id)
    return True, f"Presensi berhasil dicatat! Status kehadiran: {status_label}.", {
        'status': status,
        'attendance_time': now_str,
        'course_name': session['course_name'],
        'meeting_number': session['meeting_number']
    }

def manual_record_attendance(lecturer_user_id, session_id, student_id, status, notes="Input manual oleh dosen"):
    """UC-08 / FR-08: Input absensi manual oleh dosen."""
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    existing = query_db("SELECT attendance_id FROM attendances WHERE session_id = ? AND student_id = ?", (session_id, student_id), one=True)
    if existing:
        execute_db('''
            UPDATE attendances 
            SET attendance_time = ?, attendance_status = ?, recording_method = 'MANUAL', notes = ?, recorded_by = ?, updated_at = CURRENT_TIMESTAMP
            WHERE attendance_id = ?
        ''', (now_str, status, notes, lecturer_user_id, existing['attendance_id']))
        att_id = existing['attendance_id']
    else:
        att_id = execute_db('''
            INSERT INTO attendances (session_id, student_id, attendance_time, attendance_status, recording_method, notes, recorded_by)
            VALUES (?, ?, ?, ?, 'MANUAL', ?, ?)
        ''', (session_id, student_id, now_str, status, notes, lecturer_user_id))

    log_activity(lecturer_user_id, f"Pencatatan manual mahasiswa {student_id} menjadi {status}", "Attendance", "ATTENDANCE", att_id)
    return True, "Absensi manual berhasil disimpan."

def correct_attendance(changed_by_user_id, attendance_id, new_status, reason):
    """
    UC-08 & FR-08: Mengoreksi status absensi dengan pencatatan audit trail ke attendance_change_history (BR-06, BR-08, BR-11).
    """
    if not reason or len(reason.strip()) < 3:
        return False, "Alasan perubahan wajib diisi (minimal 3 karakter) sesuai aturan BR-06."

    att = query_db("SELECT * FROM attendances WHERE attendance_id = ?", (attendance_id,), one=True)
    if not att:
        return False, "Data absensi tidak ditemukan."

    old_status = att['attendance_status']
    if old_status == new_status:
        return False, "Status baru sama dengan status saat ini."

    # Catat ke tabel riwayat perubahan (Audit Trail)
    execute_db('''
        INSERT INTO attendance_change_history (attendance_id, old_status, new_status, reason, changed_by)
        VALUES (?, ?, ?, ?, ?)
    ''', (attendance_id, old_status, new_status, reason.strip(), changed_by_user_id))

    # Update status absensi
    execute_db('''
        UPDATE attendances 
        SET attendance_status = ?, notes = ?, updated_at = CURRENT_TIMESTAMP
        WHERE attendance_id = ?
    ''', (new_status, f"Koreksi: {reason.strip()}", attendance_id))

    log_activity(
        changed_by_user_id,
        f"Koreksi absensi ID {attendance_id} dari {old_status} menjadi {new_status}. Alasan: {reason}",
        "Attendance",
        "ATTENDANCE",
        attendance_id,
        old_data={'status': old_status},
        new_data={'status': new_status, 'reason': reason}
    )
    return True, f"Status absensi berhasil diubah dari {old_status} menjadi {new_status}."

def get_realtime_session_attendance(session_id):
    """UC-07 & FR-07: Memantau kehadiran peserta kelas secara real-time."""
    session = query_db('''
        SELECT s.*, m.meeting_number, m.meeting_date, m.topic, c.course_code, c.course_name, cg.class_code, cg.class_name, sc.class_id
        FROM attendance_sessions s
        JOIN meetings m ON s.meeting_id = m.meeting_id
        JOIN schedules sc ON m.schedule_id = sc.schedule_id
        JOIN courses c ON sc.course_id = c.course_id
        JOIN class_groups cg ON sc.class_id = cg.class_id
        WHERE s.session_id = ?
    ''', (session_id,), one=True)

    if not session:
        return None

    # Ambil seluruh mahasiswa yang terdaftar di kelas
    students = query_db('''
        SELECT st.student_id, st.nim, u.full_name, u.email,
               a.attendance_id, a.attendance_time, a.attendance_status, a.recording_method, a.distance_meters, a.notes
        FROM class_enrollments ce
        JOIN students st ON ce.student_id = st.student_id
        JOIN users u ON st.user_id = u.user_id
        LEFT JOIN attendances a ON a.student_id = st.student_id AND a.session_id = ?
        WHERE ce.class_id = ? AND ce.status = 'ACTIVE'
        ORDER BY st.nim ASC
    ''', (session_id, session['class_id']))

    counts = {'PRESENT': 0, 'LATE': 0, 'PERMITTED': 0, 'SICK': 0, 'ABSENT': 0, 'NOT_RECORDED': 0}
    student_list = []
    for s in students:
        st_dict = dict(s)
        curr_status = st_dict['attendance_status'] or 'NOT_RECORDED'
        counts[curr_status] = counts.get(curr_status, 0) + 1
        st_dict['effective_status'] = curr_status
        student_list.append(st_dict)

    total_enrolled = len(student_list)
    recorded_count = counts['PRESENT'] + counts['LATE'] + counts['PERMITTED'] + counts['SICK'] + counts['ABSENT']
    present_total = counts['PRESENT'] + counts['LATE']

    return {
        'session': dict(session),
        'students': student_list,
        'counts': counts,
        'total_enrolled': total_enrolled,
        'recorded_count': recorded_count,
        'present_total': present_total,
        'present_percentage': round(100.0 * present_total / total_enrolled, 1) if total_enrolled > 0 else 0
    }

