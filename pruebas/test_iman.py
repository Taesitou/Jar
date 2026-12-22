import time

import pytest
from test_cursor import Reloj

from cursor import Cursor
from gestos import Ajustes
from iman import FuenteWindows, Iman, distancia, elegir, meter

BOTON = (1000, 500, 1100, 530)
VECINO = (1000, 540, 1100, 570)


def nuevo(rectangulos=(BOTON,), **a):
    i = Iman(Ajustes(**a), lambda: (1921, 1081), lambda: None)
    i.rectangulos, i.t = list(rectangulos), 1e18      # siempre vigente
    return i


def test_elige_el_mas_cercano_y_respeta_el_radio():
    assert elegir((1050, 480), [BOTON, VECINO], 30) == BOTON
    assert elegir((1050, 460), [BOTON, VECINO], 30) is None
    assert elegir((1050, 536), [BOTON, VECINO], 30) == VECINO
    assert elegir((1050, 536), [BOTON, VECINO], 30, actual=BOTON) == BOTON   # no salta entre dos
    grande = (900, 400, 1200, 600)
    assert elegir((1050, 510), [grande, BOTON], 30) == BOTON


def test_queda_adentro_del_boton():
    x, y = meter((990, 480), BOTON)
    assert distancia((x, y), BOTON) == 0 and x > BOTON[0] and y > BOTON[1]
    assert meter((1050, 515), BOTON) == (1050, 515)     # adentro no molesta


def test_apagado_rapido_o_vencido_no_atrae():
    cerca = (1050 / 1920, 480 / 1080)
    assert nuevo().atraer(*cerca, 0.0, 1.0)[2]
    assert not nuevo(iman=0).atraer(*cerca, 0.0, 1.0)[2]
    assert not nuevo().atraer(*cerca, 2.0, 1.0)[2]
    viejo = nuevo()
    viejo.t = 0.0
    assert not viejo.atraer(*cerca, 0.0, 1.0)[2]


def con_iman(**a):
    r = Reloj()
    r.c = Cursor(r.mouse, nuevo(**a))
    return r


def test_apuntar_despacio_termina_sobre_el_boton_y_ahi_hace_clic():
    r = con_iman()
    for i in range(30):
        r.c.mover(1050 / 1920, (440 + i * 1.4) / 1080, r.t)     # llega a 480: 20 px antes del botón
        r.correr(1 / 30)
    r.c.bajar()
    r.c.soltar()
    movs = [a for a in r.mouse.acciones if a[0] == "mover"]
    x, y = movs[-1][1] * 1920, movs[-1][2] * 1080
    assert distancia((x, y), BOTON) == 0
    assert max(a[2] * 1080 for a in movs) < 530                  # no se pasó de largo
    assert [a[0] for a in r.mouse.acciones[-2:]] == ["bajar", "soltar"]


def test_al_arrastrar_no_atrae():
    r = con_iman()
    r.c.mover(0.2, 0.2, r.t)
    r.c.bajar()
    for i in range(20):
        r.c.mover(1050 / 1920, 480 / 1080, r.t)
        r.correr(1 / 30)
    assert r.mouse.acciones[-1][1:] == pytest.approx((1050 / 1920, 480 / 1080), abs=1e-3)


def test_si_windows_no_lo_permite_avisa_y_sigue():
    def falla():
        raise OSError("sin permiso")
    i = Iman(Ajustes(), lambda: (1920, 1080), falla)
    i.start()
    i.join(2)
    assert "sin permiso" in i.error and i.atraer(0.5, 0.5, 0.0, 1.0) == (0.5, 0.5, False)


def test_a_chrome_se_le_pregunta_dos_veces():
    class Elemento:
        CachedIsEnabled = True

        def __init__(self, tipo, marco):
            self.CachedControlType, self.marco = tipo, marco
            self.CachedBoundingRectangle = type("R", (), dict(zip(("left", "top", "right", "bottom"), BOTON)))

        def GetCachedPropertyValue(self, propiedad):
            return self.marco if propiedad == FuenteWindows.MARCO else False

    class Uia:      # la primera respuesta en cada punto es la página entera; la segunda, el botón
        def __init__(self, marco):
            self.marco, self.vistos = marco, set()

        def ElementFromPointBuildCache(self, punto, _pedido):
            repetido = punto in self.vistos
            self.vistos.add(punto)
            return Elemento(50000 if repetido else 50030, self.marco)

    def fuente(marco):
        f = FuenteWindows.__new__(FuenteWindows)
        f.uia, f.pedido, f.Punto = Uia(marco), None, lambda x, y: (x, y)
        f._es_propia = lambda punto: False
        f.padres = type("P", (), {"GetParentElementBuildCache": lambda self, e, p: None})()
        return f

    assert fuente("Chrome").cerca((1050, 515), 30) == [BOTON]
    assert fuente("Win32").cerca((1050, 515), 30) == []      # a los demás no se les insiste


def test_consulta_en_segundo_plano():
    class Fuente:
        def cerca(self, p, radio):
            return [BOTON]
    i = Iman(Ajustes(), lambda: (1921, 1081), Fuente)
    i.start()
    limite = time.perf_counter() + 2
    while not i.atraer(1050 / 1920, 480 / 1080, 0.0, time.perf_counter())[2]:
        assert time.perf_counter() < limite
        time.sleep(0.01)
    i.terminar.set()
