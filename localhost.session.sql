-- ============================================================================
-- CONTOH FINAL TRANSAKSI SQL (MySQL 8.0 - db_absensi_qr)
-- ============================================================================
USE db_absensi_qr;

-- ----------------------------------------------------------------------------
-- 1. TRANSAKSI FINALISASI PENUTUPAN SESI ABSENSI (UC-06 / FR-06)
--    Menutup sesi aktif, menyelesaikan pertemuan, mengisi otomatis status ABSENT
--    untuk mahasiswa terdaftar yang belum hadir, dan mencatat audit log.
-- ----------------------------------------------------------------------------
START TRANSACTION;

-- 1a. Tutup sesi absensi yang masih ACTIVE (ganti @target_session_id sesuai sesi aktif)
SET @target_session_id = 1;
SET @actor_user_id = 2; -- Dr. Andi Pratama (D1001)

UPDATE attendance_sessions
SET session_status = 'CLOSED',
    closed_at = NOW()
WHERE session_id = @target_session_id
  AND session_status = 'ACTIVE';

-- 1b. Finalisasi status pertemuan menjadi COMPLETED
UPDATE meetings m
JOIN attendance_sessions s ON s.meeting_id = m.meeting_id
SET m.meeting_status = 'COMPLETED'
WHERE s.session_id = @target_session_id;

-- 1c. Catat otomatis mahasiswa terdaftar yang belum melakukan presensi sebagai ABSENT
INSERT INTO attendances (
    session_id,
    student_id,
    attendance_time,
    attendance_status,
    recording_method,
    notes,
    recorded_by
)
SELECT s.session_id,
       ce.student_id,
       NULL,
       'ABSENT',
       'MANUAL',
       'Otomatis oleh sistem saat sesi ditutup',
       l.user_id
FROM attendance_sessions s
JOIN meetings m ON s.meeting_id = m.meeting_id
JOIN schedules sc ON m.schedule_id = sc.schedule_id
JOIN class_enrollments ce ON ce.class_id = sc.class_id AND ce.status = 'ACTIVE'
JOIN lecturers l ON sc.lecturer_id = l.lecturer_id
LEFT JOIN attendances a ON a.session_id = s.session_id AND a.student_id = ce.student_id
WHERE s.session_id = @target_session_id
  AND a.attendance_id IS NULL;

-- 1d. Catat jejak audit ke activity_logs
INSERT INTO activity_logs (
    user_id, activity, module_name, entity_type, entity_id, activity_status
)
VALUES (
    @actor_user_id,
    CONCAT('Finalisasi penutupan sesi absensi ID ', @target_session_id),
    'Attendance',
    'SESSION',
    @target_session_id,
    'SUCCESS'
);

COMMIT;


-- ----------------------------------------------------------------------------
-- 2. TRANSAKSI KOREKSI STATUS PRESENSI BERAUDIT (UC-08 / FR-08)
--    Menyimpan riwayat status lama -> baru, memperbarui status di attendances,
--    dan mencatat log aktivitas dalam satu transaksi atomik.
-- ----------------------------------------------------------------------------
START TRANSACTION;

SET @target_attendance_id = 7009;
SET @new_status = 'PERMITTED';
SET @correction_reason = 'Mahasiswa melampirkan surat tugas resmi';
SET @lecturer_user_id = 2; -- Dr. Andi Pratama (D1001)

-- 2a. Rekam status lama dan status baru ke attendance_change_history
INSERT INTO attendance_change_history (
    attendance_id, old_status, new_status, reason, changed_by
)
SELECT attendance_id,
       attendance_status,
       @new_status,
       @correction_reason,
       @lecturer_user_id
FROM attendances
WHERE attendance_id = @target_attendance_id;

-- 2b. Perbarui status presensi pada tabel attendances
UPDATE attendances
SET attendance_status = @new_status,
    notes = CONCAT('Koreksi: ', @correction_reason),
    updated_at = NOW()
WHERE attendance_id = @target_attendance_id;

-- 2c. Catat aktivitas koreksi pada activity_logs
INSERT INTO activity_logs (
    user_id, activity, module_name, entity_type, entity_id, activity_status
)
VALUES (
    @lecturer_user_id,
    CONCAT('Koreksi absensi ID ', @target_attendance_id, ' menjadi ', @new_status),
    'Attendance',
    'ATTENDANCE',
    @target_attendance_id,
    'SUCCESS'
);

COMMIT;


-- ----------------------------------------------------------------------------
-- 3. QUERY VERIFIKASI DATA FINAL TRANSAKSI
-- ----------------------------------------------------------------------------
SELECT a.attendance_id,
       a.session_id,
       st.nim,
       u.full_name,
       c.course_code,
       m.meeting_number,
       a.attendance_status,
       a.recording_method,
       a.attendance_time,
       a.distance_meters,
       a.notes
FROM attendances a
JOIN students st ON st.student_id = a.student_id
JOIN users u ON u.user_id = st.user_id
JOIN attendance_sessions s ON s.session_id = a.session_id
JOIN meetings m ON m.meeting_id = s.meeting_id
JOIN schedules sc ON sc.schedule_id = m.schedule_id
JOIN courses c ON c.course_id = sc.course_id
ORDER BY a.attendance_id DESC
LIMIT 10;


