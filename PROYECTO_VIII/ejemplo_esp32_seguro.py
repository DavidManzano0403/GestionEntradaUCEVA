# ejemplo_esp32_seguro.py
# Simulación de una ESP32 enviando datos con firma de seguridad HMAC

import paho.mqtt.client as mqtt
import json, hmac, hashlib, time, ssl

# ─── CONFIGURACIÓN (Obtener del Dashboard) ───────────────────────────────────
DEVICE_ID     = "entrada"  # Tu ID de dispositivo
DEVICE_SECRET = "TU_SECRET_KEY_AQUI"  # COPIAR DEL DASHBOARD (🔑 KEY)

# MQTT Broker (HiveMQ Cloud)
MQTT_BROKER   = "5697e51cf23a4e6e9a0fc69813e38404.s1.eu.hivemq.cloud"
MQTT_PORT     = 8883
MQTT_USER     = "IOT_ACCESO"
MQTT_PASSWORD = "Iot12345678"

TOPIC_SCAN    = f"acceso/{DEVICE_ID}/scan"

def enviar_acceso(qr_data):
    # 1. Preparar datos
    nonce = str(int(time.time())) # Número único (timestamp)
    
    # 2. Generar Firma: HMAC(Secret, QR + Nonce)
    mensaje = f"{qr_data}{nonce}"
    signature = hmac.new(
        DEVICE_SECRET.encode(),
        mensaje.encode(),
        hashlib.sha256
    ).hexdigest()

    # 3. Construir Payload JSON
    payload = {
        "qr": qr_data,
        "nonce": nonce,
        "signature": signature
    }

    # 4. Enviar vía MQTT
    client = mqtt.Client()
    client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
    client.tls_set(cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS)
    
    client.connect(MQTT_BROKER, MQTT_PORT)
    client.publish(TOPIC_SCAN, json.dumps(payload))
    client.disconnect()
    
    print(f"✅ Enviado con firma: {signature[:10]}...")

if __name__ == "__main__":
    # Simulación de escaneo de un QR
    test_qr = "240222015:4102444800:24c1296ef8ac6f31ed55507b1c2103412b1931f7f0597f7e64c8fe690df76d8d"
    enviar_acceso(test_qr)
