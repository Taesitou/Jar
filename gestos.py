"""Convierte los 21 puntos de una mano en acciones de mouse.

No toca la cámara ni el mouse, así se puede probar solo (ver pruebas/).
Las posiciones de pantalla van de 0 a 1.
"""
import math
from collections import deque
from dataclasses import dataclass, field

MUNECA = 0
PUNTA_PULGAR = 4
NUDILLO_INDICE, PUNTA_INDICE = 5, 8
NUDILLO_MEDIO, PUNTA_MEDIO = 9, 12
# (nudillo, articulación media, punta) de cada dedo, sin el pulgar
DEDOS = {
    "indice": (5, 6, 8),
    "medio": (9, 10, 12),
    "anular": (13, 14, 16),
    "menique": (17, 18, 20),
}

CUADROS_CONFIRMAR = 2      # cuadros seguidos para aceptar o soltar una pinza
CERRANDO = 0.15            # cuánto se acortan los otros dedos en 0,1 s cuando se está cerrando el puño
REBOTE_PINZA = 0.18        # con abrir esto los dedos ya cuenta como soltar, aunque no se abran del todo
CUADROS_PUNO = 3
CUADROS_SCROLL = 4
GRACIA_SIN_MANO = 0.25     # s que se tolera perder la mano antes de soltar todo
GRACIA_ARRASTRE = 0.50     # lo mismo mientras se arrastra: el puño es más difícil de seguir
RETROCESO_CLIC = 0.10      # s: el clic va donde estaba el cursor antes de cerrar la pinza
RETROCESO_PUNO = 0.25      # s: lo mismo para el puño, que tarda más en cerrarse
UMBRAL_ARRASTRE = 0.025    # cuánto hay que mover el puño para empezar a arrastrar
UMBRAL_QUIETO = 0.025      # cuánto hay que moverse tras un clic para liberar el cursor
ESPERA_DOBLE_CLIC = 0.40   # s que el cursor queda quieto tras un clic
ZONA_MUERTA_SCROLL = 0.04
VELOCIDAD_SCROLL = 60      # pasos de rueda por segundo, por unidad de distancia


@dataclass
class Ajustes:
    velocidad: int = 5      # 1 a 10
    suavizado: int = 5      # 1 a 10
    sensibilidad: int = 5   # 1 a 10, qué tan fácil se activa la pinza
    camara: str = ""        # nombre de la cámara; vacío = elegir sola
    camara2: str = ""       # segunda cámara; vacío = usar una sola
    iman: int = 5           # 0 a 10, 0 = apagado
    calibracion: dict = field(default_factory=dict)   # lo que devuelve Calibrador

    camara_activa = ""      # la pone la app; no se guarda

    @property
    def zona(self):
        """Rectángulo de la imagen (x0, y0, x1, y1) que equivale a toda la pantalla."""
        lado = 0.90 - (self.velocidad - 1) * 0.06
        zona = self.calibracion.get("zona")
        if zona and self.calibracion.get("camara") == self.camara_activa:
            # Con velocidad 5, el recorrido cómodo de la persona equivale a toda la pantalla.
            x0, y0, x1, y1 = zona
            k = lado / 0.66 / 2
            cx, cy, mx, my = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * k, (y1 - y0) * k
            return cx - mx, cy - my, cx + mx, cy + my
        cx, cy = 0.5, 0.55
        return cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2

    def limites(self):
        """Desde qué número cada proporción cuenta como pinza, dedo cerrado, abierto o estirado."""
        c = self.calibracion
        entre = lambda par, k: par[0] + (par[1] - par[0]) * k
        cierra = {d: self.pinza_cierra for d in ("indice", "medio")}
        abre = {d: self.pinza_abre for d in ("indice", "medio")}
        for d, par in c.get("pinza", {}).items():
            cierra[d] = entre(par, 0.15 + self.sensibilidad * 0.04)
            abre[d] = entre(par, 0.40 + self.sensibilidad * 0.04)
        largo, estirado = c.get("largo", {}), c.get("estirado", {})
        return {"cierra": cierra, "abre": abre,
                "cerrado": {d: entre(largo[d], 0.45) if largo else 1.12 for d in DEDOS},
                "abierto": {d: entre(largo[d], 0.70) if largo else 1.25 for d in DEDOS},
                "estirado": {d: entre(estirado[d], 0.5) if estirado else 1.08 for d in DEDOS}}

    @property
    def pinza_cierra(self):
        # En fotos reales, con las yemas tocándose, MediaPipe da entre 0,25 y 0,39 (los puntos están
        # dentro del dedo, no en la piel); con la mano abierta da 0,7 o más.
        return 0.32 + self.sensibilidad * 0.026

    @property
    def pinza_abre(self):
        return self.pinza_cierra * 1.3

    @property
    def corte_minimo(self):
        return 3.2 - self.suavizado * 0.28


class FiltroOneEuro:
    """Suaviza mucho con la mano quieta y poco cuando se mueve rápido."""

    def __init__(self, beta=12.0, corte_derivada=1.5):
        self.beta, self.corte_derivada = beta, corte_derivada
        self.reiniciar()

    def reiniciar(self):
        self.x = None
        self.dx = 0.0
        self.t = None

    @staticmethod
    def _alfa(corte, dt):
        r = 2 * math.pi * corte * dt
        return r / (r + 1)

    def __call__(self, x, t, corte_minimo):
        if self.x is None:
            self.x, self.t = x, t
            return x
        dt = max(t - self.t, 1e-3)
        self.t = t
        a = self._alfa(self.corte_derivada, dt)
        self.dx += a * ((x - self.x) / dt - self.dx)
        a = self._alfa(corte_minimo + self.beta * abs(self.dx), dt)
        self.x += a * (x - self.x)
        return self.x


def _limitar(v):
    return min(1.0, max(0.0, v))


def punto_de_control(puntos):
    """Se siguen los nudillos, que casi no se mueven al juntar los dedos."""
    a, b = puntos[NUDILLO_INDICE], puntos[NUDILLO_MEDIO]
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2


def proporciones(mundo):
    """Forma de la mano en números que no dependen de su tamaño, la distancia ni el ángulo."""
    d = lambda a, b: math.dist(mundo[a], mundo[b]) or 1e-6
    tamano = d(MUNECA, NUDILLO_MEDIO)
    p = {"pinza_indice": d(PUNTA_PULGAR, PUNTA_INDICE) / tamano,
         "pinza_medio": d(PUNTA_PULGAR, PUNTA_MEDIO) / tamano}
    for nombre, (nudillo, media, punta) in DEDOS.items():
        p["estirado_" + nombre] = d(punta, MUNECA) / d(media, MUNECA)
        p["largo_" + nombre] = d(punta, MUNECA) / d(nudillo, MUNECA)
    return p


def combinar_proporciones(a, b):
    return {k: (a[k] + b[k]) / 2 for k in a}


def medir(p, limites):
    """Interpreta las proporciones: qué dedos están estirados o cerrados."""
    estirado = {d: p["estirado_" + d] > limites["estirado"][d] for d in DEDOS}
    cerrado = {d: p["largo_" + d] < limites["cerrado"][d] for d in DEDOS}
    return {
        "indice": p["pinza_indice"],
        "medio": p["pinza_medio"],
        "largo": {d: p["largo_" + d] for d in DEDOS},
        "cerrado": cerrado,
        "estirado": estirado,
        "puno": all(cerrado.values()),
        "puno_abierto": sum(p["largo_" + d] > limites["abierto"][d] for d in DEDOS) >= 2,
        "dos_dedos": estirado["indice"] and estirado["medio"]
        and not estirado["anular"] and not estirado["menique"],
    }


class Motor:
    """Recibe la mano cuadro por cuadro y devuelve una lista de acciones:

    ("mover", x, y)  ("bajar",)  ("soltar",)  ("derecho",)  ("scroll", pasos)
    """

    def __init__(self, ajustes):
        self.ajustes = ajustes
        self.fx, self.fy = FiltroOneEuro(), FiltroOneEuro()
        self.boton_abajo = False
        self._olvidar_mano()

    def _olvidar_mano(self):
        self.fx.reiniciar()
        self.fy.reiniciar()
        self.historial = deque()
        self.pinza = None            # None, "indice" o "medio"
        self.candidata, self.cuenta = None, 0
        self.minimo_pinza = 0.0
        self.largos = deque()        # (t, largo de cada dedo) del último instante
        self.puno, self.cuenta_puno = False, 0
        self.vio_mano_abierta = False   # un puño que aparece de golpe no agarra nada
        self.arrastrando = False
        self.ancla_mano = self.ancla_cursor = None
        self.ultimo_cursor = None
        self.quieto_hasta = 0.0
        self.desvio = (0.0, 0.0)
        self.cuenta_scroll, self.origen_scroll, self.resto_scroll = 0, None, 0.0
        self.ultima_vez = None
        self.estado = "Sin mano"

    def soltar_todo(self):
        """Para pausar, salir o perder la mano: nunca dejar el botón apretado."""
        acciones = [("soltar",)] if self.boton_abajo else []
        self.boton_abajo = False
        self._olvidar_mano()
        return acciones

    def procesar(self, punto, forma, t):
        """punto: ver punto_de_control. forma: ver proporciones. Sin mano, los dos son None."""
        if punto is None:
            gracia = GRACIA_ARRASTRE if self.arrastrando else GRACIA_SIN_MANO
            if self.ultima_vez is not None and t - self.ultima_vez > gracia:
                return self.soltar_todo()
            return []
        dt = 0.0 if self.ultima_vez is None else min(t - self.ultima_vez, 0.1)
        self.ultima_vez = t

        x0, y0, x1, y1 = self.ajustes.zona
        mx, my = punto
        corte = self.ajustes.corte_minimo
        mano = (self.fx(_limitar((mx - x0) / (x1 - x0)), t, corte),
                self.fy(_limitar((my - y0) / (y1 - y0)), t, corte))
        self.historial.append((t, mano))
        while len(self.historial) > 1 and t - self.historial[0][0] > RETROCESO_PUNO:
            self.historial.popleft()

        self.limites = self.ajustes.limites()
        m = medir(forma, self.limites)
        self.medidas = m
        self.largos.append((t, m["largo"]))
        while t - self.largos[0][0] > 0.11:
            self.largos.popleft()

        if self.puno:
            return self._con_puno(m, mano, t)
        if not self.pinza and self._cierra_puno(m):
            self._cortar_scroll()
            self.puno, self.cuenta_puno, self.candidata, self.cuenta = True, 0, None, 0
            self.ancla_mano = mano
            self.ancla_cursor = self._con_desvio(self._mano_hace(RETROCESO_PUNO, t))
            self.quieto_hasta = 0.0
            self.estado = "Puño: movelo para arrastrar"
            return []

        cambio = self._actualizar_pinza(m)
        if cambio == "cierra":
            return self._cerrar_pinza(t)
        if cambio == "abre":
            self._dejar_quieto(mano, t)
            return []
        if self.pinza:
            return []
        if m["puno"]:
            return []

        if m["dos_dedos"] and self.candidata is None:
            self.cuenta_scroll += 1
            if self.cuenta_scroll >= CUADROS_SCROLL:
                return self._scroll(mano, dt)
        else:
            self._cortar_scroll()
        return self._mover(mano, t)

    def _mano_hace(self, segundos, t):
        """Dónde estaba la mano hace un momento, antes de que cerrar los dedos la moviera."""
        for cuando, mano in self.historial:
            if t - cuando <= segundos:
                return mano
        return self.historial[-1][1]

    # --- puño: arrastrar ----------------------------------------------------
    def _cierra_puno(self, m):
        if not m["puno"]:
            self.cuenta_puno = 0
            self.vio_mano_abierta = self.vio_mano_abierta or m["puno_abierto"]
            return False
        self.cuenta_puno += 1
        return self.vio_mano_abierta and self.cuenta_puno >= CUADROS_PUNO

    def _con_puno(self, m, mano, t):
        if m["puno_abierto"]:
            # Mientras se abre la mano el cursor queda quieto, para soltar en el lugar justo.
            self.cuenta_puno += 1
            return self._abrir_puno(mano, t) if self.cuenta_puno >= CUADROS_PUNO else []
        self.cuenta_puno = 0
        dx, dy = mano[0] - self.ancla_mano[0], mano[1] - self.ancla_mano[1]
        if not self.arrastrando:
            if math.hypot(dx, dy) < UMBRAL_ARRASTRE:
                return []
            # El botón baja recién al mover: un puño quieto no hace nada.
            self.arrastrando = self.boton_abajo = True
            self.ancla_mano = mano         # arranca desde acá, sin salto
            self.estado = "Arrastrando"
            return [("mover", *self.ancla_cursor), ("bajar",)]
        self.ultimo_cursor = (_limitar(self.ancla_cursor[0] + dx), _limitar(self.ancla_cursor[1] + dy))
        return [("mover", *self.ultimo_cursor)]

    def _abrir_puno(self, mano, t):
        acciones = []
        if self.arrastrando:
            acciones.append(("soltar",))
            self.ancla_cursor = self.ultimo_cursor or self.ancla_cursor
        self.puno = self.arrastrando = self.boton_abajo = False
        self.cuenta_puno, self.ultimo_cursor = 0, None
        self._dejar_quieto(mano, t)
        return acciones

    # --- pinzas: clics -----------------------------------------------------------
    def _cual_pinza(self, m):
        """El dedo que está tocando el pulgar: "indice", "medio" o None."""
        cierra, cerrado = self.limites["cierra"], m["cerrado"]
        if m["puno"] or self.origen_scroll is not None:
            return None
        # Al juntar el índice, el medio suele venir atrás: gana solo si está claramente más cerca.
        if m["medio"] < cierra["medio"] and m["medio"] < m["indice"] * 0.7:
            # Al señalar, el pulgar se apoya en el medio con el anular y el meñique cerrados: no es pinza.
            senala = cerrado["medio"] or cerrado["anular"] and cerrado["menique"]
            return None if senala else "medio"
        if m["indice"] < cierra["indice"] and m["largo"]["indice"] > self.limites["cerrado"]["indice"] * 0.9:
            return "indice"
        return None

    def _cerrando_puno(self, m, candidata):
        """True si los otros dedos se están doblando: el índice roza el pulgar camino al puño."""
        otros = [d for d in DEDOS if d != candidata]
        antes = self.largos[0][1]
        return sum(antes[d] - m["largo"][d] for d in otros) / len(otros) > CERRANDO

    def _actualizar_pinza(self, m):
        if self.pinza:
            ahora = m[self.pinza]
            self.minimo_pinza = min(self.minimo_pinza, ahora)
            abierta = ahora > min(self.limites["abre"][self.pinza], self.minimo_pinza + REBOTE_PINZA)
            self.cuenta = self.cuenta + 1 if abierta else 0
            if self.cuenta >= CUADROS_CONFIRMAR:
                self.cuenta = 0
                return "abre"
            return None
        candidata = self._cual_pinza(m)
        if candidata is None or candidata != self.candidata:
            self.candidata, self.cuenta = candidata, 1 if candidata else 0
            return None
        self.cuenta += 1
        if self.cuenta >= CUADROS_CONFIRMAR and not self._cerrando_puno(m, candidata):
            self.pinza, self.candidata, self.cuenta = candidata, None, 0
            self.minimo_pinza = m[candidata]
            return "cierra"
        return None

    def _cerrar_pinza(self, t):
        self._cortar_scroll()
        if not (self.ancla_cursor and t < self.quieto_hasta):   # si no, doble clic en el mismo lugar
            self.ancla_cursor = self._con_desvio(self._mano_hace(RETROCESO_CLIC, t))
        if self.pinza == "medio":
            self.estado = "Clic derecho"
            return [("mover", *self.ancla_cursor), ("derecho",)]
        self.estado = "Clic"
        return [("mover", *self.ancla_cursor), ("bajar",), ("soltar",)]

    def _dejar_quieto(self, mano, t):
        """Tras un clic o un arrastre el cursor espera un momento donde quedó."""
        self.pinza = None
        self.ancla_mano = mano
        self.quieto_hasta = t + ESPERA_DOBLE_CLIC
        self.desvio = (self.ancla_cursor[0] - mano[0], self.ancla_cursor[1] - mano[1])
        self.historial.clear()
        self.historial.append((t, mano))
        self.estado = "Moviendo"

    # --- movimiento y scroll ----------------------------------------------
    def _con_desvio(self, mano):
        return _limitar(mano[0] + self.desvio[0]), _limitar(mano[1] + self.desvio[1])

    def _mover(self, mano, t):
        self.estado = "Moviendo"
        if t < self.quieto_hasta:
            if math.dist(mano, self.ancla_mano) < UMBRAL_QUIETO:
                return []
            self.quieto_hasta = 0.0
            self.desvio = (self.ancla_cursor[0] - mano[0], self.ancla_cursor[1] - mano[1])
        # La diferencia que dejó el clic se va de a poco, para que el cursor no salte.
        self.desvio = (self.desvio[0] * 0.85, self.desvio[1] * 0.85)
        return [("mover", *self._con_desvio(mano))]

    def _cortar_scroll(self):
        self.cuenta_scroll, self.origen_scroll, self.resto_scroll = 0, None, 0.0

    def _scroll(self, mano, dt):
        """Como un joystick: cuanto más lejos del punto inicial, más rápido."""
        self.estado = "Scroll"
        if self.origen_scroll is None:
            self.origen_scroll = mano[1]
        d = self.origen_scroll - mano[1]   # positivo: la mano subió
        if abs(d) < ZONA_MUERTA_SCROLL:
            self.resto_scroll = 0.0
            return []
        self.resto_scroll += math.copysign(abs(d) - ZONA_MUERTA_SCROLL, d) * VELOCIDAD_SCROLL * dt
        pasos = int(self.resto_scroll)
        self.resto_scroll -= pasos
        return [("scroll", pasos)] if pasos else []
