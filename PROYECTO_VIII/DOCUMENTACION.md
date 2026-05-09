# DOCUMENTACIÓN TÉCNICA: SISTEMA DE CONTROL DE ACCESO IoT (UCEVA)

## 1. Descripción General
Este proyecto es un sistema avanzado de Control de Acceso basado en el Internet de las Cosas (IoT), diseñado para gestionar y monitorear el ingreso de estudiantes mediante códigos QR. Combina una arquitectura de microservicios híbrida (Flask + MQTT) con un enfoque riguroso en la **seguridad del dato** y la **gobernanza de dispositivos**.

---

## 2. Arquitectura del Sistema
El sistema se compone de tres capas principales:
1.  **Capa de Hardware (Edge)**: Dispositivos ESP32 con lectores de QR que capturan datos y los envían vía MQTT.
2.  **Capa de Comunicaciones (Broker)**: HiveMQ Cloud utilizando protocolos seguros (TLS/SSL).
3.  **Capa de Control (Backend & Dashboard)**: Servidor Flask asíncrono (Gevent) con persistencia en SQLite.

---

## 3. Seguridad de Nivel Industrial
El proyecto implementa múltiples capas de protección:

### A. Seguridad del Identificador (QR)
*   **Firma HMAC-SHA256**: Los códigos QR no son simples textos. Contienen `CODIGO:TIMESTAMP:FIRMA`. La firma se genera con una clave secreta (`HMAC_SECRET`) que solo el servidor conoce, haciendo imposible la falsificación de carnets.

### B. Seguridad de Dispositivos (Anti-Suplantación)
*   **Device Secrets**: Cada ESP32 tiene una clave única (`device_secret`).
*   **Mensajes Firmados**: Los dispositivos deben enviar un `signature` generado con su clave secreta. El servidor rechaza cualquier mensaje que no esté firmado, evitando ataques de "man-in-the-middle" o suplantación de identidad.

### C. Seguridad de Acceso (Dashboard)
*   **JWT (JSON Web Tokens)**: El acceso al panel de control está protegido por tokens de sesión con expiración.
*   **Hashing de Contraseñas**: Las claves de administrador se almacenan usando SHA-256.

---

## 4. Gobernanza del Dato
El sistema garantiza la soberanía y trazabilidad de la información:
*   **Gestión de Dispositivos**: Interfaz dedicada para monitorear el estado (Online/Offline) de cada puerta o punto de acceso.
*   **Auditoría Inmutable**: Tabla de logs que registra cada acción administrativa (quién, qué, cuándo y desde qué IP).
*   **Normalización**: Relación estricta entre Estudiantes, Accesos y el Dispositivo físico que permitió el ingreso.

---

## 5. Interoperabilidad
Para facilitar la integración con otros sistemas universitarios:
*   **Exportación CSV**: Reportes compatibles con Microsoft Excel para gestión administrativa.
*   **Exportación JSON**: Formato estándar para integración con otras bases de datos o aplicaciones móviles.
*   **API REST**: Endpoints estandarizados para consulta de estadísticas y registros.

---

## 6. Estructura de Archivos
*   `app.py`: El corazón del sistema (Servidor Flask, lógica de validación y manejador MQTT).
*   `dashboard.html`: Interfaz de usuario rica y dinámica (Single Page Application).
*   `generar_qr.py`: Script de consola para generación masiva de carnets seguros.
*   `ejemplo_esp32_seguro.py`: Referencia técnica para programar los dispositivos finales.
*   `acceso.db`: Base de datos SQLite (Auto-migrable).
*   `static/`: Directorio para recursos visuales (logos, fotos).

---

## 7. Instrucciones de Ejecución
1.  **Instalar dependencias**: `pip install flask flask-socketio paho-mqtt gevent gevent-websocket pyjwt qrcode pillow`
2.  **Iniciar Servidor**: `python app.py`
3.  **Generar QR**: `python generar_qr.py`
4.  **Acceder**: [http://localhost:5000](http://localhost:5000)

---
*Desarrollado para el Proyecto de Semestre VIII - Ingeniería Electrónica/Sistemas - UCEVA.*
