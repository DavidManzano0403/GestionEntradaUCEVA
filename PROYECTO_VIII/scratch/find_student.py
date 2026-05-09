import sqlite3
import os

DB_PATH = "acceso.db"
codigo = "240222000"

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
estudiante = conn.execute("SELECT * FROM estudiantes WHERE codigo=?", (codigo,)).fetchone()
conn.close()

if estudiante:
    print(f"Estudiante encontrado: {dict(estudiante)}")
else:
    print(f"Estudiante con código {codigo} no encontrado en la base de datos.")
