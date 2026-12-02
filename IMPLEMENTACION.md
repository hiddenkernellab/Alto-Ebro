# Alto Ebro v0.9 — fuentes y calibración

Aplicación informativa, sin conexión a equipos de control ni aptitud para decisiones de seguridad. No sustituye a los avisos oficiales CHE.

## Captación
- Raspberry Pi cada 5 minutos, sin dependencias Python de terceros. Publica nuevas lecturas, cambios de estado o un latido cada 30 minutos. GitHub Actions solo publica el sitio.
- Fichas públicas oficiales por código de estación, con fecha de medición; no se confunde fecha de descarga y de origen.
- Si se dispone de autorización Open Data: [registro SAIH](https://www.saihebro.com/usuarios/registro), solicitando acceso API en observaciones. Guardar opcionalmente `SAIH_API_KEY` en `~/.config/alto-ebro/saih.env` (formato de asignación de shell, permisos 600). No incluir la clave en archivos, ni compartirla por chat. Consultar las condiciones de reutilización antes de publicar datos.
- Se intenta primero la API si hay clave, y se consultan fichas públicas para estaciones ausentes. Si ambas vías fallan se conservan las últimas observaciones como antiguas. No se desactiva TLS.
- Los identificadores de señales API se contrastaron con el catálogo de [ha-saih-ebro](https://github.com/vmasmitja/ha-saih-ebro); la respuesta autenticada aún debe verificarse con una clave autorizada.
- La conectividad del SAIH desde la Raspberry debe comprobarse; la API del mismo dominio puede tener problemas similares. No simular mediciones para sustituir datos ausentes.

## Instalación del captador Raspberry

Usar un clon dedicado, fuera de sistemas industriales y sin credenciales de otros repositorios. No usar root. Si no se dispone de una identidad SSH autorizada, crear una clave Ed25519 dedicada en `~/.ssh/alto-ebro_ed25519`, registrar únicamente su parte pública como Deploy Key con escritura de este repositorio y comprobar el fingerprint de GitHub contra su documentación oficial. Nunca subir la clave privada ni el archivo de entorno. La clave dedicada sin passphrase, si se autoriza para el servicio automático, debe permanecer local con permisos 600.

Clonar vía SSH en `~/alto-ebro-captador`, ejecutar `bash raspberry/instalar.sh` y comprobar que el primer resultado contiene observaciones con fecha de origen. Si se autoriza que el servicio arranque incluso sin sesión, ejecutar `sudo loginctl enable-linger "$(id -un)"`. Diagnóstico: `journalctl --user -u alto-ebro.service -n 40 --no-pager`.

No iniciar un segundo captador: la Raspberry es el único escritor de data/saih.json. No abrir puertos. GitHub Pages continúa sirviendo el sitio. Se conserva el último dato válido, señalando su antigüedad. La clave de la API es opcional; requiere autorización del proveedor. Verificar las condiciones de reutilización de datos antes de activar la publicación.

## Evaluación retrospectiva local
`python calibrar.py --presa cillaperlata --csv /ruta/privada/historico.csv`

CSV separado por comas, una fila por hora exacta con fecha ISO-8601 y zona horaria. Cabecera:
`fecha,Q_presa,A333,A093,A092`

Para Quintanilla solo A026; para Cereceda A333. Para Cillaperlata A333,A093,A092. Los valores Q_presa deben representar mediciones de referencia adecuadas y verificadas; no sustituirlos por datos de un aforador aguas abajo. No introducir datos internos en este repositorio público. El modelo compara regresión regularizada con persistencia en prueba cronológica separada del entrenamiento, a 1 y 24 horas. Los retardos 0, 3, 6, 12, 24 y 48 horas son candidatos estadísticos, no tiempos de tránsito verificados. Los umbrales de cobertura son provisionales. No publica predicciones ni implica validación en avenidas. Es necesario disponer de series representativas y evaluación técnica independiente.

Pruebas: `python update_saih.py --self-test` y `python calibrar.py --self-test`. Las muestras sintéticas de prueba nunca se publican como datos reales.

## Red de aforos revisada (v0.9)

- Cabecera: A178 Ebro Reinosa, A203 Híjar Reinosa, A202 Izarilla Matamorosa son indicadores anticipados aguas arriba del embalse del Ebro; A026 Arroyo representa la salida de esa regulación y no se suma a las anteriores.
- Quintanilla Escalada: referencia A026; no incorporar Rudrón o Riosequillo como entradas.
- Cereceda: A333 Riosequillo, aguas abajo de la confluencia del Rudrón. A026 y A279 son indicadores adelantados, no aportes adicionales a A333.
- Cillaperlata: referencias de ramas distintas A333, A093 Oca Oña y A092 Nela Trespaderne. Tránsito, regulación intermedia y aportes sin aforar requieren calibración. A332 Santelices → A283 Villarcayo → A092. A331 Espinosa (solo nivel) → A254 Trueba Medina → A092. No sumar estas estaciones anidadas al Nela en Trespaderne. A166 Jerea Virués y A161 Palazuelos son referencias excluidas del balance de las tres presas.
- El captador intenta 13 aforos de caudal; A331 se recoge en el módulo complementario como nivel en metros. Las señales nuevas deben verificarse con respuestas reales de la Raspberry. No se convierte nivel a caudal ni se suma el caudal simultáneo de distintas secciones para estimar la presa.
- Desfases estadísticos entre aforadores: Arroyo/Riosequillo, Valdelateja/Riosequillo, Santelices/Villarcayo, Villarcayo/Trespaderne y Medina/Trespaderne. No equivalen a horas de llegada a una presa.
- Fuentes: catálogo SAIH Alto Ebro M.I. https://www.saihebro.com/tiempo-real/mapa-aforos-H1-alto-ebro-mi ; cartografía CHE https://www.chebro.es/web/guest/cartografia-cuenca-del-ebro-desde-quintanilla-escalada-a-miranda-de-ebro ; ficha A333 https://www.saihebro.com/tiempo-real/estacion-aforos-A333-ebro-riosequillo-iber ; catálogo de señales ha-saih-ebro.
