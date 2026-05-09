import sqlite3
import os

DB_PATH = "acceso.db"
if os.path.exists(DB_PATH):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.execute("PRAGMA table_info(accesos)")
    columns = [row[1] for row in cursor.fetchall()]
    print(f"Columns in 'accesos': {columns}")
    conn.close()
else:
    print("Database not found")
