# Clase del splitter, color automático de sus conexiones y curvas entre tarjetas apiladas

Aprobado por el usuario el 2026-12-15.

## Intención
En el editor de mufa el usuario quiere ver de un vistazo qué es primario (dorado) y qué es
secundario (morado), sin depender de cómo se llame el splitter ni de cómo se dibujó la conexión,
y que las conexiones entre tarjetas de cable puestas una encima de otra no crucen las tarjetas.

## Enfoques considerados
- Clase solo por nombre (como hoy): falla con nombres como «SPL 1x16 OLT P…». Descartado.
- Clase guardada en `propiedades` (jsonb): sin migración, pero oculta y difícil de consultar.
- **Elegido:** columna `redes.splitters.clase` (NULL / 'primario' / 'secundario'), NULL = automático
  por el nombre. El color de la conexión se deduce en el navegador (no se guarda).

## Diseño
1. Ventana del splitter: campo «Clase» = Automático (por el nombre) / Primario / Secundario.
   Migración 047. La tarjeta usa la clase efectiva: dorado #c99a06, morado #8e24aa, gris azulado #4f6d8f.
2. Banda de una conexión que toca un splitter (cualquier sentido):
   - entrada o salida de un primario → primario (dorado);
   - entrada de un secundario → primario (dorado: lo alimenta un primario);
   - salida de un secundario → secundario (morado);
   - si toca dos splitters gana la salida (de quien viene la luz).
   La sangría marcada sigue siendo roja. Para estas conexiones la lista «Tipo de conexión» muestra
   «Automático (splitter)» y no se cambia.
3. Aviso (no bloquea): la entrada de un secundario conectada directamente a la salida de otro secundario.
4. Rutas: cuando los dos puertos miran al mismo lado, la curva (vista «sueltos») y el trazo en ángulo
   recto salen por fuera de los marcos de las tarjetas que hay entre ambos extremos; la curva se abre
   más cuanto mayor es la distancia vertical y entra horizontal al puerto.

## No objetivos
- No se reescriben los `tipo` guardados en la base de datos.
- No se deduce la clase por la topología (quién alimenta a quién).
