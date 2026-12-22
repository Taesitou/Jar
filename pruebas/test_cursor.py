import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cursor import PASO, Cursor
from mouse import MouseSimulado


class Reloj:
    def __init__(self):
        self.mouse = MouseSimulado()
        self.c, self.t = Cursor(self.mouse), 10.0

    def correr(self, segundos):
        for _ in range(round(segundos / PASO)):
            self.t += PASO
            self.c.paso(self.t)

    def xs(self):
        return [a[1] for a in self.mouse.acciones if a[0] == "mover"]


def test_avanza_parejo_con_15_cuadros_por_segundo():
    r = Reloj()
    for i in range(30):
        r.c.mover(0.1 + i * 0.02, 0.5, r.t)
        r.correr(1 / 15)
    saltos = [b - a for a, b in zip(r.xs()[60:], r.xs()[61:])]
    assert min(saltos) > 0 and max(saltos) < 0.004      # sin suavizar serían saltos de 0,02


def test_para_en_el_ultimo_punto():
    r = Reloj()
    for i in range(10):
        r.c.mover(0.1 + i * 0.05, 0.5, r.t)
        r.correr(1 / 30)
    r.correr(1)
    assert r.xs()[-1] == pytest.approx(0.55)
    n = len(r.mouse.acciones)
    r.correr(1)
    assert len(r.mouse.acciones) == n                   # quieto no manda nada


def test_el_clic_va_en_el_punto_exacto():
    r = Reloj()
    r.c.mover(0.1, 0.1, r.t)
    r.correr(0.03)
    r.c.mover(0.9, 0.9, r.t)
    r.c.bajar()
    assert r.mouse.acciones[-2:] == [("mover", 0.9, 0.9), ("bajar",)]


@pytest.mark.parametrize("en_movimiento, desvio", [(False, 20), (True, 5)])
def test_cede_si_mueven_el_mouse_fisico(en_movimiento, desvio):
    r = Reloj()
    r.c.mover(0.2, 0.5, r.t)
    r.correr(0.1)
    r.mouse.desvio = lambda: (desvio, 0)
    for i in range(6):
        if en_movimiento:
            r.c.mover(0.2 + i * 0.05, 0.5, r.t)
        r.correr(1 / 30)
    assert r.c.lo_movio_la_persona()
    n = len(r.mouse.acciones)
    r.c.mover(0.8, 0.8, r.t)
    r.c.bajar()
    assert len(r.mouse.acciones) == n                   # ni mueve ni hace clic
    r.c.soltar()
    assert r.mouse.acciones[-1] == ("soltar",)          # pero siempre suelta


def test_un_pixel_de_redondeo_no_molesta():
    r = Reloj()
    r.mouse.desvio = lambda: (1, -1)
    for i in range(30):
        r.c.mover(0.2 + i * 0.01, 0.5, r.t)
        r.correr(1 / 30)
    assert not r.c.lo_movio_la_persona()
