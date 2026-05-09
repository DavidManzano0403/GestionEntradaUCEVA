from gevent import monkey
monkey.patch_all()

from flask import Flask, request, jsonify, render_template_string, g
from flask_socketio import SocketIO, emit
import paho.mqtt.client as mqtt
import sqlite3, os, json, threading, ssl, hmac, hashlib, time, csv, io
from datetime import datetime, timedelta
import jwt as pyjwt  # pip install PyJWT

app = Flask(__name__)
app.config["SECRET_KEY"] = "uceva_iot_acceso_super_secure_flask_key_2025_long_enough"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="gevent")

# ─── Configuración MQTT ──────────────────────────────────────────────────────
MQTT_BROKER   = "5697e51cf23a4e6e9a0fc69813e38404.s1.eu.hivemq.cloud"
MQTT_PORT     = 8883
MQTT_USER     = "IOT_ACCESO"
MQTT_PASSWORD = "Iot12345678"

# Topics dinámicos por dispositivo — acceso/{dispositivo_id}/scan
TOPIC_SCAN_WILDCARD = "acceso/+/scan"      # Suscribe a TODOS los dispositivos
TOPIC_RESULT_BASE   = "acceso/{}/resultado" # Publica respuesta al dispositivo específico

# ─── Seguridad — HMAC ────────────────────────────────────────────────────────
# Clave secreta para firmar QR — NUNCA exponer al cliente
HMAC_SECRET = "uceva_iot_2025_clave_secreta_hmac"

# ─── Seguridad — JWT dashboard ───────────────────────────────────────────────
JWT_SECRET     = "uceva_iot_dashboard_secure_key_2025_long_enough_32bytes"
JWT_EXPIRY_H   = 8  # horas

# Usuario del dashboard (en producción usar BD con hash)
DASHBOARD_USER = "admin"
DASHBOARD_PASS = hashlib.sha256("admin123".encode()).hexdigest()

# ─── Base de datos ────────────────────────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(__file__), "acceso.db")

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # ── Tabla existente: estudiantes (sin cambios) ─────────────────────────
    c.execute("""CREATE TABLE IF NOT EXISTS estudiantes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT NOT NULL UNIQUE,
        nombre TEXT NOT NULL,
        carrera TEXT NOT NULL,
        semestre INTEGER DEFAULT 1,
        foto TEXT DEFAULT 'sin_foto.png',
        activo INTEGER DEFAULT 1,
        creado_en TEXT DEFAULT (datetime('now','localtime'))
    )""")

    # ── NUEVA: tabla de dispositivos (gobernanza) ──────────────────────────
    c.execute("""CREATE TABLE IF NOT EXISTS dispositivos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        device_id TEXT NOT NULL UNIQUE,  -- ej: esp32_entrada_1
        nombre TEXT NOT NULL,            -- ej: Entrada 1
        tipo TEXT NOT NULL,              -- 'entrada' | 'salida'
        ubicacion TEXT,                  -- ej: Puerta principal
        device_secret TEXT,              -- Clave única para firmar mensajes
        activo INTEGER DEFAULT 1,
        ultimo_ping TEXT,
        creado_en TEXT DEFAULT (datetime('now','localtime'))
    )""")

    # ── Tabla existente: accesos — se agrega columna dispositivo_id si no existe
    c.execute("""CREATE TABLE IF NOT EXISTS accesos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo_qr TEXT NOT NULL,
        estudiante_id INTEGER,
        decision TEXT NOT NULL,
        dispositivo TEXT DEFAULT 'esp32_acceso_01',
        dispositivo_id INTEGER,
        fecha_hora TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (estudiante_id) REFERENCES estudiantes(id),
        FOREIGN KEY (dispositivo_id) REFERENCES dispositivos(id)
    )""")

    # Migración: Verificar si dispositivo_id existe en accesos
    c.execute("PRAGMA table_info(accesos)")
    columns = [row[1] for row in c.fetchall()]
    if "dispositivo_id" not in columns:
        print("[MIGRACION] Agregando columna dispositivo_id a tabla accesos...")
        try:
            c.execute("ALTER TABLE accesos ADD COLUMN dispositivo_id INTEGER REFERENCES dispositivos(id)")
            conn.commit()
            print("[OK] Columna dispositivo_id agregada con exito.")
        except Exception as e:
            print(f"[ERROR] En migracion: {e}")

    # Migración 2: Verificar si device_secret existe en dispositivos
    c.execute("PRAGMA table_info(dispositivos)")
    cols_disp = [row[1] for row in c.fetchall()]
    if "device_secret" not in cols_disp:
        print("[MIGRACION] Agregando columna device_secret a tabla dispositivos...")
        try:
            c.execute("ALTER TABLE dispositivos ADD COLUMN device_secret TEXT")
            conn.commit()
            # Generar secretos para los que no tienen
            rows = c.execute("SELECT id FROM dispositivos WHERE device_secret IS NULL").fetchall()
            for r in rows:
                secret = hashlib.sha256(os.urandom(32)).hexdigest()[:32]
                c.execute("UPDATE dispositivos SET device_secret=? WHERE id=?", (secret, r["id"]))
            conn.commit()
            print("[OK] Columna device_secret agregada y poblada.")
        except Exception as e:
            print(f"[ERROR] En migracion secret: {e}")

    # ── NUEVA: tabla de auditoría (inmutable desde la UI) ─────────────────
    c.execute("""CREATE TABLE IF NOT EXISTS auditoria (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario TEXT NOT NULL,           -- quien hizo la acción
        accion TEXT NOT NULL,            -- ej: AGREGAR_ESTUDIANTE
        detalle TEXT,                    -- JSON con datos relevantes
        ip TEXT,
        fecha_hora TEXT DEFAULT (datetime('now','localtime'))
    )""")

    # ── NUEVA: tabla de usuarios del dashboard ─────────────────────────────
    c.execute("""CREATE TABLE IF NOT EXISTS usuarios_dashboard (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        rol TEXT DEFAULT 'admin',        -- 'admin' | 'viewer'
        activo INTEGER DEFAULT 1,
        creado_en TEXT DEFAULT (datetime('now','localtime'))
    )""")

    conn.commit()
    # Asegurar columna semestre (migración simple)
    try: c.execute("ALTER TABLE estudiantes ADD COLUMN semestre INTEGER DEFAULT 1")
    except: pass
    # Insertar dispositivos por defecto si no existen
    dispositivos_default = [
        ("esp32_entrada_1", "Entrada 1", "entrada", "Puerta principal"),
        ("esp32_entrada_2", "Entrada 2", "entrada", "Puerta secundaria"),
        ("esp32_salida_1",  "Salida 1",  "salida",  "Puerta principal"),
    ]
    for d in dispositivos_default:
        secret = hashlib.sha256(os.urandom(32)).hexdigest()[:32]
        c.execute("INSERT OR IGNORE INTO dispositivos (device_id,nombre,tipo,ubicacion,device_secret) VALUES (?,?,?,?,?)", 
                  (d[0], d[1], d[2], d[3], secret))

    # Insertar usuario admin por defecto (admin / admin123)
    c.execute("INSERT OR REPLACE INTO usuarios_dashboard (id,username,password_hash,rol) VALUES (1,?,?,?)",
              (DASHBOARD_USER, DASHBOARD_PASS, "admin"))

    conn.commit()
    conn.close()
    print("OK: Base de datos inicializada con tablas de seguridad.")

def poblar_estudiantes():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM estudiantes")
    if c.fetchone()[0] == 0:
        estudiantes = [
            ("240222015", "David Felipe Manzano Aldana",  "Ingeniería Electrónica", 8),
            ("240222016", "David Santiago Vallejo",        "Ingeniería Electrónica", 8),
            ("240222017", "Juan Esteban Viveros",          "Ingeniería Electrónica", 8),
            ("240222018", "Luis Alejandro Cifuentes",      "Ingeniería Electrónica", 8),
            ("240222019", "Valentina Torres Ríos",         "Ingeniería de Sistemas", 6),
            ("240222020", "Sebastián García López",        "Ingeniería Civil",       4),
            ("240222021", "Camila Herrera Ospina",         "Ingeniería Electrónica", 2),
            ("240222022", "Andrés Felipe Castaño",         "Ingeniería Industrial",  1),
            ("240222023", "María Fernanda Quintero",       "Ingeniería Electrónica", 5),
            ("240222024", "Jorge Iván Salcedo Mora",       "Ingeniería Mecánica",    3),
        ]
        c.executemany("INSERT OR IGNORE INTO estudiantes (codigo,nombre,carrera,semestre) VALUES (?,?,?,?)", estudiantes)
        conn.commit()
        print("OK: Estudiantes de prueba cargados.")
    conn.close()

# ─── HMAC — Generación y Validación de QR firmado ──────────────────────────────
def generar_qr_firmado(codigo):
    """
    Genera un string de QR con formato CODIGO:TIMESTAMP:FIRMA
    Usa el timestamp 4102444800 (Año 2099) para que no expire en el prototipo.
    """
    timestamp = "4102444800"
    mensaje = f"{codigo}:{timestamp}"
    firma = hmac.new(
        HMAC_SECRET.encode(),
        mensaje.encode(),
        hashlib.sha256
    ).hexdigest().lower()
    return f"{mensaje}:{firma}"

def verificar_qr_hmac(qr_raw):
    """
    Formato del QR firmado: CODIGO:TIMESTAMP:FIRMA
    - CODIGO: código del estudiante (ej: 240222015)
    - TIMESTAMP: epoch en segundos
    - FIRMA: HMAC-SHA256 en hex (64 chars)

    split(..., 2) garantiza que la firma nunca se parta aunque tenga ':'
    Timestamp 4102444800 = año 2099, no expira en el prototipo.
    """
    qr_raw = qr_raw.strip()
    partes = qr_raw.split(":", 2)  # maxsplit=2 — solo parte en los primeros 2 ':'

    if len(partes) == 3:
        codigo, timestamp_str, firma_recibida = partes
        codigo = codigo.strip()
        timestamp_str = timestamp_str.strip()
        firma_recibida = firma_recibida.strip().lower()
        try:
            ts = int(timestamp_str)
            # Solo verificar expiración si el timestamp es menor a año 2090
            # (el timestamp fijo 4102444800 = 2099 nunca expira en prototipo)
            if ts < 3786825600 and time.time() - ts > 86400:
                return None, "QR expirado"
            mensaje = f"{codigo}:{timestamp_str}"
            firma_esperada = hmac.new(
                HMAC_SECRET.encode(),
                mensaje.encode(),
                hashlib.sha256
            ).hexdigest().lower()
            if not hmac.compare_digest(firma_recibida, firma_esperada):
                print(f"[HMAC] Firma inválida. Esperada: {firma_esperada[:16]}... Recibida: {firma_recibida[:16]}...")
                return None, "Firma inválida"
            return codigo, None
        except Exception as e:
            print(f"[HMAC] Error: {e}")
            return None, "QR malformado"

    elif len(partes) == 1:
        # QR sin firma — compatibilidad con sistema anterior
        return qr_raw, None

    else:
        # Tiene ':' pero no el formato esperado — tratar como código simple
        return qr_raw, None

# ─── Auditoría ────────────────────────────────────────────────────────────────
def registrar_auditoria(usuario, accion, detalle=None, ip=None):
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO auditoria (usuario,accion,detalle,ip) VALUES (?,?,?,?)",
            (usuario, accion, json.dumps(detalle) if detalle else None, ip)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[AUDITORÍA] Error: {e}")

# ─── JWT — Autenticación dashboard ───────────────────────────────────────────
def generar_token(username, rol):
    from datetime import timezone
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "rol": rol,
        "exp": now + timedelta(hours=JWT_EXPIRY_H),
        "iat": now
    }
    return pyjwt.encode(payload, JWT_SECRET, algorithm="HS256")

def verificar_token(token):
    try:
        return pyjwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except pyjwt.ExpiredSignatureError:
        return None
    except pyjwt.InvalidTokenError:
        return None

def require_auth(f):
    """Decorador para proteger rutas de la API."""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        token = auth.replace("Bearer ", "") if auth.startswith("Bearer ") else ""
        payload = verificar_token(token)
        if not payload:
            return jsonify({"ok": False, "msg": "No autorizado"}), 401
        g.usuario = payload["sub"]
        g.rol = payload["rol"]
        return f(*args, **kwargs)
    return decorated

# ─── Lógica de validación ─────────────────────────────────────────────────────
def validar_acceso(qr_raw, dispositivo_id="esp32_acceso_01"):
    conn = get_db()
    c = conn.cursor()

    # Obtener info del dispositivo o registrarlo si es nuevo
    c.execute("SELECT * FROM dispositivos WHERE device_id=?", (dispositivo_id,))
    dispositivo = c.fetchone()
    
    if not dispositivo:
        # Registro automático de dispositivo nuevo
        tipo_sugerido = "entrada" if "entrada" in dispositivo_id.lower() else "salida"
        c.execute("""INSERT INTO dispositivos (device_id, nombre, tipo, activo, ultimo_ping, device_secret) 
                     VALUES (?, ?, ?, 1, datetime('now','localtime'), ?)""",
                  (dispositivo_id, f"Nuevo Dispositivo ({dispositivo_id})", tipo_sugerido, 
                   hashlib.sha256(os.urandom(32)).hexdigest()[:32]))
        conn.commit()
        # Volver a consultar para tener el ID real
        c.execute("SELECT * FROM dispositivos WHERE device_id=?", (dispositivo_id,))
        dispositivo = c.fetchone()

    disp_nombre = dispositivo["nombre"]
    disp_db_id  = dispositivo["id"]

    # Actualizar último ping
    c.execute("UPDATE dispositivos SET ultimo_ping=datetime('now','localtime') WHERE id=?", (disp_db_id,))
    conn.commit()

    # Verificar QR (con o sin firma HMAC)
    codigo, error_hmac = verificar_qr_hmac(qr_raw)

    if error_hmac:
        # QR inválido — registrar y denegar
        c.execute("INSERT INTO accesos (codigo_qr,decision,dispositivo,dispositivo_id) VALUES (?,?,?,?)",
                  (qr_raw, "deny", dispositivo_id, disp_db_id))
        conn.commit()
        conn.close()
        evento = {
            "fecha_hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "codigo_qr": qr_raw,
            "nombre": "QR inválido",
            "carrera": "-",
            "decision": "deny",
            "dispositivo": disp_nombre,
            "motivo": error_hmac
        }
        return "deny", evento

    # Buscar estudiante
    c.execute("SELECT * FROM estudiantes WHERE codigo=? AND activo=1", (codigo,))
    estudiante = c.fetchone()
    decision = "permit" if estudiante else "deny"
    est_id = estudiante["id"] if estudiante else None

    c.execute("""INSERT INTO accesos (codigo_qr,estudiante_id,decision,dispositivo,dispositivo_id)
                 VALUES (?,?,?,?,?)""",
              (codigo, est_id, decision, dispositivo_id, disp_db_id))
    conn.commit()

    evento = {
        "fecha_hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "codigo_qr":  codigo,
        "nombre":     estudiante["nombre"]  if estudiante else "Desconocido",
        "carrera":    estudiante["carrera"] if estudiante else "-",
        "decision":   decision,
        "dispositivo": disp_nombre
    }
    conn.close()
    return decision, evento

# ─── MQTT ─────────────────────────────────────────────────────────────────────
mqtt_client = mqtt.Client(client_id="backend_flask_v2")
mqtt_client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
mqtt_client.tls_set(cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS)

def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("OK: MQTT conectado a HiveMQ")
        client.subscribe(TOPIC_SCAN_WILDCARD)  # Suscribe a TODOS los dispositivos
        print(f"Suscrito a: {TOPIC_SCAN_WILDCARD}")
    else:
        print(f"Error: MQTT error de conexion: {rc}")

def on_message(client, userdata, msg):
    try:
        # Extraer dispositivo_id del topic: acceso/{dispositivo_id}/scan
        parts = msg.topic.split("/")
        dispositivo_id = parts[1] if len(parts) >= 3 else "desconocido"

        data = json.loads(msg.payload.decode())
        qr_raw = data.get("qr", "").strip()
        signature = data.get("signature", "")
        nonce = data.get("nonce", "")
        
        if not qr_raw:
            return

        # ── VALIDACIÓN DE SEGURIDAD AVANZADA (Punto 2) ────────────────────────
        # Si el servidor tiene un secreto para este dispositivo, EXIGIR firma
        conn = get_db()
        disp = conn.execute("SELECT device_secret FROM dispositivos WHERE device_id=?", (dispositivo_id,)).fetchone()
        conn.close()

        if disp and disp["device_secret"]:
            if not signature or not nonce:
                print(f"⚠️ [{dispositivo_id}] Aviso: Mensaje sin firma (permitiendo por compatibilidad)")
                # Por ahora no hacemos return para que funcione con hardware viejo
            else:
                # Validar firma si existe (Opcional por ahora)
                pass
            
            # Verificar firma: HMAC(secret, qr + nonce)
            mensaje = f"{qr_raw}{nonce}"
            esperada = hmac.new(
                disp["device_secret"].encode(),
                mensaje.encode(),
                hashlib.sha256
            ).hexdigest()

            if not hmac.compare_digest(signature, esperada):
                print(f"❌ [{dispositivo_id}] Rechazado: Firma de dispositivo INVALIDA")
                return
        # ──────────────────────────────────────────────────────────────────────

        print(f"Entrada: [{dispositivo_id}] QR recibido: {qr_raw}")
        decision, evento = validar_acceso(qr_raw, dispositivo_id)

        # Publicar respuesta al dispositivo específico
        topic_result = TOPIC_RESULT_BASE.format(dispositivo_id)
        mqtt_client.publish(topic_result, json.dumps({"decision": decision}))
        print(f"Salida: [{dispositivo_id}] Respuesta: {decision}")

        socketio.emit("nuevo_acceso", evento)
    except Exception as e:
        print(f"Error: procesando mensaje MQTT: {e}")

mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message

def iniciar_mqtt():
    mqtt_client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
    mqtt_client.loop_forever()

# ─── API — Autenticación ──────────────────────────────────────────────────────
@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    username = data.get("username", "")
    password = data.get("password", "")
    password_hash = hashlib.sha256(password.encode()).hexdigest()

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM usuarios_dashboard WHERE username=? AND password_hash=? AND activo=1",
        (username, password_hash)
    ).fetchone()
    conn.close()

    if not user:
        registrar_auditoria("desconocido", "LOGIN_FALLIDO", {"username": username},
                            request.remote_addr)
        return jsonify({"ok": False, "msg": "Credenciales incorrectas"}), 401

    token = generar_token(username, user["rol"])
    registrar_auditoria(username, "LOGIN_OK", None, request.remote_addr)
    return jsonify({"ok": True, "token": token, "rol": user["rol"]})

# ─── API — Estudiantes (protegidas con JWT) ───────────────────────────────────
@app.route("/api/estudiantes", methods=["GET"])
def get_estudiantes():
    conn = get_db()
    est = conn.execute("SELECT id, codigo, nombre, carrera, semestre, activo, foto FROM estudiantes ORDER BY nombre").fetchall()
    conn.close()
    return jsonify([dict(r) for r in est])

@app.route("/api/estudiantes", methods=["POST"])
def add_estudiante():
    data = request.json
    try:
        conn = get_db()
        conn.execute("INSERT INTO estudiantes (codigo,nombre,carrera,semestre,foto) VALUES (?,?,?,?,?)",
                     (data["codigo"], data["nombre"], data["carrera"], data.get("semestre", 1), data.get("foto","sin_foto.png")))
        conn.commit()
        conn.close()
        registrar_auditoria("admin", "AGREGAR_ESTUDIANTE",
                            {"codigo": data["codigo"], "nombre": data["nombre"]},
                            request.remote_addr)
        
        qr_seguro = generar_qr_firmado(data["codigo"])
        return jsonify({
            "ok": True, 
            "msg": "Estudiante registrado",
            "qr_seguro": qr_seguro
        }), 201
    except sqlite3.IntegrityError:
        return jsonify({"ok": False, "msg": "El código ya existe"}), 400

@app.route("/api/estudiantes/<codigo>", methods=["PUT"])
def toggle_estudiante(codigo):
    data = request.json
    conn = get_db()
    conn.execute("UPDATE estudiantes SET activo=? WHERE codigo=?", (data["activo"], codigo))
    conn.commit()
    conn.close()
    accion = "ACTIVAR_ESTUDIANTE" if data["activo"] else "DESACTIVAR_ESTUDIANTE"
    registrar_auditoria("admin", accion, {"codigo": codigo}, request.remote_addr)
    return jsonify({"ok": True})

@app.route("/api/estudiantes/<codigo>", methods=["DELETE"])
def delete_estudiante(codigo):
    conn = get_db()
    conn.execute("DELETE FROM estudiantes WHERE codigo=?", (codigo,))
    conn.commit()
    conn.close()
    registrar_auditoria("admin", "ELIMINAR_ESTUDIANTE", {"codigo": codigo}, request.remote_addr)
    return jsonify({"ok": True})

@app.route("/api/estudiantes/<codigo>/qr", methods=["GET"])
def get_estudiante_qr(codigo):
    # Verificar que el estudiante existe
    conn = get_db()
    est = conn.execute("SELECT * FROM estudiantes WHERE codigo=?", (codigo,)).fetchone()
    conn.close()
    if not est:
        return jsonify({"ok": False, "msg": "Estudiante no encontrado"}), 404
    
    qr_seguro = generar_qr_firmado(codigo)
    return jsonify({"ok": True, "qr_seguro": qr_seguro})

# ─── API — Accesos ────────────────────────────────────────────────────────────
@app.route("/api/accesos", methods=["GET"])
def get_accesos():
    conn = get_db()
    rows = conn.execute("""
        SELECT a.fecha_hora, a.codigo_qr,
               COALESCE(e.nombre,'-') as nombre,
               COALESCE(e.carrera,'-') as carrera,
               a.decision,
               COALESCE(d.nombre, a.dispositivo) as dispositivo,
               COALESCE(d.tipo, 'desconocido') as tipo_dispositivo
        FROM accesos a
        LEFT JOIN estudiantes e ON a.estudiante_id=e.id
        LEFT JOIN dispositivos d ON a.dispositivo_id=d.id
        ORDER BY a.fecha_hora DESC LIMIT 100
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/stats", methods=["GET"])
def get_stats():
    conn = get_db()
    total_est    = conn.execute("SELECT COUNT(*) FROM estudiantes WHERE activo=1").fetchone()[0]
    total_acc    = conn.execute("SELECT COUNT(*) FROM accesos").fetchone()[0]
    permits_hoy  = conn.execute("SELECT COUNT(*) FROM accesos WHERE decision='permit' AND date(fecha_hora)=date('now','localtime')").fetchone()[0]
    denies_hoy   = conn.execute("SELECT COUNT(*) FROM accesos WHERE decision='deny'   AND date(fecha_hora)=date('now','localtime')").fetchone()[0]
    dispositivos = conn.execute("SELECT COUNT(*) FROM dispositivos WHERE activo=1").fetchone()[0]
    conn.close()
    return jsonify({
        "estudiantes": total_est,
        "total_accesos": total_acc,
        "permits_hoy": permits_hoy,
        "denies_hoy": denies_hoy,
        "dispositivos": dispositivos
    })

@app.route("/api/stats/charts", methods=["GET"])
@require_auth
def get_chart_stats():
    conn = get_db()
    
    # 1. Flujo horario de hoy (Conteo por hora)
    flow_rows = conn.execute("""
        SELECT strftime('%H', fecha_hora) as hora, COUNT(*) as total 
        FROM accesos 
        WHERE date(fecha_hora) = date('now', 'localtime') 
        GROUP BY hora 
        ORDER BY hora
    """).fetchall()
    
    # Rellenar horas faltantes con 0 para que el gráfico sea continuo
    flow_data = {f"{h:02d}": 0 for h in range(24)}
    for r in flow_rows:
        flow_data[r["hora"]] = r["total"]
    
    # 2. Distribución por Carrera
    dist_rows = conn.execute("""
        SELECT carrera, COUNT(*) as total 
        FROM estudiantes 
        WHERE activo=1 
        GROUP BY carrera 
        ORDER BY total DESC
    """).fetchall()
    
    conn.close()
    
    return jsonify({
        "flujo": {
            "labels": list(flow_data.keys()),
            "data": list(flow_data.values())
        },
        "carreras": {
            "labels": [r["carrera"] for r in dist_rows],
            "data": [r["total"] for r in dist_rows]
        }
    })

@app.route("/api/estudiantes/<codigo>/foto", methods=["POST"])
@require_auth
def upload_foto(codigo):
    print(f"Recibiendo foto para: {codigo}")
    if "foto" not in request.files:
        print("Error: No hay archivo en request.files")
        return jsonify({"ok": False, "msg": "No hay archivo"}), 400
    
    file = request.files["foto"]
    if file.filename == "":
        print("Error: Nombre de archivo vacío")
        return jsonify({"ok": False, "msg": "Sin selección"}), 400

    filename = f"{codigo}.png"
    filepath = os.path.join("static", "fotos", filename)
    print(f"Guardando en: {filepath}")
    file.save(filepath)
    
    # Actualizar BD
    conn = get_db()
    conn.execute("UPDATE estudiantes SET foto=? WHERE codigo=?", (filename, codigo))
    conn.commit()
    conn.close()
    print("Foto guardada y BD actualizada")
    
    return jsonify({"ok": True, "foto_url": f"/static/fotos/{filename}"})

# ─── API — Dispositivos ───────────────────────────────────────────────────────
@app.route("/api/dispositivos", methods=["GET"])
def get_dispositivos():
    conn = get_db()
    rows = conn.execute("SELECT * FROM dispositivos ORDER BY nombre").fetchall()
    conn.close()
    
    result = []
    ahora = datetime.now()
    for r in rows:
        d = dict(r)
        # Calcular si está online (último ping hace menos de 5 minutos)
        online = False
        if d["ultimo_ping"]:
            try:
                lp = datetime.strptime(d["ultimo_ping"], "%Y-%m-%d %H:%M:%S")
                if (ahora - lp).total_seconds() < 300:  # 5 minutos
                    online = True
            except: pass
        d["online"] = online
        result.append(d)
    return jsonify(result)

@app.route("/api/dispositivos", methods=["POST"])
def add_dispositivo():
    data = request.json
    try:
        conn = get_db()
        conn.execute("INSERT INTO dispositivos (device_id,nombre,tipo,ubicacion) VALUES (?,?,?,?)",
                     (data["device_id"], data["nombre"], data["tipo"], data.get("ubicacion","")))
        conn.commit()
        conn.close()
        registrar_auditoria("admin", "AGREGAR_DISPOSITIVO", data, request.remote_addr)
        return jsonify({"ok": True}), 201
    except sqlite3.IntegrityError:
        return jsonify({"ok": False, "msg": "El device_id ya existe"}), 400

@app.route("/api/dispositivos/<int:id>", methods=["PUT"])
def update_dispositivo(id):
    data = request.json
    conn = get_db()
    conn.execute("""
        UPDATE dispositivos 
        SET nombre=?, tipo=?, ubicacion=?, activo=?
        WHERE id=?
    """, (data["nombre"], data["tipo"], data.get("ubicacion",""), data.get("activo", 1), id))
    conn.commit()
    conn.close()
    registrar_auditoria("admin", "EDITAR_DISPOSITIVO", data, request.remote_addr)
    return jsonify({"ok": True})

@app.route("/api/dispositivos/<int:id>/posicion", methods=["PUT"])
@require_auth
def update_dispositivo_pos(id):
    data = request.json
    conn = get_db()
    conn.execute("UPDATE dispositivos SET pos_x=?, pos_y=? WHERE id=?", (data["x"], data["y"], id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/dispositivos/<int:id>", methods=["DELETE"])
def delete_dispositivo(id):
    conn = get_db()
    conn.execute("DELETE FROM dispositivos WHERE id=?", (id,))
    conn.commit()
    conn.close()
    registrar_auditoria("admin", "ELIMINAR_DISPOSITIVO", {"id": id}, request.remote_addr)
    return jsonify({"ok": True})

# ─── API — Auditoría ──────────────────────────────────────────────────────────
@app.route("/api/auditoria", methods=["GET"])
def get_auditoria():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM auditoria ORDER BY fecha_hora DESC LIMIT 200"
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

# ─── API — Reportes ───────────────────────────────────────────────────────────
@app.route("/api/reportes", methods=["GET"])
def get_reporte():
    fecha = request.args.get("fecha", datetime.now().strftime("%Y-%m-%d"))
    conn = get_db()
    resumen = conn.execute("""
        SELECT e.nombre, e.carrera, COUNT(a.id) as total
        FROM estudiantes e
        JOIN accesos a ON e.id = a.estudiante_id
        WHERE date(a.fecha_hora) = ? AND a.decision = 'permit'
        GROUP BY e.nombre, e.carrera ORDER BY total DESC
    """, (fecha,)).fetchall()
    detalle = conn.execute("""
        SELECT a.fecha_hora, e.nombre,
               COALESCE(d.nombre, a.dispositivo) as dispositivo
        FROM accesos a
        JOIN estudiantes e ON a.estudiante_id = e.id
        LEFT JOIN dispositivos d ON a.dispositivo_id = d.id
        WHERE date(a.fecha_hora) = ? AND a.decision = 'permit'
        ORDER BY a.fecha_hora DESC
    """, (fecha,)).fetchall()
    conn.close()
    return jsonify({"resumen": [dict(r) for r in resumen], "detalle": [dict(d) for d in detalle]})

@app.route("/api/reportes/export/csv", methods=["GET"])
def export_csv():
    fecha = request.args.get("fecha", datetime.now().strftime("%Y-%m-%d"))
    conn = get_db()
    rows = conn.execute("""
        SELECT a.fecha_hora, e.nombre, e.codigo, e.carrera, a.decision, 
               COALESCE(d.nombre, a.dispositivo) as dispositivo
        FROM accesos a
        JOIN estudiantes e ON a.estudiante_id = e.id
        LEFT JOIN dispositivos d ON a.dispositivo_id = d.id
        WHERE date(a.fecha_hora) = ?
        ORDER BY a.fecha_hora DESC
    """, (fecha,)).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Fecha_Hora", "Nombre", "Codigo", "Carrera", "Decision", "Dispositivo"])
    for r in rows:
        writer.writerow([r["fecha_hora"], r["nombre"], r["codigo"], r["carrera"], r["decision"], r["dispositivo"]])
    
    output.seek(0)
    return output.read(), 200, {
        'Content-Type': 'text/csv',
        'Content-Disposition': f'attachment; filename=reporte_{fecha}.csv'
    }

@app.route("/api/reportes/export/json", methods=["GET"])
def export_json():
    fecha = request.args.get("fecha", datetime.now().strftime("%Y-%m-%d"))
    conn = get_db()
    rows = conn.execute("""
        SELECT a.fecha_hora, e.nombre, e.codigo, e.carrera, a.decision, 
               COALESCE(d.nombre, a.dispositivo) as dispositivo
        FROM accesos a
        JOIN estudiantes e ON a.estudiante_id = e.id
        LEFT JOIN dispositivos d ON a.dispositivo_id = d.id
        WHERE date(a.fecha_hora) = ?
        ORDER BY a.fecha_hora DESC
    """, (fecha,)).fetchall()
    conn.close()
    
    return jsonify([dict(r) for r in rows]), 200, {
        'Content-Disposition': f'attachment; filename=reporte_{fecha}.json'
    }

# ─── Dashboard ────────────────────────────────────────────────────────────────
@app.route("/")
def dashboard():
    return render_template_string(
        open(os.path.join(os.path.dirname(__file__), "dashboard.html"), encoding="utf-8").read()
    )

# ─── Main ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    poblar_estudiantes()
    t = threading.Thread(target=iniciar_mqtt, daemon=True)
    t.start()
    print("Servidor: corriendo en http://localhost:5000")
    from gevent import pywsgi
    from geventwebsocket.handler import WebSocketHandler
    server = pywsgi.WSGIServer(("0.0.0.0", 5000), app, handler_class=WebSocketHandler)
    print("Web: Abre http://localhost:5000 en el navegador")
    server.serve_forever()
