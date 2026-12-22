"""Imán: cuando la mano apunta despacio, acerca el cursor al botón o enlace más cercano.

Windows dice dónde están los botones (UI Automation, lo mismo que usan los lectores de
pantalla). Esa consulta puede tardar, así que va en su propio hilo y nunca frena el cursor.
"""
import ctypes
import os
import sys
import threading
import time

LENTO = 0.45          # anchos de pantalla por segundo: más rápido que esto no se está apuntando
VIGENCIA = 0.6        # s que vale la última consulta
ENTRE_CONSULTAS = 0.07
APEGO = 8             # píxeles a favor del botón en el que ya está, para que no salte entre dos
ANCHO_MAXIMO, ALTO_MAXIMO = 700, 200   # más grande que esto no necesita ayuda


def distancia(p, r):
    dx = max(r[0] - p[0], 0, p[0] - r[2])
    dy = max(r[1] - p[1], 0, p[1] - r[3])
    return (dx * dx + dy * dy) ** 0.5


def elegir(p, rectangulos, radio, actual=None):
    """El botón más chico que contiene el punto o, si no hay, el más cercano dentro del radio."""
    dentro = [r for r in rectangulos if distancia(p, r) == 0]
    if dentro:
        return min(dentro, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    cerca = [(distancia(p, r) - (APEGO if r == actual else 0), r) for r in rectangulos]
    cerca = [c for c in cerca if c[0] <= radio]
    return min(cerca)[1] if cerca else None


def meter(p, r):
    """El punto de adentro del botón más cercano a p, sin quedar justo en el borde."""
    m = min(10, (r[2] - r[0]) * 0.25, (r[3] - r[1]) * 0.25)
    return min(max(p[0], r[0] + m), r[2] - m), min(max(p[1], r[1] + m), r[3] - m)


class Iman(threading.Thread):
    def __init__(self, ajustes, pantalla, crear_fuente=None):
        super().__init__(daemon=True)
        self.ajustes, self.pantalla = ajustes, pantalla     # pantalla() da (ancho, alto)
        self.crear_fuente = crear_fuente or (FuenteWindows if sys.platform == "win32" else None)
        self.terminar, self.pedido = threading.Event(), threading.Event()
        self.punto, self.rectangulos, self.t = None, [], 0.0
        self.actual = None
        self.error = ""
        self.ms = 0.0

    @property
    def radio(self):
        return self.ajustes.iman * 6 * self.pantalla()[1] / 1080

    def soltar(self):
        self.actual = None

    def atraer(self, x, y, velocidad, t):
        """(x, y) de 0 a 1 -> (x, y, atraído). velocidad en pantallas por segundo."""
        if not self.ajustes.iman or self.error or velocidad > LENTO:
            self.actual = None
            return x, y, False
        ancho, alto = self.pantalla()
        p = x * (ancho - 1), y * (alto - 1)
        self.punto = p
        self.pedido.set()
        self.actual = elegir(p, self.rectangulos, self.radio, self.actual) if t - self.t < VIGENCIA else None
        if self.actual is None:
            return x, y, False
        px, py = meter(p, self.actual)
        return px / (ancho - 1), py / (alto - 1), True

    def run(self):
        if self.crear_fuente is None:
            return
        try:
            fuente = self.crear_fuente()
        except Exception as e:
            self.error = f"El imán no está disponible ({type(e).__name__}: {e})"
            return
        while not self.terminar.wait(ENTRE_CONSULTAS):
            if not self.pedido.wait(0.5):
                continue
            self.pedido.clear()
            antes = time.perf_counter()
            try:
                self.rectangulos = fuente.cerca(self.punto, self.radio)
            except Exception:       # la ventana se cerró o no contesta: ya habrá otra consulta
                self.rectangulos = []
            self.t = time.perf_counter()
            self.ms = (self.t - antes) * 1000


class FuenteWindows:
    # Botón, casilla, lista desplegable, texto, enlace, ítem de lista, ítem de menú, opción,
    # pestaña, ítem de árbol, botón dividido y encabezado.
    TIPOS = {50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50024, 50031, 50035}
    RECTANGULO, TIPO, HABILITADO, SE_PULSA, MARCO = 30001, 30003, 30010, 30031, 30024
    PADRES = 3              # el punto suele caer en el texto del botón: se busca hacia arriba
    ESPERA = 300            # ms que se le da a un programa para contestar
    REPREGUNTA = 0.012      # s: Chrome contesta primero con un dato viejo y enseguida tiene el bueno

    def __init__(self):
        sys.coinit_flags = 0    # COM multihilo, como pide UI Automation; va antes de importar
        import comtypes.client
        from ctypes import wintypes
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        self.uia = comtypes.client.CreateObject(
            "{e22ad333-b25f-460c-83d0-0581107395c9}", interface=U.IUIAutomation2)
        self.uia.ConnectionTimeout = self.uia.TransactionTimeout = self.ESPERA
        self.pedido = self.uia.CreateCacheRequest()
        for propiedad in (self.RECTANGULO, self.TIPO, self.HABILITADO, self.SE_PULSA, self.MARCO):
            self.pedido.AddProperty(propiedad)
        self.padres = self.uia.ControlViewWalker
        self.Punto = wintypes.POINT
        self.u = ctypes.WinDLL("user32")
        self.u.WindowFromPoint.argtypes = [wintypes.POINT]
        self.u.WindowFromPoint.restype = wintypes.HWND
        self.u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.Dword = wintypes.DWORD

    def _es_propia(self, punto):
        """La ventana de esta app: preguntarle a ella misma podría trabarla."""
        pid = self.Dword()
        self.u.GetWindowThreadProcessId(self.u.WindowFromPoint(punto), ctypes.byref(pid))
        return pid.value == os.getpid()

    def _boton_en(self, x, y, insistir=False):
        punto = self.Punto(round(x), round(y))
        if self._es_propia(punto):
            return None
        e = self.uia.ElementFromPointBuildCache(punto, self.pedido)
        r = self._boton_de(e)
        if r is None and insistir and e and e.GetCachedPropertyValue(self.MARCO) == "Chrome":
            time.sleep(self.REPREGUNTA)
            r = self._boton_de(self.uia.ElementFromPointBuildCache(punto, self.pedido))
        return r

    def _boton_de(self, e):
        """El rectángulo del botón al que pertenece el elemento, o None."""
        for _ in range(self.PADRES + 1):
            if not e:
                return None
            if e.CachedControlType in self.TIPOS or e.GetCachedPropertyValue(self.SE_PULSA):
                r = e.CachedBoundingRectangle
                ancho, alto = r.right - r.left, r.bottom - r.top
                if e.CachedIsEnabled and 4 <= ancho <= ANCHO_MAXIMO and 4 <= alto <= ALTO_MAXIMO:
                    return r.left, r.top, r.right, r.bottom
                return None
            e = self.padres.GetParentElementBuildCache(e, self.pedido)
        return None

    def cerca(self, p, radio):
        a, b = radio * 0.5, radio * 0.95
        d = b * 0.7
        puntos = [(0, 0), (a, 0), (-a, 0), (0, a), (0, -a), (b, 0), (-b, 0), (0, b), (0, -b),
                  (d, d), (-d, d), (d, -d), (-d, -d)]
        encontrados = []
        for dx, dy in puntos:
            q = p[0] + dx, p[1] + dy
            if any(distancia(q, r) == 0 for r in encontrados):
                continue
            try:
                r = self._boton_en(*q, insistir=not encontrados)
            except Exception:       # ese punto no contestó; los demás pueden servir
                continue
            if r and r not in encontrados:
                encontrados.append(r)
        return encontrados
