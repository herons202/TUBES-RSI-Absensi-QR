import os
from app import create_app

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    host = os.environ.get('HOST', '127.0.0.1')
    print("=" * 60)
    print("SISTEM INFORMASI ABSENSI MAHASISWA VIA QR CODE")
    print("Mata Kuliah: Rekayasa Sistem Informasi (CDK3FAB3)")
    print("Program Studi Sarjana Sains Data - Telkom University")
    print(f"Server berjalan di: http://{host}:{port}")
    print("=" * 60)
    app.run(host=host, port=port, debug=True)

