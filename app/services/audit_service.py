import json
from flask import request
from app.database import execute_db

def log_activity(user_id, activity, module_name, entity_type=None, entity_id=None, old_data=None, new_data=None, status='SUCCESS'):
    """
    Mencatat jejak audit aktivitas ke tabel activity_logs (FR-19, NFR-SE-06).
    """
    ip_addr = request.remote_addr if request else '127.0.0.1'
    user_agent = request.user_agent.string if request and request.user_agent else 'System/Internal'
    
    old_json = json.dumps(old_data) if old_data is not None else None
    new_json = json.dumps(new_data) if new_data is not None else None

    query = '''
        INSERT INTO activity_logs (
            user_id, activity, module_name, entity_type, entity_id,
            old_data, new_data, ip_address, user_agent, activity_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    '''
    try:
        execute_db(query, (
            user_id, activity, module_name, entity_type, entity_id,
            old_json, new_json, ip_addr, user_agent[:250], status
        ))
    except Exception as e:
        print(f"[Audit Log Error] {e}")

