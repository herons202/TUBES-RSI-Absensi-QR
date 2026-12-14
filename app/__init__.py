import os
from flask import Flask, session, g
from app.config import Config
from app.database import close_db, init_db, query_db

def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    # Pastikan direktori upload tersedia
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Teardown database
    app.teardown_appcontext(close_db)

    # Inisialisasi basis data jika belum ada
    with app.app_context():
        init_db(app)

    # Filter Jinja kustom
    @app.template_filter('datetime_format')
    def datetime_format(value, format='%d %b %Y, %H:%M'):
        if not value:
            return '-'
        try:
            from datetime import datetime
            if isinstance(value, str):
                dt = datetime.strptime(value.split('.')[0], '%Y-%m-%d %H:%M:%S' if ' ' in value else '%Y-%m-%d')
            else:
                dt = value
            return dt.strftime(format)
        except Exception:
            return str(value)

    @app.template_filter('time_format')
    def time_format(value):
        if value is None or value == '':
            return '-'
        from datetime import datetime, time, timedelta
        if isinstance(value, timedelta):
            total_seconds = int(value.total_seconds())
            hours = (total_seconds // 3600) % 24
            minutes = (total_seconds % 3600) // 60
            return f'{hours:02d}:{minutes:02d}'
        if isinstance(value, (time, datetime)):
            return value.strftime('%H:%M')
        return str(value)[:5]

    @app.context_processor
    def inject_global_data():
        user = None
        if 'user_id' in session:
            user = {
                'user_id': session.get('user_id'),
                'identity_number': session.get('identity_number'),
                'full_name': session.get('full_name'),
                'email': session.get('email'),
                'role_id': session.get('role_id'),
                'role_name': session.get('role_name')
            }
        return {
            'current_user': user,
            'app_title': 'Sistem Informasi Absensi QR Code',
            'prodi_name': 'Sains Data - Telkom University'
        }

    # Registrasi Blueprints
    from app.blueprints.auth import auth_bp
    from app.blueprints.mahasiswa import mahasiswa_bp
    from app.blueprints.dosen import dosen_bp
    from app.blueprints.admin import admin_bp
    from app.blueprints.kaprodi import kaprodi_bp
    from app.blueprints.api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(mahasiswa_bp)
    app.register_blueprint(dosen_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(kaprodi_bp)
    app.register_blueprint(api_bp)

    return app

