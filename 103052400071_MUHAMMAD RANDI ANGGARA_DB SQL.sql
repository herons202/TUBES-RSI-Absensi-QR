-- =========================================================
-- DATABASE SISTEM INFORMASI ABSENSI MAHASISWA VIA QR CODE
-- DBMS: MySQL 8.0+
-- Berdasarkan SRS proyek kelompok
-- =========================================================

DROP DATABASE IF EXISTS db_absensi_qr;
CREATE DATABASE db_absensi_qr CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE db_absensi_qr;

CREATE TABLE roles (
  role_id TINYINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  role_name VARCHAR(30) NOT NULL UNIQUE,
  description VARCHAR(255)
);

CREATE TABLE users (
  user_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  identity_number VARCHAR(30) NOT NULL UNIQUE,
  full_name VARCHAR(100) NOT NULL,
  email VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  phone VARCHAR(20),
  role_id TINYINT UNSIGNED NOT NULL,
  account_status ENUM('ACTIVE','INACTIVE','LOCKED') NOT NULL DEFAULT 'ACTIVE',
  failed_login_attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
  last_login_at DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles(role_id)
);

CREATE TABLE study_programs (
  study_program_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  program_code VARCHAR(15) NOT NULL UNIQUE,
  program_name VARCHAR(100) NOT NULL,
  degree_level VARCHAR(20) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE students (
  student_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL UNIQUE,
  nim VARCHAR(20) NOT NULL UNIQUE,
  study_program_id SMALLINT UNSIGNED NOT NULL,
  cohort_year YEAR NOT NULL,
  current_class VARCHAR(20),
  CONSTRAINT fk_students_user FOREIGN KEY (user_id) REFERENCES users(user_id),
  CONSTRAINT fk_students_program FOREIGN KEY (study_program_id) REFERENCES study_programs(study_program_id)
);

CREATE TABLE lecturers (
  lecturer_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL UNIQUE,
  nip VARCHAR(30) NOT NULL UNIQUE,
  study_program_id SMALLINT UNSIGNED,
  CONSTRAINT fk_lecturers_user FOREIGN KEY (user_id) REFERENCES users(user_id),
  CONSTRAINT fk_lecturers_program FOREIGN KEY (study_program_id) REFERENCES study_programs(study_program_id)
);

CREATE TABLE academic_periods (
  period_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  academic_year VARCHAR(9) NOT NULL,
  semester ENUM('GANJIL','GENAP','PENDEK') NOT NULL,
  start_date DATE NOT NULL,
  end_date DATE NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT FALSE,
  UNIQUE (academic_year, semester),
  CHECK (end_date > start_date)
);

CREATE TABLE courses (
  course_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  course_code VARCHAR(15) NOT NULL UNIQUE,
  course_name VARCHAR(100) NOT NULL,
  credits TINYINT UNSIGNED NOT NULL,
  study_program_id SMALLINT UNSIGNED NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  CHECK (credits BETWEEN 1 AND 6),
  CONSTRAINT fk_courses_program FOREIGN KEY (study_program_id) REFERENCES study_programs(study_program_id)
);

CREATE TABLE class_groups (
  class_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  class_code VARCHAR(20) NOT NULL,
  class_name VARCHAR(60) NOT NULL,
  period_id SMALLINT UNSIGNED NOT NULL,
  capacity SMALLINT UNSIGNED NOT NULL DEFAULT 40,
  UNIQUE (class_code, period_id),
  CONSTRAINT fk_classes_period FOREIGN KEY (period_id) REFERENCES academic_periods(period_id)
);

CREATE TABLE rooms (
  room_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  room_code VARCHAR(20) NOT NULL UNIQUE,
  room_name VARCHAR(100) NOT NULL,
  building VARCHAR(80),
  capacity SMALLINT UNSIGNED NOT NULL,
  latitude DECIMAL(10,7),
  longitude DECIMAL(10,7),
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE schedules (
  schedule_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  course_id INT UNSIGNED NOT NULL,
  lecturer_id BIGINT UNSIGNED NOT NULL,
  class_id INT UNSIGNED NOT NULL,
  room_id SMALLINT UNSIGNED NOT NULL,
  day_of_week ENUM('MONDAY','TUESDAY','WEDNESDAY','THURSDAY','FRIDAY','SATURDAY') NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  UNIQUE (course_id, class_id),
  CHECK (end_time > start_time),
  CONSTRAINT fk_schedules_course FOREIGN KEY (course_id) REFERENCES courses(course_id),
  CONSTRAINT fk_schedules_lecturer FOREIGN KEY (lecturer_id) REFERENCES lecturers(lecturer_id),
  CONSTRAINT fk_schedules_class FOREIGN KEY (class_id) REFERENCES class_groups(class_id),
  CONSTRAINT fk_schedules_room FOREIGN KEY (room_id) REFERENCES rooms(room_id)
);

CREATE TABLE class_enrollments (
  enrollment_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  class_id INT UNSIGNED NOT NULL,
  student_id BIGINT UNSIGNED NOT NULL,
  enrolled_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status ENUM('ACTIVE','DROPPED','COMPLETED') NOT NULL DEFAULT 'ACTIVE',
  UNIQUE (class_id, student_id),
  CONSTRAINT fk_enrollments_class FOREIGN KEY (class_id) REFERENCES class_groups(class_id),
  CONSTRAINT fk_enrollments_student FOREIGN KEY (student_id) REFERENCES students(student_id)
);

CREATE TABLE meetings (
  meeting_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  schedule_id BIGINT UNSIGNED NOT NULL,
  meeting_number TINYINT UNSIGNED NOT NULL,
  meeting_date DATE NOT NULL,
  topic VARCHAR(255),
  meeting_status ENUM('PLANNED','ONGOING','COMPLETED','CANCELLED') NOT NULL DEFAULT 'PLANNED',
  UNIQUE (schedule_id, meeting_number),
  CHECK (meeting_number BETWEEN 1 AND 20),
  CONSTRAINT fk_meetings_schedule FOREIGN KEY (schedule_id) REFERENCES schedules(schedule_id)
);

CREATE TABLE attendance_sessions (
  session_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  meeting_id BIGINT UNSIGNED NOT NULL UNIQUE,
  opened_by BIGINT UNSIGNED NOT NULL,
  qr_type ENUM('STATIC','DYNAMIC') NOT NULL DEFAULT 'DYNAMIC',
  qr_token VARCHAR(128) NOT NULL UNIQUE,
  start_at DATETIME NOT NULL,
  late_after DATETIME NOT NULL,
  expires_at DATETIME NOT NULL,
  location_validation BOOLEAN NOT NULL DEFAULT FALSE,
  latitude DECIMAL(10,7),
  longitude DECIMAL(10,7),
  radius_meters SMALLINT UNSIGNED,
  session_status ENUM('ACTIVE','CLOSED','CANCELLED','EXPIRED') NOT NULL DEFAULT 'ACTIVE',
  closed_at DATETIME NULL,
  cancellation_reason VARCHAR(255),
  CHECK (late_after >= start_at AND expires_at > late_after),
  CHECK (radius_meters IS NULL OR radius_meters > 0),
  CONSTRAINT fk_sessions_meeting FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id),
  CONSTRAINT fk_sessions_lecturer FOREIGN KEY (opened_by) REFERENCES lecturers(lecturer_id)
);

CREATE TABLE attendances (
  attendance_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  session_id BIGINT UNSIGNED NOT NULL,
  student_id BIGINT UNSIGNED NOT NULL,
  attendance_time DATETIME NULL,
  attendance_status ENUM('PRESENT','LATE','PERMITTED','SICK','ABSENT','NOT_RECORDED') NOT NULL DEFAULT 'NOT_RECORDED',
  recording_method ENUM('QR','MANUAL','SUBMISSION') NOT NULL,
  latitude DECIMAL(10,7),
  longitude DECIMAL(10,7),
  distance_meters DECIMAL(8,2),
  notes VARCHAR(255),
  recorded_by BIGINT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE (session_id, student_id),
  CONSTRAINT fk_attendances_session FOREIGN KEY (session_id) REFERENCES attendance_sessions(session_id),
  CONSTRAINT fk_attendances_student FOREIGN KEY (student_id) REFERENCES students(student_id),
  CONSTRAINT fk_attendances_recorder FOREIGN KEY (recorded_by) REFERENCES users(user_id)
);

CREATE TABLE leave_submissions (
  submission_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  student_id BIGINT UNSIGNED NOT NULL,
  meeting_id BIGINT UNSIGNED NOT NULL,
  submission_type ENUM('PERMISSION','SICK') NOT NULL,
  reason TEXT NOT NULL,
  document_path VARCHAR(255),
  submission_status ENUM('PENDING','APPROVED','REJECTED') NOT NULL DEFAULT 'PENDING',
  submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  verified_by BIGINT UNSIGNED NULL,
  verified_at DATETIME NULL,
  verification_note VARCHAR(255),
  UNIQUE (student_id, meeting_id),
  CONSTRAINT fk_submissions_student FOREIGN KEY (student_id) REFERENCES students(student_id),
  CONSTRAINT fk_submissions_meeting FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id),
  CONSTRAINT fk_submissions_verifier FOREIGN KEY (verified_by) REFERENCES lecturers(lecturer_id)
);

CREATE TABLE attendance_change_history (
  history_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  attendance_id BIGINT UNSIGNED NOT NULL,
  old_status ENUM('PRESENT','LATE','PERMITTED','SICK','ABSENT','NOT_RECORDED'),
  new_status ENUM('PRESENT','LATE','PERMITTED','SICK','ABSENT','NOT_RECORDED') NOT NULL,
  reason VARCHAR(255) NOT NULL,
  changed_by BIGINT UNSIGNED NOT NULL,
  changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_history_attendance FOREIGN KEY (attendance_id) REFERENCES attendances(attendance_id),
  CONSTRAINT fk_history_user FOREIGN KEY (changed_by) REFERENCES users(user_id)
);

CREATE TABLE activity_logs (
  log_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NULL,
  activity VARCHAR(120) NOT NULL,
  module_name VARCHAR(60) NOT NULL,
  entity_type VARCHAR(60),
  entity_id BIGINT UNSIGNED,
  old_data JSON,
  new_data JSON,
  ip_address VARCHAR(45),
  user_agent VARCHAR(255),
  activity_status ENUM('SUCCESS','FAILED') NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_logs_user FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE INDEX idx_meetings_date ON meetings(meeting_date);
CREATE INDEX idx_sessions_status_time ON attendance_sessions(session_status, start_at);
CREATE INDEX idx_attendance_student_status ON attendances(student_id, attendance_status);
CREATE INDEX idx_logs_created ON activity_logs(created_at);

-- DATA MASTER
INSERT INTO roles(role_name, description) VALUES
('ADMIN','Pengelola sistem'),('DOSEN','Pengampu perkuliahan'),
('MAHASISWA','Peserta perkuliahan'),('KAPRODI','Pimpinan program studi');

INSERT INTO study_programs(program_code, program_name, degree_level) VALUES
('S1-DS','Sains Data','S1');

INSERT INTO academic_periods(academic_year,semester,start_date,end_date,is_active) VALUES
('2026/2027','GANJIL','2026-09-01','2027-01-31',TRUE);

INSERT INTO users(identity_number,full_name,email,password_hash,role_id) VALUES
('ADM001','Admin Akademik','admin@university.ac.id','$2y$10$contohHashAdmin',1),
('D1001','Dr. Andi Pratama','andi@university.ac.id','$2y$10$contohHashDosen',2),
('103052400071','Muhammad Randi Anggara','randi@student.ac.id','$2y$10$contohHashRandi',3),
('103052400075','Muflih Rafif Ibrahim','muflih@student.ac.id','$2y$10$contohHashMuflih',3),
('103052400048','Muhamad Alexander','alex@student.ac.id','$2y$10$contohHashAlex',3),
('103052400078','Chavanraja Raynor Mamur','chavan@student.ac.id','$2y$10$contohHashChavan',3),
('103052400089','Muhammad Nurchasan Ibrahimovic','nurchasan@student.ac.id','$2y$10$contohHashNur',3),
('103052400027','Wijdanadam Rafifilmi Nadarosula','wijdan@student.ac.id','$2y$10$contohHashWijdan',3);

INSERT INTO lecturers(user_id,nip,study_program_id) VALUES (2,'D1001',1);
INSERT INTO students(user_id,nim,study_program_id,cohort_year,current_class) VALUES
(3,'103052400071',1,2024,'DS-48-01'),(4,'103052400075',1,2024,'DS-48-01'),
(5,'103052400048',1,2024,'DS-48-01'),(6,'103052400078',1,2024,'DS-48-01'),
(7,'103052400089',1,2024,'DS-48-01'),(8,'103052400027',1,2024,'DS-48-01');

INSERT INTO courses(course_code,course_name,credits,study_program_id) VALUES
('CDK3FAB3','Rekayasa Sistem Informasi',3,1);
INSERT INTO class_groups(class_code,class_name,period_id,capacity) VALUES
('DS-48-01-RSI','Kelas RSI DS-48-01',1,40);
INSERT INTO rooms(room_code,room_name,building,capacity,latitude,longitude) VALUES
('KU3.01','Ruang Kuliah KU3.01','Gedung Kuliah Umum',40,-6.9730000,107.6300000);
INSERT INTO schedules(course_id,lecturer_id,class_id,room_id,day_of_week,start_time,end_time) VALUES
(1,1,1,1,'MONDAY','08:00:00','10:30:00');
INSERT INTO class_enrollments(class_id,student_id) SELECT 1, student_id FROM students;

-- 6 pertemuan selama 3 bulan
INSERT INTO meetings(schedule_id,meeting_number,meeting_date,topic,meeting_status) VALUES
(1,1,'2026-09-07','Pengenalan Rekayasa Sistem Informasi','COMPLETED'),
(1,2,'2026-09-21','Requirement Elicitation','COMPLETED'),
(1,3,'2026-10-05','Use Case dan SRS','COMPLETED'),
(1,4,'2026-10-19','Pemodelan Proses','COMPLETED'),
(1,5,'2026-11-02','Class Diagram dan ERD','COMPLETED'),
(1,6,'2026-11-16','Desain Basis Data','COMPLETED');

INSERT INTO attendance_sessions(meeting_id,opened_by,qr_type,qr_token,start_at,late_after,expires_at,location_validation,latitude,longitude,radius_meters,session_status,closed_at) VALUES
(1,1,'DYNAMIC','QR-RSI-001','2026-09-07 08:00:00','2026-09-07 08:15:00','2026-09-07 08:30:00',TRUE,-6.9730000,107.6300000,100,'CLOSED','2026-09-07 08:30:00'),
(2,1,'DYNAMIC','QR-RSI-002','2026-09-21 08:00:00','2026-09-21 08:15:00','2026-09-21 08:30:00',TRUE,-6.9730000,107.6300000,100,'CLOSED','2026-09-21 08:30:00'),
(3,1,'DYNAMIC','QR-RSI-003','2026-10-05 08:00:00','2026-10-05 08:15:00','2026-10-05 08:30:00',TRUE,-6.9730000,107.6300000,100,'CLOSED','2026-10-05 08:30:00'),
(4,1,'DYNAMIC','QR-RSI-004','2026-10-19 08:00:00','2026-10-19 08:15:00','2026-10-19 08:30:00',TRUE,-6.9730000,107.6300000,100,'CLOSED','2026-10-19 08:30:00'),
(5,1,'DYNAMIC','QR-RSI-005','2026-11-02 08:00:00','2026-11-02 08:15:00','2026-11-02 08:30:00',TRUE,-6.9730000,107.6300000,100,'CLOSED','2026-11-02 08:30:00'),
(6,1,'DYNAMIC','QR-RSI-006','2026-11-16 08:00:00','2026-11-16 08:15:00','2026-11-16 08:30:00',TRUE,-6.9730000,107.6300000,100,'CLOSED','2026-11-16 08:30:00');

-- 36 transaksi absensi, 6 mahasiswa x 6 sesi, memenuhi minimal 30 data selama 3 bulan
INSERT INTO attendances(session_id,student_id,attendance_time,attendance_status,recording_method,distance_meters,recorded_by) VALUES
(1,1,'2026-09-07 08:05:10','PRESENT','QR',28.5,3),(1,2,'2026-09-07 08:07:22','PRESENT','QR',34.2,4),(1,3,'2026-09-07 08:16:03','LATE','QR',42.0,5),(1,4,'2026-09-07 08:09:41','PRESENT','QR',30.3,6),(1,5,'2026-09-07 08:11:00','PRESENT','QR',25.4,7),(1,6,NULL,'SICK','SUBMISSION',NULL,2),
(2,1,'2026-09-21 08:04:10','PRESENT','QR',21.5,3),(2,2,'2026-09-21 08:05:22','PRESENT','QR',31.2,4),(2,3,'2026-09-21 08:06:03','PRESENT','QR',40.0,5),(2,4,'2026-09-21 08:18:41','LATE','QR',27.3,6),(2,5,NULL,'PERMITTED','SUBMISSION',NULL,2),(2,6,'2026-09-21 08:10:00','PRESENT','QR',29.4,8),
(3,1,'2026-10-05 08:03:10','PRESENT','QR',22.5,3),(3,2,'2026-10-05 08:17:22','LATE','QR',35.2,4),(3,3,'2026-10-05 08:06:03','PRESENT','QR',38.0,5),(3,4,'2026-10-05 08:08:41','PRESENT','QR',24.3,6),(3,5,'2026-10-05 08:09:00','PRESENT','QR',26.4,7),(3,6,NULL,'ABSENT','MANUAL',NULL,2),
(4,1,'2026-10-19 08:05:10','PRESENT','QR',20.5,3),(4,2,'2026-10-19 08:07:22','PRESENT','QR',36.2,4),(4,3,'2026-10-19 08:19:03','LATE','QR',41.0,5),(4,4,'2026-10-19 08:08:41','PRESENT','QR',32.3,6),(4,5,'2026-10-19 08:10:00','PRESENT','QR',28.4,7),(4,6,'2026-10-19 08:12:00','PRESENT','QR',33.4,8),
(5,1,'2026-11-02 08:05:10','PRESENT','QR',19.5,3),(5,2,'2026-11-02 08:07:22','PRESENT','QR',30.2,4),(5,3,'2026-11-02 08:08:03','PRESENT','QR',37.0,5),(5,4,NULL,'SICK','SUBMISSION',NULL,2),(5,5,'2026-11-02 08:10:00','PRESENT','QR',24.4,7),(5,6,'2026-11-02 08:16:00','LATE','QR',31.4,8),
(6,1,'2026-11-16 08:04:10','PRESENT','QR',18.5,3),(6,2,'2026-11-16 08:05:22','PRESENT','QR',29.2,4),(6,3,'2026-11-16 08:06:03','PRESENT','QR',35.0,5),(6,4,'2026-11-16 08:07:41','PRESENT','QR',25.3,6),(6,5,'2026-11-16 08:18:00','LATE','QR',23.4,7),(6,6,NULL,'ABSENT','MANUAL',NULL,2);

-- QUERY OPERASIONAL
-- 1. Detail seluruh absensi
SELECT m.meeting_date, m.meeting_number, u.full_name, st.nim,
       a.attendance_status, a.attendance_time, a.recording_method
FROM attendances a
JOIN students st ON st.student_id=a.student_id
JOIN users u ON u.user_id=st.user_id
JOIN attendance_sessions s ON s.session_id=a.session_id
JOIN meetings m ON m.meeting_id=s.meeting_id
ORDER BY m.meeting_date, u.full_name;

-- 2. Mahasiswa terlambat pada Oktober 2026
SELECT st.nim, u.full_name, m.meeting_date, a.attendance_time
FROM attendances a
JOIN students st ON st.student_id=a.student_id
JOIN users u ON u.user_id=st.user_id
JOIN attendance_sessions s ON s.session_id=a.session_id
JOIN meetings m ON m.meeting_id=s.meeting_id
WHERE a.attendance_status='LATE'
  AND m.meeting_date >= '2026-10-01' AND m.meeting_date < '2026-11-01';

-- 3. Absensi dengan metode QR
SELECT a.* FROM attendances a WHERE a.recording_method='QR';

-- 4. Mahasiswa yang pernah alpa
SELECT DISTINCT st.nim, u.full_name
FROM attendances a JOIN students st ON st.student_id=a.student_id
JOIN users u ON u.user_id=st.user_id
WHERE a.attendance_status='ABSENT';

-- QUERY ANALITIK GROUP BY DAN HAVING
-- 5. Jumlah status per mahasiswa
SELECT st.nim, u.full_name,
 SUM(a.attendance_status='PRESENT') AS hadir,
 SUM(a.attendance_status='LATE') AS terlambat,
 SUM(a.attendance_status='PERMITTED') AS izin,
 SUM(a.attendance_status='SICK') AS sakit,
 SUM(a.attendance_status='ABSENT') AS alpa
FROM attendances a JOIN students st ON st.student_id=a.student_id
JOIN users u ON u.user_id=st.user_id
GROUP BY st.student_id, st.nim, u.full_name
ORDER BY hadir DESC;

-- 6. Mahasiswa dengan persentase hadir/terlambat di bawah 80%
SELECT st.nim, u.full_name,
 ROUND(100.0*SUM(a.attendance_status IN ('PRESENT','LATE'))/COUNT(*),2) AS attendance_percentage
FROM attendances a JOIN students st ON st.student_id=a.student_id
JOIN users u ON u.user_id=st.user_id
GROUP BY st.student_id, st.nim, u.full_name
HAVING attendance_percentage < 80;

-- 7. Pertemuan dengan minimal satu mahasiswa terlambat
SELECT m.meeting_number, m.meeting_date,
 SUM(a.attendance_status='LATE') AS late_count
FROM meetings m JOIN attendance_sessions s ON s.meeting_id=m.meeting_id
JOIN attendances a ON a.session_id=s.session_id
GROUP BY m.meeting_id, m.meeting_number, m.meeting_date
HAVING late_count >= 1;

-- 8. Rekap jumlah absensi per bulan
SELECT DATE_FORMAT(m.meeting_date,'%Y-%m') AS month_period,
 COUNT(*) AS attendance_records,
 SUM(a.attendance_status='PRESENT') AS present_count,
 SUM(a.attendance_status='LATE') AS late_count,
 SUM(a.attendance_status IN ('PERMITTED','SICK')) AS excused_count,
 SUM(a.attendance_status='ABSENT') AS absent_count
FROM attendances a JOIN attendance_sessions s ON s.session_id=a.session_id
JOIN meetings m ON m.meeting_id=s.meeting_id
GROUP BY DATE_FORMAT(m.meeting_date,'%Y-%m')
ORDER BY month_period;

-- 9. Statistik per metode pencatatan, hanya metode yang dipakai minimal dua kali
SELECT recording_method, COUNT(*) AS usage_count
FROM attendances
GROUP BY recording_method
HAVING COUNT(*) >= 2
ORDER BY usage_count DESC;
