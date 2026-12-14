import io
import csv
from datetime import datetime, time, timedelta
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from app.database import query_db, execute_db
from app.config import Config
from app.services.audit_service import log_activity

# ==========================================
# OVERRIDE PERSENTASE KEHADIRAN OLEH ADMIN
# ==========================================
def get_percentage_overrides():
    """Mengembalikan dict {(student_id, schedule_id): row override} yang ditetapkan admin."""
    rows = query_db("SELECT * FROM attendance_percentage_overrides")
    return {(r['student_id'], r['schedule_id']): dict(r) for r in rows}

def _apply_override(overrides, student_id, schedule_id, calculated):
    """Mengembalikan (persentase_efektif, override_row_atau_None)."""
    ov = overrides.get((student_id, schedule_id))
    if ov is None:
        return calculated, None
    return round(float(ov['percentage']), 1), ov

def set_percentage_override(admin_user_id, student_id, schedule_id, percentage, reason=None):
    """Admin menetapkan persentase kehadiran mahasiswa pada satu jadwal/mata kuliah secara manual."""
    try:
        percentage = round(float(percentage), 1)
    except (TypeError, ValueError):
        return False, "Persentase harus berupa angka."
    if percentage < 0 or percentage > 100:
        return False, "Persentase harus di antara 0 dan 100."

    enrolled = query_db('''
        SELECT 1 FROM schedules s
        JOIN class_enrollments ce ON ce.class_id = s.class_id
        WHERE s.schedule_id = ? AND ce.student_id = ?
    ''', (schedule_id, student_id), one=True)
    if not enrolled:
        return False, "Mahasiswa tidak terdaftar pada jadwal tersebut."

    existing = query_db(
        "SELECT override_id FROM attendance_percentage_overrides WHERE student_id = ? AND schedule_id = ?",
        (student_id, schedule_id), one=True
    )
    if existing:
        execute_db('''
            UPDATE attendance_percentage_overrides
            SET percentage = ?, reason = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
            WHERE override_id = ?
        ''', (percentage, reason, admin_user_id, existing['override_id']))
        override_id = existing['override_id']
    else:
        override_id = execute_db('''
            INSERT INTO attendance_percentage_overrides (student_id, schedule_id, percentage, reason, updated_by)
            VALUES (?, ?, ?, ?, ?)
        ''', (student_id, schedule_id, percentage, reason, admin_user_id))

    log_activity(admin_user_id, f"Mengubah persentase kehadiran mahasiswa ID {student_id} jadwal ID {schedule_id} menjadi {percentage}%",
                 "Attendance", "PERCENTAGE_OVERRIDE", override_id)
    return True, f"Persentase kehadiran berhasil diubah menjadi {percentage}%."

def clear_percentage_override(admin_user_id, student_id, schedule_id):
    """Menghapus override sehingga persentase kembali dihitung otomatis dari data presensi."""
    execute_db(
        "DELETE FROM attendance_percentage_overrides WHERE student_id = ? AND schedule_id = ?",
        (student_id, schedule_id)
    )
    log_activity(admin_user_id, f"Mengembalikan persentase kehadiran otomatis mahasiswa ID {student_id} jadwal ID {schedule_id}",
                 "Attendance", "PERCENTAGE_OVERRIDE", None)
    return True, "Persentase kehadiran dikembalikan ke perhitungan otomatis."

def get_attendance_percentage_overview(schedule_id=None, keyword=None, lecturer_id=None):
    """Daftar seluruh mahasiswa per jadwal beserta persentase otomatis dan override admin."""
    where = ["ce.status = 'ACTIVE'"]
    params = []
    if schedule_id:
        where.append("s.schedule_id = ?")
        params.append(schedule_id)
    if lecturer_id:
        where.append("s.lecturer_id = ?")
        params.append(lecturer_id)
    if keyword:
        where.append("(st.nim LIKE ? OR u.full_name LIKE ?)")
        params.extend([f"%{keyword}%", f"%{keyword}%"])

    rows = query_db(f'''
        SELECT s.schedule_id, s.class_id, st.student_id, st.nim, u.full_name, u.email,
               c.course_code, c.course_name, cg.class_code,
               (SELECT COUNT(*) FROM attendances a
                 JOIN attendance_sessions ss ON a.session_id = ss.session_id
                 JOIN meetings m ON ss.meeting_id = m.meeting_id
                 WHERE m.schedule_id = s.schedule_id AND a.student_id = st.student_id
                   AND a.attendance_status = 'ABSENT') AS absent_count,
               (SELECT COUNT(*) FROM meetings m
                 WHERE m.schedule_id = s.schedule_id AND m.meeting_status IN ('COMPLETED', 'ONGOING')) AS total_held,
               (SELECT COUNT(*) FROM attendances a
                 JOIN attendance_sessions ss ON a.session_id = ss.session_id
                 JOIN meetings m ON ss.meeting_id = m.meeting_id
                 WHERE m.schedule_id = s.schedule_id AND a.student_id = st.student_id
                   AND a.attendance_status IN ('PRESENT', 'LATE')) AS attended
        FROM schedules s
        JOIN class_enrollments ce ON ce.class_id = s.class_id
        JOIN students st ON ce.student_id = st.student_id
        JOIN users u ON st.user_id = u.user_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        WHERE {' AND '.join(where)}
        ORDER BY c.course_code, cg.class_code, st.nim
    ''', params)

    overrides = get_percentage_overrides()
    result = []
    for r in rows:
        row = dict(r)
        held = row['total_held'] or 0
        calculated = round(100.0 * row['attended'] / held, 1) if held > 0 else 100.0
        effective, ov = _apply_override(overrides, row['student_id'], row['schedule_id'], calculated)
        row['calculated_percentage'] = calculated
        row['percentage'] = effective
        row['is_overridden'] = ov is not None
        row['override_reason'] = ov['reason'] if ov else None
        row['is_warning'] = effective < Config.MIN_ATTENDANCE_PERCENTAGE and (held > 0 or ov is not None)
        result.append(row)
    return result

# ==========================================
# UC-11 & FR-11: RIWAYAT & PERSENTASE MAHASISWA
# ==========================================
def get_student_course_attendance(student_user_id, course_id=None):
    """
    Mengambil riwayat absensi mahasiswa beserta perhitungan persentase kehadiran (BR-09, BR-10).
    """
    student = query_db("SELECT * FROM students WHERE user_id = ?", (student_user_id,), one=True)
    if not student:
        return None

    course_filter = "AND c.course_id = ?" if course_id else ""
    params = [student['student_id']]
    if course_id:
        params.append(course_id)

    # Ambil seluruh kelas yang diambil mahasiswa
    classes = query_db(f'''
        SELECT ce.class_id, cg.class_code, cg.class_name, c.course_id, c.course_code, c.course_name, c.credits,
               u.full_name as lecturer_name, s.schedule_id
        FROM class_enrollments ce
        JOIN class_groups cg ON ce.class_id = cg.class_id
        JOIN schedules s ON s.class_id = cg.class_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        WHERE ce.student_id = ? AND ce.status = 'ACTIVE' {course_filter}
    ''', params)

    overrides = get_percentage_overrides()
    course_results = []
    for cls in classes:
        # Ambil daftar seluruh pertemuan yang sudah dilaksanakan (COMPLETED / ONGOING)
        meetings = query_db('''
            SELECT m.meeting_id, m.meeting_number, m.meeting_date, m.topic, m.meeting_status,
                   a.attendance_id, a.attendance_time, a.attendance_status, a.recording_method, a.distance_meters, a.notes
            FROM meetings m
            LEFT JOIN attendance_sessions sess ON m.meeting_id = sess.meeting_id
            LEFT JOIN attendances a ON a.session_id = sess.session_id AND a.student_id = ?
            WHERE m.schedule_id = ?
            ORDER BY m.meeting_number ASC
        ''', (student['student_id'], cls['schedule_id']))

        counts = {'PRESENT': 0, 'LATE': 0, 'PERMITTED': 0, 'SICK': 0, 'ABSENT': 0, 'NOT_RECORDED': 0}
        total_held = 0
        for m in meetings:
            status = m['attendance_status'] or 'NOT_RECORDED'
            counts[status] = counts.get(status, 0) + 1
            if m['meeting_status'] in ('COMPLETED', 'ONGOING'):
                total_held += 1

        attended = counts['PRESENT'] + counts['LATE']
        calculated = round((100.0 * attended / total_held), 1) if total_held > 0 else 100.0
        percentage, ov = _apply_override(overrides, student['student_id'], cls['schedule_id'], calculated)
        is_warning = percentage < Config.MIN_ATTENDANCE_PERCENTAGE and (total_held > 0 or ov is not None)

        course_results.append({
            'course': dict(cls),
            'meetings': [dict(m) for m in meetings],
            'counts': counts,
            'total_held': total_held,
            'attended': attended,
            'percentage': percentage,
            'is_overridden': ov is not None,
            'is_warning': is_warning
        })

    return {
        'student': dict(student),
        'courses': course_results
    }

# ==========================================
# UC-15 & FR-15: REKAPITULASI KELAS & MATAKULIAH
# ==========================================
def get_class_recap(class_id):
    """
    Menghasilkan rekapitulasi tabular kehadiran per mahasiswa untuk satu kelas.
    """
    class_info = query_db('''
        SELECT cg.*, ap.academic_year, ap.semester, c.course_code, c.course_name, c.credits,
               u.full_name as lecturer_name, s.schedule_id
        FROM class_groups cg
        JOIN academic_periods ap ON cg.period_id = ap.period_id
        JOIN schedules s ON s.class_id = cg.class_id
        JOIN courses c ON s.course_id = c.course_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        WHERE cg.class_id = ?
    ''', (class_id,), one=True)

    if not class_info:
        return None

    # Daftar pertemuan
    meetings = query_db('''
        SELECT meeting_id, meeting_number, meeting_date, topic, meeting_status
        FROM meetings WHERE schedule_id = ? ORDER BY meeting_number ASC
    ''', (class_info['schedule_id'],))

    # Daftar mahasiswa terdaftar beserta data absensi
    students = query_db('''
        SELECT st.student_id, st.nim, u.full_name
        FROM class_enrollments ce
        JOIN students st ON ce.student_id = st.student_id
        JOIN users u ON st.user_id = u.user_id
        WHERE ce.class_id = ? AND ce.status = 'ACTIVE'
        ORDER BY st.nim ASC
    ''', (class_id,))

    overrides = get_percentage_overrides()
    recap_matrix = []
    total_held_meetings = sum(1 for m in meetings if m['meeting_status'] in ('COMPLETED', 'ONGOING'))

    for st in students:
        st_row = dict(st)
        meeting_att = {}
        counts = {'PRESENT': 0, 'LATE': 0, 'PERMITTED': 0, 'SICK': 0, 'ABSENT': 0}

        for m in meetings:
            att = query_db('''
                SELECT a.attendance_status, a.recording_method
                FROM attendances a
                JOIN attendance_sessions s ON a.session_id = s.session_id
                WHERE s.meeting_id = ? AND a.student_id = ?
            ''', (m['meeting_id'], st['student_id']), one=True)

            status = att['attendance_status'] if att else 'NOT_RECORDED'
            meeting_att[m['meeting_number']] = status
            if status in counts:
                counts[status] += 1

        attended = counts['PRESENT'] + counts['LATE']
        calculated = round((100.0 * attended / total_held_meetings), 1) if total_held_meetings > 0 else 100.0
        percentage, ov = _apply_override(overrides, st['student_id'], class_info['schedule_id'], calculated)

        st_row['meeting_att'] = meeting_att
        st_row['counts'] = counts
        st_row['attended'] = attended
        st_row['percentage'] = percentage
        st_row['is_overridden'] = ov is not None
        st_row['is_warning'] = percentage < Config.MIN_ATTENDANCE_PERCENTAGE and (total_held_meetings > 0 or ov is not None)
        recap_matrix.append(st_row)

    return {
        'class_info': dict(class_info),
        'meetings': [dict(m) for m in meetings],
        'total_held': total_held_meetings,
        'matrix': recap_matrix
    }

# ==========================================
# UC-16 & FR-16: DASHBOARD & STATISTIK
# ==========================================
def get_dashboard_stats(role_name, user_id):
    """
    Mengambil data metrik agregat dan chart untuk dashboard sesuai peran (FR-16).
    """
    stats = {}
    if role_name == 'MAHASISWA':
        student_data = get_student_course_attendance(user_id)
        stats['type'] = 'MAHASISWA'
        stats['data'] = student_data
    elif role_name == 'DOSEN':
        lecturer = query_db("SELECT lecturer_id FROM lecturers WHERE user_id = ?", (user_id,), one=True)
        classes = query_db('''
            SELECT s.schedule_id, s.class_id, cg.class_code, cg.class_name, c.course_code, c.course_name,
                   (SELECT COUNT(*) FROM meetings m WHERE m.schedule_id = s.schedule_id AND m.meeting_status = 'COMPLETED') as completed_meetings,
                   (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id = s.class_id AND ce.status = 'ACTIVE') as student_count
            FROM schedules s
            JOIN class_groups cg ON s.class_id = cg.class_id
            JOIN courses c ON s.course_id = c.course_id
            WHERE s.lecturer_id = ?
        ''', (lecturer['lecturer_id'],) if lecturer else (0,))
        
        pending_leave = query_db('''
            SELECT COUNT(*) as pending_count 
            FROM leave_submissions ls
            JOIN meetings m ON ls.meeting_id = m.meeting_id
            JOIN schedules s ON m.schedule_id = s.schedule_id
            WHERE s.lecturer_id = ? AND ls.submission_status = 'PENDING'
        ''', (lecturer['lecturer_id'],) if lecturer else (0,), one=True)

        stats['type'] = 'DOSEN'
        stats['classes'] = [dict(c) for c in classes]
        stats['pending_leave'] = pending_leave['pending_count'] if pending_leave else 0
    elif role_name in ('ADMIN', 'KAPRODI'):
        total_users = query_db("SELECT COUNT(*) as total FROM users", one=True)['total']
        total_students = query_db("SELECT COUNT(*) as total FROM students", one=True)['total']
        total_lecturers = query_db("SELECT COUNT(*) as total FROM lecturers", one=True)['total']
        total_courses = query_db("SELECT COUNT(*) as total FROM courses", one=True)['total']
        total_attendances = query_db("SELECT COUNT(*) as total FROM attendances", one=True)['total']

        # Statistik status presensi global
        status_dist = query_db('''
            SELECT attendance_status, COUNT(*) as count 
            FROM attendances 
            GROUP BY attendance_status
        ''')

        # Mahasiswa di bawah ambang batas 80% (Query 6 dari SQL)
        att_per_student = query_db('''
            SELECT st.student_id, sc.schedule_id, st.nim, u.full_name, cg.class_code,
                   ROUND(100.0 * SUM(a.attendance_status IN ('PRESENT','LATE')) / COUNT(*), 1) AS attendance_percentage
            FROM attendances a 
            JOIN students st ON st.student_id = a.student_id
            JOIN users u ON u.user_id = st.user_id
            JOIN attendance_sessions s ON s.session_id = a.session_id
            JOIN meetings m ON m.meeting_id = s.meeting_id
            JOIN schedules sc ON m.schedule_id = sc.schedule_id
            JOIN class_groups cg ON sc.class_id = cg.class_id
            GROUP BY st.student_id, sc.schedule_id, st.nim, u.full_name, cg.class_code
        ''')
        overrides = get_percentage_overrides()
        low_att_students = []
        for r in att_per_student:
            row = dict(r)
            row['attendance_percentage'], _ = _apply_override(
                overrides, row['student_id'], row['schedule_id'], float(row['attendance_percentage'] or 0)
            )
            if row['attendance_percentage'] < Config.MIN_ATTENDANCE_PERCENTAGE:
                low_att_students.append(row)
        low_att_students.sort(key=lambda x: x['attendance_percentage'])

        # Distribusi per metode absensi (Query 9 dari SQL)
        method_dist = query_db('''
            SELECT recording_method, COUNT(*) as count 
            FROM attendances 
            GROUP BY recording_method
        ''')

        # Rekap per bulan (Query 8 dari SQL)
        monthly_recap = query_db('''
            SELECT strftime('%Y-%m', m.meeting_date) AS month_period,
                   COUNT(*) AS attendance_records,
                   SUM(a.attendance_status = 'PRESENT') AS present_count,
                   SUM(a.attendance_status = 'LATE') AS late_count,
                   SUM(a.attendance_status IN ('PERMITTED', 'SICK')) AS excused_count,
                   SUM(a.attendance_status = 'ABSENT') AS absent_count
            FROM attendances a 
            JOIN attendance_sessions s ON s.session_id = a.session_id
            JOIN meetings m ON m.meeting_id = s.meeting_id
            GROUP BY strftime('%Y-%m', m.meeting_date)
            ORDER BY month_period ASC
        ''')

        stats['type'] = role_name
        stats['metrics'] = {
            'users': total_users,
            'students': total_students,
            'lecturers': total_lecturers,
            'courses': total_courses,
            'attendances': total_attendances
        }
        stats['status_dist'] = {row['attendance_status']: row['count'] for row in status_dist}
        stats['low_attendance'] = [dict(r) for r in low_att_students]
        stats['method_dist'] = [dict(r) for r in method_dist]
        stats['monthly_recap'] = [dict(r) for r in monthly_recap]

    return stats

# ==========================================
# UC-17 & FR-17: EKSPOR LAPORAN KE EXCEL & CSV
# ==========================================
def export_class_recap_excel(class_id):
    """
    Mengekspor rekapitulasi kehadiran kelas ke format Microsoft Excel (.xlsx) menggunakan openpyxl.
    """
    recap = get_class_recap(class_id)
    if not recap:
        return None

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rekap Absensi"

    # Header Informasi
    cls = recap['class_info']
    ws.append(["SISTEM INFORMASI ABSENSI MAHASISWA VIA QR CODE"])
    ws.append(["LAPORAN REKAPITULASI KEHADIRAN KELAS"])
    ws.append([])
    ws.append(["Mata Kuliah", f"{cls['course_code']} - {cls['course_name']} ({cls['credits']} SKS)"])
    ws.append(["Kelas / Periode", f"{cls['class_code']} - {cls['class_name']} / {cls['academic_year']} {cls['semester']}"])
    ws.append(["Dosen Pengampu", cls['lecturer_name']])
    ws.append(["Total Pertemuan Dilaksanakan", f"{recap['total_held']} Pertemuan"])
    ws.append([])

    # Table Header
    headers = ["No", "NIM", "Nama Mahasiswa"]
    for m in recap['meetings']:
        headers.append(f"P-{m['meeting_number']}")
    headers.extend(["Hadir", "Terlambat", "Izin", "Sakit", "Alpa", "% Kehadiran", "Status"])
    ws.append(headers)

    # Style Header
    header_fill = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=9, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # Data Rows
    thin_border = Border(
        left=Side(style='thin', color='D1D5DB'),
        right=Side(style='thin', color='D1D5DB'),
        top=Side(style='thin', color='D1D5DB'),
        bottom=Side(style='thin', color='D1D5DB')
    )

    for idx, row in enumerate(recap['matrix'], start=1):
        r_data = [idx, row['nim'], row['full_name']]
        for m in recap['meetings']:
            st = row['meeting_att'].get(m['meeting_number'], '-')
            short_code = {
                'PRESENT': 'H',
                'LATE': 'T',
                'PERMITTED': 'I',
                'SICK': 'S',
                'ABSENT': 'A',
                'NOT_RECORDED': '-'
            }.get(st, '-')
            r_data.append(short_code)

        cnt = row['counts']
        r_data.extend([
            cnt['PRESENT'], cnt['LATE'], cnt['PERMITTED'], cnt['SICK'], cnt['ABSENT'],
            f"{row['percentage']}%",
            "PERINGATAN (<80%)" if row['is_warning'] else "AMAN"
        ])
        ws.append(r_data)
        
        curr_row = 9 + idx
        for col_idx in range(1, len(r_data) + 1):
            c = ws.cell(row=curr_row, column=col_idx)
            c.border = thin_border
            if col_idx in [1, 2] or col_idx > 3:
                c.alignment = Alignment(horizontal="center")
            if row['is_warning'] and col_idx == len(r_data):
                c.fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
                c.font = Font(color="B91C1C", bold=True)

    # Auto-adjust column width
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 10)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output

def export_class_recap_csv(class_id):
    """Mengekspor rekapitulasi kehadiran ke CSV."""
    recap = get_class_recap(class_id)
    if not recap:
        return None

    output = io.StringIO()
    writer = csv.writer(output)

    cls = recap['class_info']
    writer.writerow(["Mata Kuliah", f"{cls['course_code']} - {cls['course_name']}"])
    writer.writerow(["Kelas", cls['class_code']])
    writer.writerow(["Dosen", cls['lecturer_name']])
    writer.writerow([])

    headers = ["No", "NIM", "Nama"]
    for m in recap['meetings']:
        headers.append(f"P-{m['meeting_number']}")
    headers.extend(["Hadir", "Terlambat", "Izin", "Sakit", "Alpa", "Persentase", "Status"])
    writer.writerow(headers)

    for idx, row in enumerate(recap['matrix'], start=1):
        r = [idx, row['nim'], row['full_name']]
        for m in recap['meetings']:
            r.append(row['meeting_att'].get(m['meeting_number'], '-'))
        c = row['counts']
        r.extend([c['PRESENT'], c['LATE'], c['PERMITTED'], c['SICK'], c['ABSENT'], f"{row['percentage']}%", "PERINGATAN" if row['is_warning'] else "AMAN"])
        writer.writerow(r)

    return output.getvalue()


DAY_ORDER = [
    ('MONDAY', 'Senin'),
    ('TUESDAY', 'Selasa'),
    ('WEDNESDAY', 'Rabu'),
    ('THURSDAY', 'Kamis'),
    ('FRIDAY', 'Jumat'),
    ('SATURDAY', 'Sabtu'),
    ('SUNDAY', 'Minggu'),
]
DAY_LABELS = dict(DAY_ORDER)
STANDARD_SLOTS = [
    (6 * 60 + 30, 8 * 60 + 30, '06:30 - 08:30'),
    (7 * 60 + 30, 9 * 60 + 30, '07:30 - 09:30'),
    (8 * 60 + 30, 10 * 60 + 30, '08:30 - 10:30'),
    (9 * 60 + 30, 11 * 60 + 30, '09:30 - 11:30'),
    (10 * 60 + 30, 12 * 60 + 30, '10:30 - 12:30'),
    (11 * 60 + 30, 13 * 60 + 30, '11:30 - 13:30'),
    (12 * 60 + 30, 14 * 60 + 30, '12:30 - 14:30'),
    (13 * 60 + 30, 15 * 60 + 30, '13:30 - 15:30'),
    (14 * 60 + 30, 16 * 60 + 30, '14:30 - 16:30'),
    (15 * 60 + 30, 17 * 60 + 30, '15:30 - 17:30'),
    (16 * 60 + 30, 18 * 60 + 30, '16:30 - 18:30'),
]


def _compute_kbm_effectiveness(schedules):
    """Mengelompokkan efektivitas KBM berdasarkan varian rentang waktu (jam mulai - selesai)."""
    grouped = {}
    for slot_start, slot_end, slot_label in STANDARD_SLOTS:
        grouped[slot_label] = {
            'slot_label': slot_label,
            'start_hhmm': _minutes_to_hhmm(slot_start),
            'end_hhmm': _minutes_to_hhmm(slot_end),
            'start_minutes': slot_start,
            'schedules': [],
        }

    for s in schedules:
        label = f"{s['start_hhmm']} - {s['end_hhmm']}"
        if label not in grouped:
            grouped[label] = {
                'slot_label': label,
                'start_hhmm': s['start_hhmm'],
                'end_hhmm': s['end_hhmm'],
                'start_minutes': s['start_minutes'],
                'schedules': [],
            }
        grouped[label]['schedules'].append(s)

    timeline = []
    for item in sorted(grouped.values(), key=lambda x: (x['start_minutes'], x['slot_label'])):
        scheds = item['schedules']
        total_rec = sum(s['total_records'] for s in scheds)
        present_cnt = sum(s['present_count'] for s in scheds)
        late_cnt = sum(s['late_count'] for s in scheds)
        absent_cnt = sum(s['absent_count'] for s in scheds)
        excused_cnt = sum(s['excused_count'] for s in scheds)

        if total_rec > 0:
            present_rate = round(100.0 * present_cnt / total_rec, 1)
            late_rate = round(100.0 * late_cnt / total_rec, 1)
            absent_rate = round(100.0 * absent_cnt / total_rec, 1)
            excused_rate = round(100.0 * excused_cnt / total_rec, 1)
            attendance_rate = round(100.0 * (present_cnt + late_cnt) / total_rec, 1)
            score = round(max(0.0, min(100.0, 0.65 * present_rate + 0.35 * attendance_rate - 0.25 * late_rate)), 1)
            category = 'Sangat Efektif' if score >= 78.0 else ('Efektif' if score >= 65.0 else 'Kurang Optimal')
        else:
            present_rate = late_rate = absent_rate = excused_rate = attendance_rate = score = 0.0
            category = 'Belum Ada Data'

        timeline.append({
            'slot_label': item['slot_label'],
            'start_hhmm': item['start_hhmm'],
            'end_hhmm': item['end_hhmm'],
            'start_minutes': item['start_minutes'],
            'schedule_count': len(scheds),
            'total_records': total_rec,
            'present_rate': present_rate,
            'late_rate': late_rate,
            'absent_rate': absent_rate,
            'excused_rate': excused_rate,
            'attendance_rate': attendance_rate,
            'kbm_effectiveness_score': score,
            'category': category,
        })

    ranked = sorted(
        [t for t in timeline if t['total_records'] > 0],
        key=lambda x: (-x['kbm_effectiveness_score'], -x['present_rate'], -x['attendance_rate'])
    )
    for idx, row in enumerate(ranked, start=1):
        row['rank'] = idx

    return timeline, ranked


def _time_to_minutes(value):
    """Mengonversi nilai waktu (timedelta, time, datetime, atau string HH:MM[:SS]) ke menit."""
    if isinstance(value, timedelta):
        return (int(value.total_seconds()) // 60) % (24 * 60)
    if isinstance(value, (time, datetime)):
        return value.hour * 60 + value.minute
    parts = str(value).strip().split(':')
    return int(parts[0]) * 60 + int(parts[1])


def _minutes_to_hhmm(minutes):
    """Memformat menit sejak tengah malam menjadi HH:MM."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _build_plotting_recommendations(all_schedules, rooms, daily_load_map, kbm_score_map, selected_room_id, selected_lecturer_id):
    """Menyusun rekomendasi slot hari, jam, dan ruangan kosong dengan skor efektivitas tertinggi."""
    target_rooms = [r for r in rooms if not selected_room_id or r['room_id'] == selected_room_id]
    weekday_codes = [code for code, _ in DAY_ORDER[:5]]

    recommendations = []
    for room in target_rooms:
        for day_code in weekday_codes:
            for slot_start, slot_end, slot_label in STANDARD_SLOTS:
                room_clash = any(
                    s['day_of_week'] == day_code
                    and s['room_id'] == room['room_id']
                    and s['start_minutes'] < slot_end
                    and s['end_minutes'] > slot_start
                    for s in all_schedules
                )
                if room_clash:
                    continue

                lecturer_clash = bool(selected_lecturer_id) and any(
                    s['day_of_week'] == day_code
                    and s['lecturer_id'] == selected_lecturer_id
                    and s['start_minutes'] < slot_end
                    and s['end_minutes'] > slot_start
                    for s in all_schedules
                )
                if lecturer_clash:
                    continue

                day_info = daily_load_map[day_code]
                day_load_penalty = day_info['schedule_count'] * 8
                hist_score = kbm_score_map.get(slot_label, 0.0)
                kbm_bonus = round(hist_score * 0.25) if hist_score > 0 else (15 if 8 * 60 + 30 <= slot_start <= 13 * 60 + 30 else 6)
                cap_bonus = min(int(room['capacity'] or 0) // 4, 10)
                score = max(10, min(100, round(68 + kbm_bonus + cap_bonus - day_load_penalty)))

                reasons = [f"Ruang {room['room_code']} kosong"]
                if hist_score >= 78.0:
                    reasons.append(f"jam KBM sangat efektif (indeks {hist_score})")
                elif hist_score >= 65.0:
                    reasons.append(f"jam KBM efektif (indeks {hist_score})")
                if day_info['schedule_count'] <= 1:
                    reasons.append("beban hari rendah")
                if selected_lecturer_id:
                    reasons.append("dosen tidak bentrok")

                recommendations.append({
                    'day_of_week': day_code,
                    'day_label': DAY_LABELS[day_code],
                    'start_hhmm': _minutes_to_hhmm(slot_start),
                    'end_hhmm': _minutes_to_hhmm(slot_end),
                    'slot_label': slot_label,
                    'room_id': int(room['room_id']),
                    'room_code': room['room_code'],
                    'room_name': room['room_name'],
                    'capacity': int(room['capacity']),
                    'score': score,
                    'reason': ', '.join(reasons).capitalize(),
                })

    recommendations.sort(key=lambda item: (-item['score'], DAY_ORDER.index((item['day_of_week'], item['day_label'])), item['start_hhmm']))
    return recommendations[:8]


def _build_plotting_alerts(schedules, daily_load, room_utilization, lecturer_workload):
    """Mendeteksi risiko atau ketidakseimbangan jadwal untuk pendukung keputusan admin."""
    alerts = []

    weekend_scheds = [s for s in schedules if s['day_of_week'] in ('SATURDAY', 'SUNDAY')]
    if weekend_scheds:
        names = ', '.join(f"{s['course_code']} ({s['day_label']})" for s in weekend_scheds)
        alerts.append({
            'level': 'warning',
            'title': 'Jadwal pada Akhir Pekan',
            'detail': f"Terdapat {len(weekend_scheds)} jadwal di hari Sabtu/Minggu ({names}). Pertimbangkan pemindahan ke slot kosong Senin–Jumat."
        })

    high_late = [s for s in schedules if s['total_records'] > 0 and s['late_rate'] >= 15.0]
    if high_late:
        worst = max(high_late, key=lambda x: x['late_rate'])
        alerts.append({
            'level': 'danger',
            'title': 'Tingkat Keterlambatan Tinggi pada Slot Tertentu',
            'detail': f"{worst['course_code']} ({worst['day_label']} {worst['start_hhmm']}) mencatat keterlambatan {worst['late_rate']}%. Evaluasi pergeseran jam mulai."
        })

    over_cap = [s for s in schedules if s['room_capacity'] > 0 and s['occupancy_pct'] >= 90.0]
    if over_cap:
        peak = max(over_cap, key=lambda x: x['occupancy_pct'])
        alerts.append({
            'level': 'warning',
            'title': 'Okupansi Ruangan Mendekati Kapasitas Maksimal',
            'detail': f"Kelas {peak['class_code']} di ruang {peak['room_code']} terisi {peak['enrolled_count']}/{peak['room_capacity']} mahasiswa ({peak['occupancy_pct']}%)."
        })

    if lecturer_workload:
        top_lec = max(lecturer_workload, key=lambda x: x['schedule_count'])
        if top_lec['schedule_count'] >= 4:
            alerts.append({
                'level': 'info',
                'title': 'Konsentrasi Beban Mengajar Dosen',
                'detail': f"{top_lec['full_name']} mengampu {top_lec['schedule_count']} jadwal ({top_lec['total_credits']} SKS / {top_lec['total_hours']} jam per minggu)."
            })

    if room_utilization and all(r['utilization_pct'] < 40.0 for r in room_utilization):
        alerts.append({
            'level': 'success',
            'title': 'Kapasitas Slot Ruangan Masih Sangat Luas',
            'detail': "Utilisasi seluruh ruangan masih di bawah 40% dari kapasitas jam kerja mingguan (Senin–Jumat), sehingga penambahan jadwal baru sangat memungkinkan tanpa bentrok."
        })

    return alerts


def get_schedule_plotting_dss(room_id=None, lecturer_id=None):
    """
    Menghasilkan data analitik dan visualisasi pendukung keputusan (DSS)
    untuk plotting jadwal perkuliahan admin.
    """
    rooms = [dict(r) for r in query_db("SELECT * FROM rooms WHERE is_active = 1 ORDER BY room_code ASC")]
    lecturers = [dict(l) for l in query_db('''
        SELECT l.lecturer_id, l.nip, u.full_name
        FROM lecturers l
        JOIN users u ON l.user_id = u.user_id
        ORDER BY u.full_name ASC
    ''')]
    classes = [dict(c) for c in query_db("SELECT class_id, class_code, class_name, capacity FROM class_groups ORDER BY class_code ASC")]

    raw_schedules = query_db('''
        SELECT s.schedule_id, s.course_id, s.lecturer_id, s.class_id, s.room_id,
               s.day_of_week, s.start_time, s.end_time, s.is_active,
               c.course_code, c.course_name, c.credits,
               u.full_name AS lecturer_name, l.nip,
               cg.class_code, cg.class_name, cg.capacity AS class_capacity,
               r.room_code, r.room_name, r.building, r.capacity AS room_capacity,
               (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id = s.class_id AND ce.status = 'ACTIVE') AS enrolled_count
        FROM schedules s
        JOIN courses c ON s.course_id = c.course_id
        JOIN lecturers l ON s.lecturer_id = l.lecturer_id
        JOIN users u ON l.user_id = u.user_id
        JOIN class_groups cg ON s.class_id = cg.class_id
        JOIN rooms r ON s.room_id = r.room_id
        WHERE s.is_active = 1
        ORDER BY s.start_time ASC
    ''')

    att_stats_rows = query_db('''
        SELECT m.schedule_id,
               COUNT(a.attendance_id) AS total_records,
               SUM(CASE WHEN a.attendance_status = 'PRESENT' THEN 1 ELSE 0 END) AS present_count,
               SUM(CASE WHEN a.attendance_status = 'LATE' THEN 1 ELSE 0 END) AS late_count,
               SUM(CASE WHEN a.attendance_status = 'ABSENT' THEN 1 ELSE 0 END) AS absent_count,
               SUM(CASE WHEN a.attendance_status IN ('PERMITTED', 'SICK') THEN 1 ELSE 0 END) AS excused_count
        FROM meetings m
        LEFT JOIN attendance_sessions sess ON sess.meeting_id = m.meeting_id
        LEFT JOIN attendances a ON a.session_id = sess.session_id
        GROUP BY m.schedule_id
    ''')
    att_by_schedule = {int(row['schedule_id']): dict(row) for row in att_stats_rows}

    all_schedules = []
    for row in raw_schedules:
        s = dict(row)
        start_min = _time_to_minutes(s['start_time'])
        end_min = _time_to_minutes(s['end_time'])
        duration_hours = round(max(0, end_min - start_min) / 60.0, 2)

        att = att_by_schedule.get(int(s['schedule_id']), {})
        total_rec = int(att.get('total_records') or 0)
        present_cnt = int(att.get('present_count') or 0)
        late_cnt = int(att.get('late_count') or 0)
        absent_cnt = int(att.get('absent_count') or 0)
        excused_cnt = int(att.get('excused_count') or 0)

        enrolled = int(s['enrolled_count'] or 0)
        room_cap = int(s['room_capacity'] or 0)

        s.update({
            'schedule_id': int(s['schedule_id']),
            'room_id': int(s['room_id']),
            'lecturer_id': int(s['lecturer_id']),
            'class_id': int(s['class_id']),
            'credits': int(s['credits'] or 0),
            'enrolled_count': enrolled,
            'room_capacity': room_cap,
            'class_capacity': int(s['class_capacity'] or 0),
            'occupancy_pct': round(100.0 * enrolled / room_cap, 1) if room_cap > 0 else 0.0,
            'day_label': DAY_LABELS.get(s['day_of_week'], s['day_of_week']),
            'start_time': _minutes_to_hhmm(start_min),
            'end_time': _minutes_to_hhmm(end_min),
            'start_minutes': start_min,
            'end_minutes': end_min,
            'start_hhmm': _minutes_to_hhmm(start_min),
            'end_hhmm': _minutes_to_hhmm(end_min),
            'duration_hours': duration_hours,
            'total_records': total_rec,
            'present_count': present_cnt,
            'late_count': late_cnt,
            'absent_count': absent_cnt,
            'excused_count': excused_cnt,
            'present_rate': round(100.0 * present_cnt / total_rec, 1) if total_rec > 0 else 0.0,
            'late_rate': round(100.0 * late_cnt / total_rec, 1) if total_rec > 0 else 0.0,
            'absent_rate': round(100.0 * absent_cnt / total_rec, 1) if total_rec > 0 else 0.0,
            'attendance_rate': round(100.0 * (present_cnt + late_cnt) / total_rec, 1) if total_rec > 0 else 0.0,
        })
        all_schedules.append(s)

    filtered_schedules = [
        s for s in all_schedules
        if (not room_id or s['room_id'] == room_id)
        and (not lecturer_id or s['lecturer_id'] == lecturer_id)
    ]

    # 1. Beban harian (Senin s.d. Minggu)
    daily_load_map = {}
    daily_load = []
    for day_code, day_label in DAY_ORDER:
        day_scheds = [s for s in filtered_schedules if s['day_of_week'] == day_code]
        total_rec = sum(s['total_records'] for s in day_scheds)
        present_cnt = sum(s['present_count'] for s in day_scheds)
        late_cnt = sum(s['late_count'] for s in day_scheds)
        entry = {
            'day_of_week': day_code,
            'day_label': day_label,
            'schedule_count': len(day_scheds),
            'total_hours': round(sum(s['duration_hours'] for s in day_scheds), 1),
            'total_credits': sum(s['credits'] for s in day_scheds),
            'present_rate': round(100.0 * present_cnt / total_rec, 1) if total_rec > 0 else 0.0,
            'late_rate': round(100.0 * late_cnt / total_rec, 1) if total_rec > 0 else 0.0,
        }
        daily_load_map[day_code] = entry
        daily_load.append(entry)

    # 2. Utilisasi ruangan (berdasarkan 5 hari kerja x 11 jam operasional = 55 jam/minggu per ruangan)
    weekly_operating_hours = 55.0
    room_utilization = []
    for r in rooms:
        rid = int(r['room_id'])
        r_scheds = [s for s in filtered_schedules if s['room_id'] == rid]
        booked_hours = round(sum(s['duration_hours'] for s in r_scheds), 1)
        max_enrolled = max((s['enrolled_count'] for s in r_scheds), default=0)
        cap = int(r['capacity'] or 0)
        room_utilization.append({
            'room_id': rid,
            'room_code': r['room_code'],
            'room_name': r['room_name'],
            'building': r['building'],
            'capacity': cap,
            'schedule_count': len(r_scheds),
            'booked_hours': booked_hours,
            'utilization_pct': round(min(100.0, 100.0 * booked_hours / weekly_operating_hours), 1),
            'max_enrolled': max_enrolled,
            'capacity_usage_pct': round(100.0 * max_enrolled / cap, 1) if cap > 0 else 0.0,
        })

    # 3. Beban kerja dosen
    lecturer_workload = []
    for lec in lecturers:
        lid = int(lec['lecturer_id'])
        l_scheds = [s for s in filtered_schedules if s['lecturer_id'] == lid]
        if lecturer_id and lid != lecturer_id:
            continue
        days_list = []
        for day_code, day_label in DAY_ORDER:
            if any(s['day_of_week'] == day_code for s in l_scheds):
                days_list.append(day_label)
        lecturer_workload.append({
            'lecturer_id': lid,
            'nip': lec['nip'],
            'full_name': lec['full_name'],
            'schedule_count': len(l_scheds),
            'total_credits': sum(s['credits'] for s in l_scheds),
            'total_hours': round(sum(s['duration_hours'] for s in l_scheds), 1),
            'days_teaching': days_list,
        })

    # 4. Matriks slot mingguan (Hari x Varian Jam KBM 06:30 - 18:30)
    timetable_grid = []
    for slot_start, slot_end, slot_label in STANDARD_SLOTS:
        row_cells = []
        for day_code, day_label in DAY_ORDER:
            # Tampilkan kartu jadwal hanya pada baris jam mulainya agar tidak terduplikasi
            starting_matches = [
                s for s in filtered_schedules
                if s['day_of_week'] == day_code
                and slot_start <= s['start_minutes'] < slot_start + 60
            ]
            has_overlap = any(
                s['day_of_week'] == day_code
                and s['start_minutes'] < slot_end
                and s['end_minutes'] > slot_start
                for s in filtered_schedules
            )
            row_cells.append({
                'day_of_week': day_code,
                'day_label': day_label,
                'is_weekend': day_code in ('SATURDAY', 'SUNDAY'),
                'schedules': starting_matches,
                'occupied': len(starting_matches) > 0,
                'blocked_by_overlap': has_overlap and len(starting_matches) == 0,
            })
        timetable_grid.append({
            'slot_label': slot_label,
            'start_hhmm': _minutes_to_hhmm(slot_start),
            'end_hhmm': _minutes_to_hhmm(slot_end),
            'cells': row_cells,
        })

    # 5. Efektivitas KBM per varian waktu (06:30-08:30 s.d. 16:30-18:30)
    kbm_effectiveness_timeline, kbm_effectiveness_ranked = _compute_kbm_effectiveness(filtered_schedules)
    kbm_score_map = {item['slot_label']: item['kbm_effectiveness_score'] for item in kbm_effectiveness_timeline}

    # 6. KPI Ringkasan Global
    total_hours = round(sum(s['duration_hours'] for s in filtered_schedules), 1)
    total_credits = sum(s['credits'] for s in filtered_schedules)
    active_rooms_target = [r for r in room_utilization if not room_id or r['room_id'] == room_id]
    total_room_capacity_hours = weekly_operating_hours * len(active_rooms_target) if active_rooms_target else 1.0
    room_util_pct = round(min(100.0, 100.0 * total_hours / total_room_capacity_hours), 1)

    avg_occupancy_pct = round(
        sum(s['occupancy_pct'] for s in filtered_schedules) / len(filtered_schedules), 1
    ) if filtered_schedules else 0.0

    total_rec_all = sum(s['total_records'] for s in filtered_schedules)
    present_all = sum(s['present_count'] for s in filtered_schedules)
    late_all = sum(s['late_count'] for s in filtered_schedules)
    overall_att_rate = round(100.0 * (present_all + late_all) / total_rec_all, 1) if total_rec_all > 0 else 0.0
    overall_on_time_rate = round(100.0 * present_all / total_rec_all, 1) if total_rec_all > 0 else 0.0

    recommendations = _build_plotting_recommendations(
        all_schedules, rooms, daily_load_map, kbm_score_map, room_id, lecturer_id
    )
    alerts = _build_plotting_alerts(
        filtered_schedules, daily_load, room_utilization, lecturer_workload
    )

    return {
        'filters': {
            'rooms': rooms,
            'lecturers': lecturers,
            'classes': classes,
            'selected_room_id': room_id,
            'selected_lecturer_id': lecturer_id,
        },
        'metrics': {
            'total_schedules': len(filtered_schedules),
            'total_credits': total_credits,
            'total_weekly_hours': total_hours,
            'room_utilization_pct': room_util_pct,
            'avg_occupancy_pct': avg_occupancy_pct,
            'overall_attendance_rate': overall_att_rate,
            'overall_on_time_rate': overall_on_time_rate,
            'active_rooms_count': len(rooms),
            'active_lecturers_count': len(lecturers),
        },
        'schedules': filtered_schedules,
        'daily_load': daily_load,
        'room_utilization': room_utilization,
        'lecturer_workload': lecturer_workload,
        'timetable_grid': timetable_grid,
        'day_headers': DAY_ORDER,
        'kbm_effectiveness_timeline': kbm_effectiveness_timeline,
        'kbm_effectiveness_ranked': kbm_effectiveness_ranked,
        'best_kbm_slots': kbm_effectiveness_ranked[:3],
        'recommendations': recommendations,
        'alerts': alerts,
    }

