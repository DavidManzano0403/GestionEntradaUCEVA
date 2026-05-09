# generar_qr.py — Generador de QR firmados con HMAC-SHA256
# Genera QR seguros para cada estudiante de la base de datos

import hmac, hashlib, time, sqlite3, os
import qrcode
from PIL import Image, ImageDraw, ImageFont

# ─── Configuración ─────────────────────────────────────────────────────────
HMAC_SECRET = "uceva_iot_2025_clave_secreta_hmac"  # DEBE coincidir con app.py
DB_PATH     = os.path.join(os.path.dirname(__file__), "acceso.db")
OUTPUT_DIR  = os.path.join(os.path.dirname(__file__), "qr_codes")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ─── Generar firma HMAC ─────────────────────────────────────────────────────
def generar_qr_firmado(codigo, nombre):
    """
    Genera el contenido del QR en formato: CODIGO:TIMESTAMP:FIRMA
    El timestamp actual se usa — el QR es válido por 24 horas desde su generación.
    Para un prototipo académico, generamos QR con timestamp fijo (año 2099)
    para que no expiren durante las pruebas.
    """
    # Para prototipo: timestamp fijo año 2099 (no expira en pruebas)
    ts = 4102444800  # 01/01/2099
    mensaje = f"{codigo}:{ts}"
    firma = hmac.new(
        HMAC_SECRET.encode(),
        mensaje.encode(),
        hashlib.sha256
    ).hexdigest()
    return f"{codigo}:{ts}:{firma}"

def generar_imagen_qr(codigo, nombre, carrera):
    """Genera una imagen QR con el nombre del estudiante."""
    contenido = generar_qr_firmado(codigo, nombre)

    qr = qrcode.QRCode(
        version=2,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=8,
        border=3
    )
    qr.add_data(contenido)
    qr.make(fit=True)
    img_qr = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    # Agregar nombre debajo del QR
    ancho, alto = img_qr.size
    margen = 60
    img_final = Image.new("RGB", (ancho, alto + margen), "white")
    img_final.paste(img_qr, (0, 0))
    draw = ImageDraw.Draw(img_final)
    draw.text((ancho // 2, alto + 8),  nombre,  fill="black", anchor="mt")
    draw.text((ancho // 2, alto + 28), carrera, fill="#555555", anchor="mt")
    draw.text((ancho // 2, alto + 46), codigo,  fill="#888888", anchor="mt")

    archivo = os.path.join(OUTPUT_DIR, f"qr_{codigo}.png")
    img_final.save(archivo)
    return archivo, contenido

# ─── Main ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    estudiantes = conn.execute("SELECT codigo, nombre, carrera FROM estudiantes WHERE activo=1 ORDER BY nombre").fetchall()
    conn.close()

    if not estudiantes:
        print("⚠️  No hay estudiantes en la BD. Corre app.py primero.")
        exit()

    print(f"\n📋 Generando {len(estudiantes)} QR firmados...\n")
    for e in estudiantes:
        archivo, contenido = generar_imagen_qr(e["codigo"], e["nombre"], e["carrera"])
        print(f"✅ {e['nombre']}")
        print(f"   Código QR : {contenido[:60]}...")
        print(f"   Archivo   : {archivo}\n")

    print(f"🎉 QR guardados en: {OUTPUT_DIR}")
    print("\n⚠️  IMPORTANTE: Estos QR están firmados con HMAC-SHA256.")
    print("    Solo el backend puede verificarlos. No son falsificables.")
