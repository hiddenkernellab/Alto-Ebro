# Alto Ebro v0.5 — fuentes y calibración

Aplicación informativa, sin conexión a equipos de control ni aptitud para decisiones de seguridad. No sustituye a los avisos oficiales CHE.

## Captación
- GitHub Actions cada 5 minutos (puede retrasarse). Sin dependencias Python de terceros.
- Fichas públicas oficiales por código de estación, con fecha de medición; no se confunde fecha de descarga y de origen.
- Si se dispone de autorización Open Data: [registro SAIH](https://www.saihebro.com/usuarios/registro), solicitando acceso API en observaciones. Crear el secreto de Actions `SAIH_API_KEY` en Settings > Secrets and variables > Actions. No incluir la clave en archivos, ni compartirla por chat. Consultar las condiciones de reutilización antes de publicar datos.
- Se intenta primero la API si hay clave, y se consultan fichas públicas para estaciones ausentes. Si ambas vías fallan se conservan las últimas observaciones como antiguas. No se desactiva TLS.
- Los identificadores de señales API se contrastaron con el catálogo de [ha-saih-ebro](https://github.com/vmasmitja/ha-saih-ebro); la respuesta autenticada aún debe verificarse con una clave autorizada.
- Si el servidor no responde desde GitHub, la API del mismo dominio también puede sufrir el problema. No se ha confirmado conectividad desde la red doméstica. No simular mediciones para sustituir datos ausentes.

## Evaluación retrospectiva local
`python calibrar.py --presa cillaperlata --csv /ruta/privada/historico.csv`

CSV separado por comas, una fila por hora exacta con fecha ISO-8601 y zona horaria. Cabecera:
`fecha,Q_presa,A026,A279,A093,A092`

Para Quintanilla solo A026; para Cereceda A026 y A279. Los valores Q_presa deben representar mediciones de referencia adecuadas y verificadas; no sustituirlos por datos de un aforador aguas abajo. No introducir datos internos en este repositorio público. El modelo compara regresión regularizada con persistencia en prueba cronológica separada del entrenamiento, a 1 y 24 horas. Los retardos 0, 3, 6, 12, 24 y 48 horas son candidatos estadísticos, no tiempos de tránsito verificados. Los umbrales de cobertura son provisionales. No publica predicciones ni implica validación en avenidas. Es necesario disponer de series representativas y evaluación técnica independiente.

Pruebas: `python update_saih.py --self-test` y `python calibrar.py --self-test`. Las muestras sintéticas de prueba nunca se publican como datos reales.
