# Control por mano

App de escritorio para Windows que mueve el mouse de todo el sistema con la mano, usando la webcam. Python 3.12, MediaPipe y tkinter. El usuario es Tomas: hablale en español rioplatense. El código, los comentarios y los textos de la app también van en español.

Prioridad actual: menos latencia y más precisión en los clics.

## Comandos (Windows)

- Abrir o instalar: `Iniciar.bat`. Solo instalar: `Iniciar.bat --solo-instalar`.
- Pruebas: `.venv\Scripts\python.exe -m pytest pruebas`
- Si falta pytest: `.herramientas\uv.exe pip install --python .venv\Scripts\python.exe pytest`
- Sin cámara: `.venv\Scripts\python.exe app.py --video archivo.avi` (y `--video2` para la segunda).

`Iniciar.bat` reinstala las librerías cuando cambia `requirements.txt`.

## Archivos

El recorrido es cámara → `lector.py` → `fusion.py` → `gestos.py` → `cursor.py` → `mouse.py`.

- `lector.py`: un hilo por cámara; abre, detecta la mano y publica una `Observacion`.
- `camaras.py`: lista las cámaras por nombre y las abre.
- `fusion.py`: combina dos cámaras. La posición sale de una sola; la forma de la mano se promedia.
- `gestos.py`: `Ajustes` y `Motor`, que convierte la mano en acciones. No toca cámara ni mouse.
- `cursor.py`: mueve el cursor a unos 100 Hz entre cuadros y cede si alguien usa el mouse físico.
- `iman.py`: acerca el cursor al botón más cercano con UI Automation, en su propio hilo.
- `calibracion.py`: mide la mano de la persona y calcula sus límites.
- `mouse.py`: `SendInput` en Windows; `MouseSimulado` en otros sistemas.
- `app.py`: ventana y `Seguidor`, el hilo que une todo.

## Decisiones tomadas

- Arranca en pausa. F8 activa o pausa, F9 cierra. No usar atajos con Ctrl+Alt: chocan con AltGr en el teclado español.
- Tomas pidió arrastrar con el puño. La pinza pulgar-índice solo hace clic. El botón baja recién cuando el puño se mueve, así un puño quieto no hace nada.
- Nunca dejar el botón apretado: al pausar, salir o perder la mano se llama a `soltar_todo()`.
- El video no sale de la PC.
- Umbral de la pinza: con las yemas tocándose, MediaPipe da una proporción pulgar-índice de hasta 0,39 en fotos reales, y con la mano abierta 0,7 o más. Antes el límite era 0,285 y no detectaba clics. Las medidas reales están en `pruebas/test_gestos.py` (`FOTOS`): cualquier cambio de límites tiene que pasarlas.
- Placa de video descartada. En su i7-9700K con GTX 1050 Ti, MediaPipe tarda unos 5,6 ms por imagen en la placa, igual que con 4 hilos de procesador y menos parejo; DirectML es más lento. Con 1 hilo tarda unos 11 ms.
- Tomas eligió imán y calibración. No eligió congelar el cursor al cerrar la pinza ni un modo precisión: preguntarle antes de sumarlos.

## Pendientes

- Tomas todavía no dio su opinión sobre el imán y la calibración.
- Quiere usar el celular a 60 cuadros por segundo con Camo. Hoy `camaras.py` pide 30 y las constantes `CUADROS_*` de `gestos.py` están pensadas para 30: habría que pasarlas a tiempo.
- El imán no reconoce minimizar, maximizar y cerrar de Chrome.
- Límites conocidos: solo pantalla principal, y Windows no deja controlar programas abiertos como administrador.

## Cuidado al probar

- La detección de gestos con una mano real solo la puede probar Tomas. Decile qué quedó sin comprobar.
- No guardar ni mirar imágenes de su cámara, ni hacer clics reales en las pruebas.
