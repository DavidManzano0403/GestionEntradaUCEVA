import hmac
import hashlib

HMAC_SECRET = "uceva_iot_2025_clave_secreta_hmac"
codigo = "240222000"
timestamp = "4102444800"
mensaje = f"{codigo}:{timestamp}"

firma_esperada = hmac.new(
    HMAC_SECRET.encode(),
    mensaje.encode(),
    hashlib.sha256
).hexdigest().lower()

print(f"Mensaje: {mensaje}")
print(f"Firma esperada: {firma_esperada}")

recibida = "4e8195c36544017494d99160644b5962b865ea8637386f39b792df88ef3335ee"
print(f"Firma recibida: {recibida}")
print(f"¿Coinciden?: {firma_esperada == recibida}")
