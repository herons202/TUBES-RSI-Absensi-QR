# SISTEM INFORMASI ABSENSI MAHASISWA VIA QR CODE
> **Tugas Besar Mata Kuliah Rekayasa Sistem Informasi (CDK3FAB3)**  
> **Program Studi Sarjana Sains Data, Fakultas Informatika (FIF), Telkom University (2026)**

---

## 👥 Tim Pengembang Sistem (Kelompok RSI)
1. **Muflih Rafif Ibrahim** (103052400075) - Ketua
2. **Muhammad Randi Anggara** (103052400071) - Anggota
3. **Muhamad Alexander** (103052400048) - Anggota
4. **Chavanraja Raynor Ma'mur** (103052400078) - Anggota
5. **Muhammad Nurchasan Ibrahimovic** (103052400089) - Anggota
6. **Wijdanadam Rafifilmi Nadarosula** (103052400027) - Anggota

---

## 📌 Ringkasan Eksekutif & Keselarasan Artefak
Sistem ini dibangun secara komprehensif oleh Senior Rekayasa Sistem Informasi dengan menyelaraskan secara ketat seluruh berkas spesifikasi yang ada di dalam repositori:

1. **`DS 2026 IS Requirements Specifications.docx`**:
   - Berpedoman pada standar **IEEE Std 830-1998**.
   - Mengimplementasikan seluruh **21 Use Cases (UC-01 s.d. UC-21)** dan **21 Kebutuhan Fungsional (FR-01 s.d. FR-21)**.
   - Menegakkan seluruh **Aturan Bisnis (BR-01 s.d. BR-12)**, kriteria penerimaan **AC-01 s.d. AC-10**, serta batasan non-fungsional (NFR).
2. **`103052400071_MUHAMMAD RANDI ANGGARA_DB SQL.sql`**:
   - Mengimplementasikan skema relasional 17 tabel (*roles, users, study_programs, students, lecturers, academic_periods, courses, class_groups, rooms, schedules, class_enrollments, meetings, attendance_sessions, attendances, leave_submissions, attendance_change_history, activity_logs*).
   - Memuat data inisial lengkap: 6 mahasiswa Sains Data, 1 dosen pengampu, 1 admin, 1 kaprodi, 6 pertemuan perkuliahan, dan **36 transaksi presensi nyata** selama 3 bulan.
   - Mengintegrasikan seluruh **9 Query Operasional & Analitik** (*GROUP BY, HAVING, persentase kehadiran, peringatan <80%, tren bulanan, dan metode pencatatan*).
3. **`UMLs.pdf`**:
   - Selaras dengan **Use Case Diagram**, **Class Diagram (Data Construct 3.2.3)**, **Sequence Diagram Pembukaan Sesi & Absensi QR (UC-04, UC-05)**, **Activity Diagram Validasi Absensi QR**, **Sequence Diagram Izin/Sakit (UC-09, UC-10)**, **Sequence Diagram Koreksi Status Absensi (UC-08)**, serta **State Machine Diagram** siklus hidup Sesi Absensi, Presensi, dan Pengajuan.

---

## 🧭 Matriks Ketertelusuran Fungsional (Traceability Matrix)

| Kode UC | Kode FR | Nama Fitur / Modul | Implementasi Kode & Endpoint |
| :--- | :--- | :--- | :--- |
| **UC-01** | **FR-01** | Autentikasi Pengguna & Pembatasan Percobaan Login | `app/services/auth_service.py` & `/login` |
| **UC-02** | **FR-02** | Pengelolaan Data Profil Mandiri | `app/services/auth_service.py` & `/profile` |
| **UC-03** | **FR-03** | Penayangan Jadwal Perkuliahan Mahasiswa & Dosen | `app/blueprints/mahasiswa.py` & `/jadwal` |
| **UC-04** | **FR-04** | Pembukaan Sesi Presensi & Pembuatan QR Code Dinamis/Statis | `app/services/attendance_service.py` & `/dosen/sesi/buka/<id>` |
| **UC-05** | **FR-05** | Pemindaian Presensi QR Code & Validasi Koordinat GPS | `app/services/attendance_service.py` & `/mahasiswa/scan` |
| **UC-06** | **FR-06** | Penutupan / Pembatalan Sesi Presensi Perkuliahan | `attendance_service.close_session()` & `/dosen/sesi/tutup/<id>` |
| **UC-07** | **FR-07** | Pemantauan Kehadiran Mahasiswa Secara Real-Time | `attendance_service.get_realtime_session_attendance()` & `/dosen/realtime/<id>` |
| **UC-08** | **FR-08** | Koreksi Status Presensi & Pencatatan Manual dengan Jejak Audit | `attendance_service.correct_attendance()` (Tabel `attendance_change_history`) |
| **UC-09** | **FR-09** | Pengajuan Izin / Sakit dengan Dokumen Bukti (Dispensasi/Dokter) | `app/services/leave_service.py` & `/mahasiswa/izin` |
| **UC-10** | **FR-10** | Verifikasi & Keputusan Pengajuan Izin/Sakit oleh Dosen Pengampu | `leave_service.verify_leave()` & `/dosen/verifikasi-izin` |
| **UC-11** | **FR-11** | Penayangan Riwayat Kehadiran & Persentase Kehadiran Mahasiswa | `app/services/report_service.py` & `/mahasiswa/riwayat` |
| **UC-12** | **FR-12** | Pengelolaan Akun Pengguna (CRUD, Toggle Status, Reset Sandi) | `app/services/academic_service.py` & `/admin/users` |
| **UC-13** | **FR-13** | Pengelolaan Master Data Akademik (MK, Kelas, Ruang, Periode) | `app/services/academic_service.py` & `/admin/akademik` |
| **UC-14** | **FR-14** | Manajemen Jadwal & Deteksi Bentrok Dosen, Ruang, Kelas, Waktu | `academic_service.check_schedule_clash()` & `/admin/jadwal` |
| **UC-15** | **FR-15** | Rekapitulasi Matriks Kehadiran Kelas & Mata Kuliah | `report_service.get_class_recap()` & `/dosen/rekap/<id>` |
| **UC-16** | **FR-16** | Dashboard Statistik Interaktif & Peringatan Kehadiran < 80% | `report_service.get_dashboard_stats()` & `/admin/dashboard` |
| **UC-17** | **FR-17** | Ekspor Laporan Kehadiran ke Format Excel (.xlsx), CSV, dan Cetak | `report_service.export_class_recap_excel()` (OpenPyXL) & `/export/excel` |
| **UC-18** | **FR-18** | Manajemen Hak Akses Berbasis Peran (RBAC Matrix) | `@role_required` Decorator & `/admin/hak-akses` |
| **UC-19** | **FR-19** | Penelusuran Log Audit Aktivitas Sistem (Activity Logs) | `app/services/audit_service.py` & `/admin/logs` |
| **UC-20** | **FR-20** | Reset & Pemulihan Kata Sandi Akun | `auth_service.reset_password()` & `/reset-password` |
| **UC-21** | **FR-21** | Pengakhiran Sesi Autentikasi Pengguna (Logout) | `/logout` |

---

## 🔑 Akun & Kredensial Pengujian (Demo Login)
Seluruh akun telah diinisialisasi secara otomatis ke basis data dengan kata sandi default: **`password123`**.  
Pada halaman login tersedia tombol **Akses Cepat Pengujian (1-Click Fill)** untuk kemudahan evaluasi:

| Peran (Role) | Nomor Identitas (NIM/NIP) | Email Login | Kata Sandi | Keterangan Akun |
| :--- | :--- | :--- | :--- | :--- |
| **ADMIN** | `ADM001` | `admin@university.ac.id` | `password123` | Administrator Pengelola Sistem Akademik |
| **DOSEN** | `D1001` | `andi@university.ac.id` | `password123` | Dr. Andi Pratama (Pengampu Rekayasa SI) |
| **MAHASISWA** | `103052400071` | `randi@student.ac.id` | `password123` | Muhammad Randi Anggara (Kelas DS-48-01) |
| **MAHASISWA** | `103052400075` | `muflih@student.ac.id` | `password123` | Muflih Rafif Ibrahim (Ketua Tim) |
| **MAHASISWA** | `103052400027` | `wijdan@student.ac.id` | `password123` | Wijdanadam (Test Case Kehadiran 50% < 80%) |
| **KAPRODI** | `KAP001` | `kaprodi@university.ac.id` | `password123` | Prof. Dr. Hendra Wijaya (Pimpinan S1 DS) |

---

## ⚙️ Petunjuk Menjalankan Aplikasi

### 1. Prasyarat
- **Python 3.10+** ([python.org/downloads](https://www.python.org/downloads/)), centang *Add python.exe to PATH* saat instalasi.
- **Git** ([git-scm.com](https://git-scm.com/download/win)) atau GitHub Desktop, untuk mengambil repositori.
- MySQL **tidak wajib**: secara bawaan aplikasi memakai SQLite.

### 2. Cara Cepat di Windows (laptop / PC baru)
```bash
git clone <url-repositori> RSI
cd RSI
```
Lalu klik dua kali:
1. **`setup.bat`**: membuat `venv`, memasang dependensi, dan membuat `.env` (mode SQLite). Cukup sekali.
2. **`run.bat`**: menjalankan server dan membuka browser ke `http://127.0.0.1:5000`.

Pada run pertama, database `absensi_qr.db` beserta seluruh data demo dibuat otomatis.

Cara manual (tanpa .bat):
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python run.py
```

### 3. Memakai MySQL (opsional)
- Pasang MySQL Server 8.0, lalu buat database kosong:
  ```sql
  CREATE DATABASE db_absensi_qr CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  ```
- Di file `.env`, ubah `DB_TYPE=mysql` dan isi `MYSQL_USER`, `MYSQL_PASSWORD`, dan pengaturan lainnya.
- Jalankan `run.bat`. Jika tabel belum ada, skema dan data demo dibuat otomatis. Tabel tambahan (override persentase) dan akun Kaprodi juga ditambahkan otomatis pada database lama.
- Jangan menjalankan file SQL proyek langsung pada database yang sudah berisi data, karena file tersebut diawali `DROP DATABASE`.

Lupa password atau akun terkunci? Jalankan `venv\Scripts\python.exe reset_password.py` untuk mengembalikan semua akun ke `password123`.

### 4. Akses Melalui Peramban (Browser)
Buka URL berikut pada Google Chrome atau peramban modern lainnya:
```
http://127.0.0.1:5000
```

---

## 🧪 Skenario Pengujian & Verifikasi Aturan Bisnis

1. **Pengujian Peringatan Kehadiran Kritis &lt; 80% (BR-10 & Query 6 SQL)**:
   - Masuk sebagai mahasiswa **Wijdanadam** (`103052400027` / `password123`).
   - Sistem akan langsung menampilkan **Banner Peringatan Merah Kritis** di Dashboard bahwa persentase kehadirannya adalah **50.0%** (&lt; 80%).
2. **Pengujian Pembuatan QR Dinamis & Layar Proyektor (UC-04 & BR-12)**:
   - Masuk sebagai Dosen **Dr. Andi Pratama** (`andi@university.ac.id`).
   - Buka menu **Kelas & Pertemuan** &rarr; Pilih pertemuan &rarr; **Buka Sesi Presensi**.
   - Pilih mode **DYNAMIC** &rarr; Buka Layar Proyektor. Token QR akan secara visual dan otomatis berganti setiap 30 detik untuk mencegah kecurangan.
3. **Pengujian Validasi Presensi Siswa (UC-05, BR-01, BR-03, BR-05)**:
   - Masuk sebagai Mahasiswa &rarr; Buka **Pindai Presensi (Scan)**.
   - Kamera scanner otomatis aktif; terdapat pendeteksi geolokasi koordinat GPS (Haversine formula).
   - Melakukan presensi ganda otomatis ditolak sesuai aturan **BR-01**.
4. **Pengujian Koreksi Status & Audit Trail (UC-08, BR-06, BR-08, BR-11)**:
   - Masuk sebagai Dosen &rarr; Buka layar **Live Pantau**.
   - Klik tombol **Koreksi** pada salah satu mahasiswa. Sistem mewajibkan pengisian alasan perubahan dan menyimpannya secara otomatis ke tabel `attendance_change_history` dan `activity_logs`.
5. **Pengujian Deteksi Bentrok Jadwal (UC-14 & AC-09)**:
   - Masuk sebagai Admin &rarr; Buka **Jadwal & Bentrok** &rarr; Buat jadwal baru dengan ruang atau jam yang bersinggungan. Sistem secara otomatis menolak dan memunculkan notifikasi detail bentrok ruang / dosen.
6. **Pengujian Ekspor Laporan Excel & CSV (UC-17)**:
   - Pada halaman Rekapitulasi Kelas Dosen atau Kaprodi, klik **Unduh Excel (.xlsx)**. File spreadsheet resmi dengan format tabel dan pewarnaan otomatis langsung terunduh.

