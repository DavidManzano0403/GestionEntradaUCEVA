# 🛡️ Ecosistema de Control de Acceso IoT - UCEVA
## Memoria Técnica, Seguridad y Gobernanza de Datos (V3.0)

Este documento proporciona una visión exhaustiva de la arquitectura, los protocolos de seguridad y las políticas de gobernanza implementadas en el sistema de control de acceso.

---

## 1. Arquitectura del Sistema y Escalabilidad
El sistema está diseñado bajo una arquitectura de **Puerta de Enlace (Gateway) Asíncrona**, optimizada para el manejo de múltiples dispositivos periféricos en tiempo real.

- **Motor Backend**: Desarrollado en Python 3.x utilizando el micro-framework Flask.
- **Manejo de Concurrencia**: Implementación de **Gevent** y **PyWSGI** para gestionar cientos de conexiones WebSocket y peticiones HTTP simultáneas sin bloqueo de hilos.
- **Capa de Comunicación IoT**: Protocolo **MQTT** (Message Queuing Telemetry Transport) para una comunicación ligera y resiliente entre el servidor y los dispositivos físicos (ESP32/Raspberry Pi).
- **Base de Datos**: SQLite 3 configurada en modo **WAL (Write-Ahead Logging)** para permitir lecturas y escrituras concurrentes de alta velocidad.

---

## 2. Protocolos de Ciberseguridad
La seguridad se ha implementado en múltiples niveles para garantizar la confidencialidad, integridad y disponibilidad (Tríada CIA).

### A. Autenticación y Autorización (JWT)
- **JSON Web Tokens (JWT)**: Se utiliza el estándar RS256 para la emisión de tokens de sesión. Cada petición administrativa debe incluir un token válido en la cabecera `Authorization`.
- **Expiración de Sesión**: Los tokens tienen un tiempo de vida limitado, minimizando el riesgo de secuestro de sesión (Session Hijacking).
- **Protección de Credenciales**: Las contraseñas se almacenan mediante hashing **SHA-256** con sal (salt), impidiendo la recuperación de contraseñas en texto plano incluso en caso de acceso no autorizado a la base de datos.

### B. Seguridad en el Borde (IoT Security)
- **Validación de QR de un solo uso**: Los códigos QR generados contienen una firma criptográfica que vincula al estudiante con un token de acceso seguro.
- **Filtro de Dispositivos**: Solo los dispositivos con un `device_id` registrado y activo en la base de datos pueden publicar eventos de acceso.

---

## 3. Gobernanza y Auditoría de Datos
El sistema cumple con principios de gobernanza de datos para asegurar la trazabilidad y el cumplimiento de políticas institucionales.

### A. Registro de Auditoría (Logs)
Cada acción crítica es registrada en la tabla `auditoria`, capturando:
- **Usuario Responsable**: Quién realizó la acción.
- **Evento**: Tipo de operación (LOGIN_OK, EDITAR_ESTUDIANTE, ELIMINAR_DISPOSITIVO, etc.).
- **Metadata**: Un objeto JSON con los detalles del cambio (datos anteriores vs datos nuevos).
- **Dirección IP**: Origen de la petición para rastreo forense.

### B. Integridad de la Información
- **Relaciones de Base de Datos**: Uso de claves foráneas para mantener la integridad referencial entre accesos, estudiantes y dispositivos.
- **Gestión Multimedia**: Las fotos se almacenan con nombres de archivo normalizados (`codigo.png`) y se gestionan mediante el backend para evitar el acceso directo no autorizado a los directorios de archivos.

---

## 4. Visualización de Datos y Analítica (Business Intelligence)
El dashboard integra una capa de visualización para la toma de decisiones basada en datos:
- **Picos de Flujo Horario**: Algoritmo de agregación temporal que identifica las horas de mayor demanda, permitiendo optimizar el personal de seguridad en las entradas.
- **Segmentación Académica**: Análisis de distribución por facultad para entender el uso de las instalaciones por diferentes programas.

---

## 5. Manual de Gobernanza para el Administrador
1. **Gestión de Identidades**: Solo el personal autorizado (rol `admin`) puede crear o modificar perfiles de estudiantes.
2. **Monitoreo de Salud**: La pestaña "Ubicación" debe revisarse periódicamente; un dispositivo en rojo (Offline) requiere intervención técnica inmediata.
3. **Respaldo de Información**: Se recomienda realizar copias de seguridad semanales del archivo `acceso.db` y la carpeta `static/fotos/`.
4. **Protección de Privacidad**: El sistema permite desactivar estudiantes (`activo=0`) sin eliminar sus datos históricos, manteniendo la trazabilidad sin comprometer la base de datos activa.

---
*Documento emitido para la asignatura de Proyecto de Semestre VIII - Facultad de Ingeniería - UCEVA*
