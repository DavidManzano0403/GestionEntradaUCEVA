import sqlite3
conn = sqlite3.connect('acceso.db')
conn.row_factory = sqlite3.Row
rows = conn.execute('SELECT * FROM dispositivos').fetchall()
for r in rows:
    print(dict(r))
conn.close()
