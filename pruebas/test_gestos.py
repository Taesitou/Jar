import ctypes
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mouse
from gestos import Ajustes, Motor, proporciones, punto_de_control

DT = 1 / 30


def mano(cx=0.5, cy=0.55, pinza=None, cerrados=()):
    """Mano sintética: nudillos en (cx, cy), dedos hacia arriba."""
    xs = {"indice": -0.03, "medio": -0.01, "anular": 0.01, "menique": 0.03}
    base = {"indice": 5, "medio": 9, "anular": 13, "menique": 17}
    p = [(0.0, 0.0, 0.0)] * 21
    p[1], p[2], p[3], p[4] = (-.03, -.02, 0), (-.05, -.04, 0), (-.07, -.06, 0), (-.09, -.08, 0)
    for d, i in base.items():
        x = xs[d]
        largos = (-.09, -.12, -.09, -.06) if d in cerrados else (-.09, -.13, -.15, -.17)
        for k, y in enumerate(largos):
            p[i + k] = (x, y, 0)
    if pinza:
        punta = {"indice": 8, "medio": 12}[pinza]
        p[punta] = (-.05, -.13, -.03)
        p[4] = (-.055, -.125, -.03)
    ox, oy = (p[5][0] + p[9][0]) / 2, p[5][1]
    return [(cx + (x - ox) * 2, cy + (y - oy) * 2) for x, y, _ in p], p


def ver(**k):
    puntos, mundo = mano(**k)
    return punto_de_control(puntos), proporciones(mundo)


class Prueba:
    def __init__(self, **a):
        self.m, self.t, self.log = Motor(Ajustes(**a)), 1.0, []

    def pasar(self, n=1, **k):
        nuevas = []
        for _ in range(n):
            self.t += DT
            nuevas += self.m.procesar(*(ver(**k) if k.get("hay", True) else (None, None)), self.t)
        self.log += nuevas
        return nuevas

    def sin_mano(self, n):
        nuevas = []
        for _ in range(n):
            self.t += DT
            nuevas += self.m.procesar(None, None, self.t)
        self.log += nuevas
        return nuevas


def nombres(acciones, *cuales):
    return [a[0] for a in acciones if a[0] in cuales]


PUNO = ("indice", "medio", "anular", "menique")
BOTONES = ("bajar", "soltar", "derecho", "scroll")


def test_mover_recorre_toda_la_pantalla():
    p = Prueba()
    x0, y0, x1, y1 = p.m.ajustes.zona
    assert p.pasar(60, cx=x0, cy=y0)[-1][1:] == pytest.approx((0, 0), abs=0.01)
    assert p.pasar(60, cx=x1, cy=y1)[-1][1:] == pytest.approx((1, 1), abs=0.01)
    assert not nombres(p.log, *BOTONES)


def test_clic_simple_y_cursor_quieto():
    p = Prueba()
    antes = p.pasar(20)[-1]
    clic = p.pasar(5, pinza="indice", cx=0.505)      # la mano tiembla un poco al cerrar
    clic += p.pasar(4)
    assert nombres(clic, *BOTONES) == ["bajar", "soltar"]
    for a in clic:
        if a[0] == "mover":
            assert a[1:] == pytest.approx(antes[1:], abs=0.005)


def test_doble_clic_en_el_mismo_punto():
    p = Prueba()
    p.pasar(20)
    a = p.pasar(4, pinza="indice") + p.pasar(4, cx=0.505) + p.pasar(4, pinza="indice", cx=0.507) + p.pasar(4, cx=0.507)
    assert nombres(a, *BOTONES) == ["bajar", "soltar", "bajar", "soltar"]
    assert len({x[1:] for x in a if x[0] == "mover"}) == 1


def test_un_cuadro_suelto_no_hace_clic():
    p = Prueba()
    p.pasar(10)
    p.pasar(1, pinza="indice")
    p.pasar(5)
    assert not nombres(p.log, *BOTONES)


def test_arrastrar_con_el_puno_sin_saltos():
    p = Prueba()
    antes = p.pasar(20)[-1]
    assert p.pasar(10, cerrados=PUNO) == []       # quieto no aprieta nada
    a = []
    for i in range(30):
        a += p.pasar(1, cerrados=PUNO, cx=0.5 + i * 0.005)
    assert a[0][1:] == pytest.approx(antes[1:], abs=0.005) and a[1] == ("bajar",)
    assert p.m.boton_abajo and p.m.estado == "Arrastrando"
    a = p.pasar(20, cx=0.645)
    assert a[0] == ("soltar",) and not p.m.boton_abajo
    assert nombres(p.log, *BOTONES) == ["bajar", "soltar"]
    movs = [x[1:] for x in p.log if x[0] == "mover"]
    assert movs[-1][0] > 0.65
    assert max(math.dist(x, y) for x, y in zip(movs, movs[1:])) < 0.04


def test_la_pinza_hace_clic_pero_no_arrastra():
    p = Prueba()
    p.pasar(20)
    a = p.pasar(5, pinza="indice") + p.pasar(20, pinza="indice", cx=0.7)
    assert nombres(a, *BOTONES) == ["bajar", "soltar"]
    assert p.pasar(10, pinza="indice", cx=0.6) == []


def test_cerrar_el_puno_rozando_el_indice_no_hace_clic():
    p = Prueba()
    p.pasar(10)
    imagen, mundo = mano(cerrados=("medio", "anular", "menique"), pinza="indice")
    for _ in range(3):
        p.t += DT
        p.log += p.m.procesar(punto_de_control(imagen), proporciones(mundo), p.t)
    p.pasar(10, cerrados=PUNO)
    assert not nombres(p.log, *BOTONES)


def test_un_puno_que_aparece_de_golpe_no_agarra():
    p = Prueba()
    p.pasar(10, cerrados=PUNO)
    p.pasar(20, cerrados=PUNO, cx=0.7)
    assert p.log == []


def test_clic_derecho_una_sola_vez():
    p = Prueba()
    p.pasar(10)
    p.pasar(30, pinza="medio")
    p.pasar(5)
    assert nombres(p.log, *BOTONES) == ["derecho"]


def test_scroll_en_los_dos_sentidos():
    c = ("anular", "menique")
    for cy, signo in ((0.45, 1), (0.65, -1)):
        p = Prueba()
        p.pasar(10, cerrados=c)
        a = p.pasar(30, cerrados=c, cy=cy)
        assert nombres(a, "scroll") and all(x[1] * signo > 0 for x in a if x[0] == "scroll")
        assert not nombres(a, "mover", "bajar")


def test_senalar_con_el_pulgar_sobre_el_medio_no_es_clic_derecho():
    p = Prueba()
    imagen, mundo = mano(cerrados=("medio", "anular", "menique"))
    mundo[4] = mundo[12]
    acciones = []
    for i in range(10):
        acciones += p.m.procesar(punto_de_control(imagen), proporciones(mundo), 1 + i * DT)
    assert not nombres(acciones, *BOTONES)


def test_perder_la_mano_suelta_el_boton():
    p = Prueba()
    p.pasar(10)
    p.pasar(5, cerrados=PUNO)
    p.pasar(10, cerrados=PUNO, cx=0.6)
    assert p.sin_mano(10) == []                # un parpadeo no corta el arrastre
    assert p.sin_mano(10) == [("soltar",)]
    assert p.sin_mano(10) == []


def test_pausar_suelta_el_boton():
    p = Prueba()
    p.pasar(10)
    p.pasar(5, cerrados=PUNO)
    p.pasar(10, cerrados=PUNO, cx=0.6)
    assert p.m.soltar_todo() == [("soltar",)] and p.m.soltar_todo() == []


def test_temblor_se_suaviza():
    p = Prueba()
    movs = []
    for i in range(90):
        movs += p.pasar(1, cx=0.5 + (0.003 if i % 2 else -0.003))
    xs = [a[1] for a in movs[45:]]
    assert max(xs) - min(xs) < 0.006           # la entrada tiembla 0,009


def test_tamano_de_la_estructura_de_windows():
    assert ctypes.sizeof(mouse._INPUT) == 40   # lo que espera SendInput en 64 bits


# Medidas de MediaPipe en fotos reales: (pulgar-índice, pulgar-medio, largo de cada dedo).
FOTOS = {
    "ok": (0.39, 1.34, (1.16, 1.93, 1.93, 1.70)),
    "redondo": (0.25, 0.34, (1.28, 1.36, 1.33, 1.44)),      # todos los dedos acompañan
    "palma": (0.81, 1.21, (1.79, 2.07, 1.87, 1.85)),
    "palma_de_atras": (0.72, 0.94, (1.45, 1.74, 1.63, 1.65)),
    "garra": (0.56, 0.73, (1.67, 1.86, 1.80, 1.80)),
    "senalar": (0.84, 0.40, (1.80, 1.16, 0.88, 0.78)),
    "dos_dedos": (0.65, 0.95, (1.39, 1.95, 0.89, 0.96)),
    "puno": (0.27, 0.40, (0.95, 0.85, 0.81, 0.95)),
}


def foto(nombre):
    indice, medio, largos = FOTOS[nombre]
    f = {"pinza_indice": indice, "pinza_medio": medio}
    for dedo, largo in zip(PUNO, largos):
        f["largo_" + dedo] = largo
        f["estirado_" + dedo] = 1.2 if largo > 1.3 else 0.9
    return f


def pasar_fotos(*pasos):
    """pasos: (forma, cuadros)."""
    m, t, log = Motor(Ajustes()), 1.0, []
    for forma, n in pasos:
        for _ in range(n):
            t += DT
            log += m.procesar((0.5, 0.55), forma, t)
    return nombres(log, "bajar", "soltar", "derecho")


@pytest.mark.parametrize("pinza", ["ok", "redondo"])
def test_clic_con_medidas_reales(pinza):
    palma = foto("palma")
    assert pasar_fotos((palma, 10), (foto(pinza), 6), (palma, 5)) == ["bajar", "soltar"]
    assert pasar_fotos((palma, 10), (foto(pinza), 6), (palma, 3), (foto(pinza), 6)) == ["bajar", "soltar"] * 2


@pytest.mark.parametrize("pose", ["palma", "palma_de_atras", "garra", "senalar", "dos_dedos", "puno"])
def test_otras_poses_reales_no_hacen_clic(pose):
    assert pasar_fotos((foto("palma"), 10), (foto(pose), 20), (foto("palma"), 10)) == []


@pytest.mark.parametrize("cuadros", [4, 8, 14])
def test_cerrar_el_puno_de_a_poco_no_hace_clic(cuadros):
    a, b = foto("palma"), foto("puno")
    camino = [({k: a[k] + (b[k] - a[k]) * i / cuadros for k in a}, 1) for i in range(cuadros + 1)]
    assert pasar_fotos((a, 10), *camino, (b, 10)) == []


def test_doble_clic_abriendo_poco_los_dedos():
    ok, poco = foto("ok"), {**foto("ok"), "pinza_indice": 0.58}
    assert pasar_fotos((foto("palma"), 10), (ok, 4), (poco, 3), (ok, 4)) == ["bajar", "soltar"] * 2
