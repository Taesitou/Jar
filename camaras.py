"""Lista las cámaras por nombre y las abre."""
import sys
import time

import cv2

BRILLO_MINIMO = 4        # por debajo de esto la imagen se toma como negra
ESPERA_IMAGEN = 2.5      # s: muchas cámaras dan los primeros cuadros en negro
ESPERA_OCUPADA = 9       # s: Camo y otros programas tardan en soltar la cámara al cerrarse


def _metodos():
    return [cv2.CAP_DSHOW, cv2.CAP_MSMF] if sys.platform == "win32" else [cv2.CAP_ANY]


def buscar():
    """{nombre: [(índice, método), ...]}, con las cámaras físicas antes que las virtuales."""
    fisicas, virtuales = {}, {}
    try:
        from cv2_enumerate_cameras import enumerate_cameras
        for metodo in _metodos():
            repetidas = {}
            for c in enumerate_cameras(metodo):
                base = c.name or f"Cámara {c.index}"
                repetidas[base] = n = repetidas.get(base, 0) + 1
                nombre = base if n == 1 else f"{base} ({n})"
                ruta = (c.path or "").lower()
                fisica = c.vid is not None or "pci" in ruta or "acpi" in ruta
                grupo = fisicas if fisica or nombre in fisicas else virtuales
                if grupo is fisicas and nombre in virtuales:
                    fisicas[nombre] = virtuales.pop(nombre)
                grupo.setdefault(nombre, []).append((c.index, metodo))
    except Exception:
        # Sin la lista de Windows se prueban los primeros números a ciegas.
        return {f"Cámara {i}": [(i, m) for m in _metodos()] for i in range(3)}
    return {**fisicas, **virtuales}


def abrir(fuentes, cancelar=lambda: False):
    """Devuelve (captura, tiene_imagen). La captura es None si no se pudo abrir.

    Si está ocupada, reintenta unos segundos, salvo que cancelar() dé True."""
    limite = time.monotonic() + ESPERA_OCUPADA
    while True:
        cap, tiene_imagen = _abrir_una_vez(fuentes)
        if cap is not None or cancelar() or time.monotonic() > limite:
            return cap, tiene_imagen
        time.sleep(0.5)


def _abrir_una_vez(fuentes):
    negra = None
    for indice, metodo in fuentes:
        cap = cv2.VideoCapture(indice, metodo)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_FPS, 30)
            limite, leyo = time.monotonic() + ESPERA_IMAGEN, False
            while time.monotonic() < limite:
                ok, cuadro = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
                leyo = True
                if cuadro.mean() > BRILLO_MINIMO:
                    if negra is not None:
                        negra.release()
                    return cap, True
            if leyo and negra is None:
                negra = cap
                continue
        cap.release()
    return negra, False
