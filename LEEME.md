# Control por mano

Mueve el mouse de Windows con la mano, usando la cámara. El video se procesa en tu PC y no se envía a ningún lado.

## Abrir

Doble clic en `Iniciar.bat`. La primera vez descarga Python y las librerías dentro de esta carpeta (hace falta internet). La app arranca **en pausa**: apretá **F8** para activarla.

| Tecla | Qué hace |
|---|---|
| F8 | Activar o pausar |
| F9 | Cerrar la app |

Si movés el mouse de verdad, la mano le cede el control por un segundo.

## Gestos

| Gesto | Acción |
|---|---|
| Mano abierta | Mover el cursor |
| Juntar pulgar e índice | Clic (dos veces seguidas: doble clic) |
| Cerrar el puño y moverlo | Arrastrar; al abrir la mano, suelta |
| Juntar pulgar y medio | Clic derecho |
| Índice y medio arriba, los otros cerrados | Scroll: subí o bajá la mano desde donde empezaste; más lejos, más rápido |
| Puño quieto | Cursor quieto |

El rectángulo de la imagen equivale a toda la pantalla.

## Ajustes

- **Velocidad**: más alto, menos hay que mover la mano.
- **Suavizado**: subilo si el cursor tiembla; bajalo si se siente con retraso.
- **Sensibilidad del clic**: subila si le cuesta detectar la pinza; bajala si hace clics solos.
- **Imán**: cuando apuntás despacio, acerca el cursor al botón o enlace más cercano. Más alto, atrae desde más lejos; 0 lo apaga.
- **Calibrar mi mano**: en un minuto mide tu mano haciendo cada gesto y tu espacio cómodo. "Borrar calibración" vuelve a los valores de fábrica.
- **Cámara principal**: la que mueve el cursor. Conviene que esté de frente. «Automática» usa la primera que da imagen, empezando por las que están conectadas de verdad. Si no aparece, conectala y apretá «Buscar cámaras».
- **Segunda cámara**: opcional, desde otro ángulo. Ayuda a reconocer clics y puño, y mueve el cursor si la principal pierde la mano. Usa más procesador.

## Límites

- Maneja solo la pantalla principal.
- Windows no deja que controle programas abiertos como administrador ni los avisos de permisos.
- Necesita buena luz y la mano entera en la imagen.

## Pruebas

`.venv\Scripts\python -m pytest pruebas` (antes: `.herramientas\uv pip install --python .venv\Scripts\python.exe pytest`).
