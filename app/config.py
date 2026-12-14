import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'rsi-telkom-ds-2026-qr-absensi-secret-key-998877')
    DB_TYPE = os.environ.get('DB_TYPE', 'sqlite').lower()
    DB_PATH = os.environ.get('DB_PATH', os.path.join(BASE_DIR, 'absensi_qr.db'))
    MYSQL_HOST = os.environ.get('MYSQL_HOST', '127.0.0.1')
    MYSQL_PORT = int(os.environ.get('MYSQL_PORT', '3306'))
    MYSQL_DATABASE = os.environ.get('MYSQL_DATABASE', 'db_absensi_qr')
    MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
    UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER', os.path.join(BASE_DIR, 'app', 'static', 'uploads', 'leave_docs'))
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max limit
    ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg'}
    
    # Konfigurasi Bisnis (Aturan SRS BR-01 s.d. BR-12)
    MIN_ATTENDANCE_PERCENTAGE = 80.0  # BR-10: Peringatan jika < 80%
    DYNAMIC_QR_EXPIRY_SECONDS = 30    # Masa berlaku token QR dinamis (detik)
    DEFAULT_SESSION_DURATION_MINUTES = 30 # Default durasi sesi
    DEFAULT_LATE_THRESHOLD_MINUTES = 15   # Batas keterlambatan default

