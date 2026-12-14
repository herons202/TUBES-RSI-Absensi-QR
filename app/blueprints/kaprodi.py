from flask import Blueprint, render_template, session
from app.blueprints.auth import role_required
from app.services.report_service import get_dashboard_stats
from app.services.academic_service import get_academic_summary

kaprodi_bp = Blueprint('kaprodi', __name__, url_prefix='/kaprodi')

@kaprodi_bp.route('/dashboard')
@role_required('KAPRODI')
def dashboard():
    """UC-16 & FR-16: Dashboard Pimpinan / Ketua Program Studi."""
    stats = get_dashboard_stats('KAPRODI', session['user_id'])
    return render_template('kaprodi/dashboard.html', stats=stats)

@kaprodi_bp.route('/statistik')
@role_required('KAPRODI')
def statistik():
    stats = get_dashboard_stats('KAPRODI', session['user_id'])
    return render_template('kaprodi/statistik.html', stats=stats)

@kaprodi_bp.route('/rekap')
@role_required('KAPRODI')
def rekap():
    """UC-15: Rekapitulasi kelas di bawah program studi."""
    academic_data = get_academic_summary()
    return render_template('kaprodi/rekap.html', classes=academic_data['classes'])

