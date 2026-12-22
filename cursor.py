"""Mueve el cursor de forma continua, aunque la cámara dé pocos cuadros por segundo.

Entre un cuadro y otro sigue con la velocidad que traía la mano, y así no avanza a saltos.
También detecta si alguien mueve el mouse de verdad, y en ese caso suelta el cursor.
"""
import math
import threading
import time

PASO = 1 / 120
SUAVE = 0.03            # s que tarda en alcanzar el objetivo
ADELANTO = 0.05         # s que como mucho se adelanta al último cuadro
CORTE_ADELANTO = 0.10   # s sin noticias para empezar a volver al último punto conocido
MOUSE_FISICO = 15       # píxeles que tiene que moverse el mouse de verdad para ceder el control


class Cursor(threading.Thread):
    def __init__(self, mouse, iman=None):
        super().__init__(daemon=True)
        self.mouse, self.iman = mouse, iman
        self.candado = threading.Lock()
        self.terminar = threading.Event()
        self.interrumpido = False
        self._olvidar()

    def _olvidar(self):
        self.objetivo = self.actual = None
        self.mano = None            # lo último que pidió la mano, sin el imán
        self.rapidez = 0.0
        self.arrastrando = False
        self.velocidad = (0.0, 0.0)
        self.t = 0.0
        self.empuje = [0.0, 0.0]

    # --- lo que pide el motor de gestos -------------------------------------
    def mover(self, x, y, t=None):
        t = time.perf_counter() if t is None else t
        with self.candado:
            if self.interrumpido:
                return
            if self.objetivo is None:
                self.actual = self.objetivo = (x, y)
                self.mouse.mover(x, y)
                velocidad = (0.0, 0.0)
            else:
                dt = max(t - self.t, 0.01)
                velocidad = ((x - self.mano[0]) / dt, (y - self.mano[1]) / dt)
            self.mano, self.t = (x, y), t
            self.rapidez += 0.5 * (math.hypot(*velocidad) - self.rapidez)
            if self.iman and not self.arrastrando:
                x, y, atraido = self.iman.atraer(x, y, self.rapidez, t)
                if atraido:
                    velocidad = (0.0, 0.0)      # sin adelanto: se pasaría de largo del botón
            self.objetivo, self.velocidad = (x, y), velocidad

    def detener(self):
        """El cursor va al último punto pedido y se queda ahí."""
        with self.candado:
            self.velocidad = (0.0, 0.0)

    def _llegar(self):
        """Los clics van en el punto exacto, no donde venía pasando el cursor."""
        self.velocidad = (0.0, 0.0)
        if self.objetivo is not None and self.actual != self.objetivo:
            self.actual = self.objetivo
            self.mouse.mover(*self.actual)

    def _apuntar(self):
        """El clic vuelve un instante atrás en el tiempo: ahí también vale el imán."""
        if self.iman and self.mano and not self.arrastrando:
            self.objetivo = self.iman.atraer(*self.mano, 0.0, time.perf_counter())[:2]
        self._llegar()

    def bajar(self):
        with self.candado:
            if not self.interrumpido:
                self._apuntar()
                self.arrastrando = True
                self.mouse.bajar()

    def soltar(self):
        with self.candado:
            if not self.interrumpido:
                self._llegar()
            self.arrastrando = False
            self.mouse.soltar()      # siempre: nunca dejar el botón apretado

    def derecho(self):
        with self.candado:
            if not self.interrumpido:
                self._apuntar()
                self.mouse.derecho()

    def scroll(self, pasos):
        with self.candado:
            if not self.interrumpido:
                self.mouse.scroll(pasos)

    # --- control --------------------------------------------------------------
    def olvidar(self):
        with self.candado:
            self._olvidar()
            self.interrumpido = False

    def lo_movio_la_persona(self):
        with self.candado:
            return self.interrumpido

    def paso(self, t):
        with self.candado:
            if self.objetivo is None:
                return
            dx, dy = self.mouse.desvio()
            for i, d in enumerate((dx, dy)):
                self.empuje[i] = self.empuje[i] * 0.9 + (d if abs(d) > 2 else 0)
            quieto = self.actual == self.objetivo
            movido = (dx, dy) if quieto else self.empuje
            if max(abs(movido[0]), abs(movido[1])) > MOUSE_FISICO:
                self._olvidar()
                self.interrumpido = True
                return
            pasado = t - self.t
            adelanto = min(max(pasado, 0.0), ADELANTO)
            if pasado > CORTE_ADELANTO:
                adelanto *= max(0.0, 1 - (pasado - CORTE_ADELANTO) / 0.1)
            k = 1 - math.exp(-PASO / SUAVE)
            nuevo = []
            for actual, objetivo, v in zip(self.actual, self.objetivo, self.velocidad):
                meta = min(1.0, max(0.0, objetivo + v * adelanto))
                nuevo.append(meta if abs(meta - actual) < 2e-4 else actual + k * (meta - actual))
            nuevo = tuple(nuevo)
            if nuevo != self.actual:
                self.actual = nuevo
                self.mouse.mover(*nuevo)

    def run(self):
        while not self.terminar.wait(PASO):
            self.paso(time.perf_counter())
