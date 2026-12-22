"""Un hilo por cámara: la abre, busca la mano en cada cuadro y publica lo que vio."""
import os
import sys
import threading
import time
from pathlib import Path

# Sin esto, abrir una cámara ocupada puede dejar colgado a OpenCV medio minuto. Va antes de importar cv2.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

import camaras
from fusion import Observacion
from gestos import proporciones, punto_de_control

MODELO = Path(__file__).resolve().parent / "hand_landmarker.task"
ANCHO_MAXIMO = 960        # Camo manda 1080p aunque se le pida menos; analizar eso entero es muy lento
REPETIDOS_MAXIMO = 4      # cuadros iguales seguidos que se saltean
ABRIENDO = threading.Lock()   # abrir dos cámaras a la vez puede hacer fallar a las dos


class Lector(threading.Thread):
    def __init__(self, ajustes, aviso, segunda=False, video=None):
        super().__init__(daemon=True)
        self.ajustes, self.aviso, self.segunda, self.video = ajustes, aviso, segunda, video
        self.terminar = threading.Event()
        self.recargar = threading.Event()   # elegir otra cámara o volver a buscarlas
        self.camaras = {}
        self.en_uso = ""
        self.estado = "Abriendo la cámara…"
        self.error = None
        self.obs = None
        self.fps = 0.0

    @property
    def apagado(self):
        return self.segunda and not self.ajustes.camara2 and not self.video

    def _hilos(self):
        """Medido en un i7-9700K con GTX 1050 Ti: 4 hilos bajan la detección de 10 a 5,5 ms por
        cuadro, igual que la placa de video pero más parejo. Con dos cámaras se reparten."""
        return max(1, min(2 if self.ajustes.camara2 else 4, (os.cpu_count() or 2) // 2))

    def _interrumpido(self):
        return self.terminar.is_set() or self.recargar.is_set()

    def _abrir_camara(self):
        """Devuelve la captura, o None con el motivo en self.estado."""
        if self.video:
            return cv2.VideoCapture(self.video)
        self.estado = "Buscando cámaras…"
        self.camaras = camaras.buscar()
        if not self.camaras:
            self.estado = ("Windows no muestra ninguna cámara. Revisá que esté conectada y que los "
                           "permisos de cámara estén activados.")
            return None
        elegida = self.ajustes.camara2 if self.segunda else self.ajustes.camara
        if self.segunda and elegida == self.ajustes.camara:
            self.estado = "Es la misma cámara que la principal: elegí otra."
            return None
        if elegida and elegida not in self.camaras:
            self.estado = f"No encuentro «{elegida}». Conectala o elegí otra de la lista."
            return None
        candidatas = [elegida] if elegida else [n for n in self.camaras if n != self.ajustes.camara2]
        negras = []
        for nombre in candidatas:
            if self._interrumpido():
                return None
            self.estado = f"Abriendo «{nombre}»… puede tardar unos segundos"
            cap, tiene_imagen = camaras.abrir(self.camaras[nombre], self._interrumpido)
            if cap is not None and (tiene_imagen or elegida):
                self.en_uso = nombre
                return cap
            if cap is not None:
                negras.append(nombre)
                cap.release()
        if negras:
            self.estado = ("La cámara abre pero la imagen sale negra. Fijate si tiene una tapita o "
                           "una tecla que la apague, o elegí otra de la lista.")
        else:
            self.estado = ("No pude abrir la cámara. Cerrá otros programas que la usen (Zoom, Meet, "
                           "OBS) o revisá los permisos.")
        return None

    def run(self):
        try:
            # El modelo se pasa en memoria: así funciona aunque la ruta tenga tildes o eñes.
            modelo = MODELO.read_bytes()
            while not self.terminar.is_set():
                if self.apagado:
                    self.estado = ""
                    self.recargar.clear()
                    self.recargar.wait(0.5)
                    continue
                hilos = self._hilos()
                opciones = vision.HandLandmarkerOptions(
                    base_options=BaseOptions(model_asset_buffer=modelo, cpu_num_threads=hilos),
                    running_mode=vision.RunningMode.VIDEO, num_hands=1,
                    min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6,
                    min_tracking_confidence=0.6)
                with vision.HandLandmarker.create_from_options(opciones) as detector:
                    while not self.terminar.is_set() and not self.apagado and hilos == self._hilos():
                        self._usar_camara(detector)
                self.en_uso = ""
                self._publicar(None)
        except Exception as e:  # se muestra en la ventana: no hay consola a la vista
            self.error = f"{type(e).__name__}: {e}"

    def _publicar(self, obs):
        with self.aviso:
            self.obs = obs
            self.aviso.notify_all()

    def _usar_camara(self, detector):
        self.recargar.clear()
        self.en_uso, self.fps = "", 0.0
        self._publicar(None)
        with ABRIENDO:
            cap = self._abrir_camara()
        if cap is None:
            reintentar = time.monotonic() + 5
            while time.monotonic() < reintentar and not self._interrumpido():
                time.sleep(0.05)
            return
        self.estado = ""
        ultima_marca, fallos, anterior = 0, 0, time.perf_counter()
        anterior_muestra, repetidos = None, 0
        try:
            while not self._interrumpido():
                ok, bgr = cap.read()
                if not ok:
                    if self.video:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    fallos += 1
                    if fallos > 30:
                        return      # se desconectó: se vuelve a abrir
                    time.sleep(0.03)
                    continue
                fallos = 0
                # Camo repite cuadros: analizarlos gasta procesador y hace frenar el cursor.
                muestra = bgr[::8, ::8].copy()
                if repetidos < REPETIDOS_MAXIMO and np.array_equal(muestra, anterior_muestra):
                    repetidos += 1
                    continue
                anterior_muestra, repetidos = muestra, 0
                alto, ancho = bgr.shape[:2]
                if ancho > ANCHO_MAXIMO:
                    bgr = cv2.resize(bgr, (ANCHO_MAXIMO, round(alto * ANCHO_MAXIMO / ancho)))
                rgb = cv2.cvtColor(cv2.flip(bgr, 1), cv2.COLOR_BGR2RGB)
                ahora = time.perf_counter()
                ultima_marca = max(ultima_marca + 1, int(ahora * 1000))
                r = detector.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ultima_marca)
                if r.hand_landmarks:
                    puntos = [(p.x, p.y) for p in r.hand_landmarks[0]]
                    mundo = [(p.x, p.y, p.z) for p in r.hand_world_landmarks[0]]
                    obs = Observacion(ahora, punto_de_control(puntos), proporciones(mundo),
                                      r.handedness[0][0].category_name, puntos, rgb)
                else:
                    obs = Observacion(ahora, rgb=rgb, negra=rgb.mean() < camaras.BRILLO_MINIMO)
                self.fps = 0.9 * self.fps + 0.1 / max(ahora - anterior, 1e-3)
                anterior = ahora
                self._publicar(obs)
        finally:
            cap.release()
