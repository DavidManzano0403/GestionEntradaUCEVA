import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "acceso.db")

def get_connection():
    """Retorna una conexión a la base de datos."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Permite acceder a columnas por nombre
    return conn

def crear_tablas():
    """Crea las tablas si no existen."""
    conn = get_connection()
    cursor = conn.cursor()

    # Tabla de estudiantes
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS estudiantes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo      TEXT    NOT NULL UNIQUE,   -- Código universitario único
            nombre      TEXT    NOT NULL,
            carrera     TEXT    NOT NULL,
            foto        TEXT    DEFAULT 'sin_foto.png',
            activo      INTEGER DEFAULT 1,         -- 1 = activo, 0 = bloqueado
            creado_en   TEXT    DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # Tabla de registros de acceso
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS accesos (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo_qr       TEXT    NOT NULL,      -- QR escaneado
            estudiante_id   INTEGER,               -- NULL si no fue encontrado
            decision        TEXT    NOT NULL,      -- 'permit' o 'deny'
            dispositivo     TEXT    DEFAULT 'esp32_acceso_01',
            fecha_hora      TEXT    DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (estudiante_id) REFERENCES estudiantes(id)
        )
    """)

    # Tabla de visitantes (autorizados manualmente por el guardia)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS visitantes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre      TEXT    NOT NULL,
            motivo      TEXT,
            autorizado_por TEXT DEFAULT 'guardia',
            fecha_hora  TEXT    DEFAULT (datetime('now', 'localtime'))
        )
    """)

    conn.commit()
    conn.close()
    print("✅ Tablas creadas correctamente.")

# ─── Funciones de estudiantes ─────────────────────────────────────────────────

def agregar_estudiante(codigo, nombre, carrera, foto="sin_foto.png"):
    """Agrega un nuevo estudiante a la base de datos."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO estudiantes (codigo, nombre, carrera, foto)
            VALUES (?, ?, ?, ?)
        """, (codigo, nombre, carrera, foto))
        conn.commit()
        print(f"✅ Estudiante agregado: {nombre} ({codigo})")
        return True
    except sqlite3.IntegrityError:
        print(f"⚠️  El código {codigo} ya existe en la base de datos.")
        return False
    finally:
        conn.close()

def buscar_estudiante(codigo):
    """Busca un estudiante por su código QR. Retorna el estudiante o None."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM estudiantes WHERE codigo = ? AND activo = 1", (codigo,))
    estudiante = cursor.fetchone()
    conn.close()
    return estudiante

def listar_estudiantes():
    """Lista todos los estudiantes registrados."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT codigo, nombre, carrera, activo FROM estudiantes ORDER BY nombre")
    estudiantes = cursor.fetchall()
    conn.close()
    return estudiantes

def desactivar_estudiante(codigo):
    """Desactiva un estudiante (no lo elimina, solo lo bloquea)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE estudiantes SET activo = 0 WHERE codigo = ?", (codigo,))
    conn.commit()
    conn.close()
    print(f"🚫 Estudiante {codigo} desactivado.")

def eliminar_estudiante(codigo):
    """Elimina permanentemente un estudiante de la base de datos."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM estudiantes WHERE codigo = ?", (codigo,))
    conn.commit()
    conn.close()
    print(f"🗑️ Estudiante {codigo} eliminado permanentemente.")

# ─── Funciones de accesos ─────────────────────────────────────────────────────

def registrar_acceso(codigo_qr, decision, estudiante_id=None, dispositivo="esp32_acceso_01"):
    """Registra un evento de acceso en la base de datos."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO accesos (codigo_qr, estudiante_id, decision, dispositivo)
        VALUES (?, ?, ?, ?)
    """, (codigo_qr, estudiante_id, decision, dispositivo))
    conn.commit()
    conn.close()

def obtener_accesos(limite=50):
    """Retorna los últimos N registros de acceso con info del estudiante."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            a.fecha_hora,
            a.codigo_qr,
            COALESCE(e.nombre, 'Desconocido') AS nombre,
            COALESCE(e.carrera, '-') AS carrera,
            a.decision,
            a.dispositivo
        FROM accesos a
        LEFT JOIN estudiantes e ON a.estudiante_id = e.id
        ORDER BY a.fecha_hora DESC
        LIMIT ?
    """, (limite,))
    accesos = cursor.fetchall()
    conn.close()
    return accesos

if __name__ == "__main__":
    crear_tablas()
    print("Base de datos lista en:", DB_PATH)
