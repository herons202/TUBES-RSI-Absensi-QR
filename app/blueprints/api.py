from flask import Blueprint, request, jsonify, session
from app.services.attendance_service import (
    record_attendance_via_qr, refresh_qr_token, get_realtime_session_attendance
)
from app.database import query_db

api_bp = Blueprint('api', __name__, url_prefix='/api')

@api_bp.route('/attendance/scan', methods=['POST'])
def api_scan():
    """Endpoint API untuk memproses presensi dari kamera scanner atau token QR."""
    if 'user_id' not in session or session.get('role_name') != 'MAHASISWA':
        return jsonify({'success': False, 'message': 'Autentikasi mahasiswa diperlukan.'}), 401

    data = request.get_json() or {}
    token = data.get('qr_token', '').strip()

    success, msg, res_data = record_attendance_via_qr(session['user_id'], token)
    return jsonify({
        'success': success,
        'message': msg,
        'data': res_data
    }), (200 if success else 400)

@api_bp.route('/attendance/session/<int:session_id>/token', methods=['GET', 'POST'])
def api_session_token(session_id):
    """Mengambil atau memperbarui token QR dinamis (BR-12)."""
    if 'user_id' not in session or session.get('role_name') != 'DOSEN':
        return jsonify({'success': False, 'message': 'Hanya dosen pengampu yang berwenang.'}), 401

    if request.method == 'POST':
        success, msg, new_token = refresh_qr_token(session_id, session['user_id'])
        return jsonify({'success': success, 'message': msg, 'qr_token': new_token})
    else:
        sess = query_db("SELECT qr_token, session_status, expires_at FROM attendance_sessions WHERE session_id = ?", (session_id,), one=True)
        if not sess:
            return jsonify({'success': False, 'message': 'Sesi tidak ditemukan.'}), 404
        return jsonify({
            'success': True,
            'qr_token': sess['qr_token'],
            'session_status': sess['session_status'],
            'expires_at': sess['expires_at']
        })

@api_bp.route('/attendance/session/<int:session_id>/realtime')
def api_session_realtime(session_id):
    """Endpoint polling live kehadiran real-time untuk dosen (UC-07)."""
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = get_realtime_session_attendance(session_id)
    if not data:
        return jsonify({'success': False, 'message': 'Sesi tidak ditemukan.'}), 404

    return jsonify({
        'success': True,
        'data': data
    })

