import math

import pytest
from test_gestos import BOTONES, DT, PUNO, nombres, ver

from fusion import Fusion, Observacion
from gestos import Ajustes, Motor


def obs(t, lado="Right", **k):
    return Observacion(t, *ver(**k), lado)


def nada(t):
    return Observacion(t)


class Dos:
    def __init__(self):
        self.f, self.m, self.t, self.log = Fusion(), Motor(Ajustes()), 1.0, []

    def pasar(self, a, b, n=1):
        """a y b: función de t que da la observación de cada cámara."""
        nuevas = []
        for _ in range(n):
            self.t += DT
            nuevas += self.m.procesar(*self.f.combinar(a(self.t), b(self.t - 0.01), self.t), self.t)
        self.log += nuevas
        return nuevas


def test_una_sola_camara_queda_igual():
    f = Fusion()
    o = obs(1.0, cx=0.4)
    assert f.combinar(o, None, 1.0) == (o.punto, o.proporciones) and f.manda == 1


def test_la_segunda_completa_un_clic_que_la_principal_ve_mal():
    p = Dos()
    clara = lambda t: obs(t, pinza="indice")
    dudosa = lambda t: obs(t)._replace(proporciones={**obs(t).proporciones, "pinza_indice": 0.45})
    p.pasar(obs, obs, 10)
    p.pasar(dudosa, nada, 6)
    assert not nombres(p.log, *BOTONES)        # sola no alcanza
    p.pasar(obs, obs, 6)
    p.pasar(dudosa, clara, 6)
    assert nombres(p.log, *BOTONES) == ["bajar", "soltar"]


def test_el_relevo_no_hace_saltar_el_cursor():
    p = Dos()
    segunda = lambda t: obs(t, cx=0.3, cy=0.45)
    p.pasar(obs, segunda, 30)
    p.pasar(nada, segunda, 30)
    assert p.f.manda == 2
    p.pasar(lambda t: obs(t, cx=0.53), segunda, 60)
    assert p.f.manda == 1
    movs = [a[1:] for a in p.log if a[0] == "mover"]
    assert max(math.dist(x, y) for x, y in zip(movs, movs[1:])) < 0.02


def test_el_arrastre_sigue_aunque_la_principal_pierda_la_mano():
    p = Dos()
    p.pasar(obs, obs, 10)
    for i in range(40):
        puno = lambda t: obs(t, cerrados=PUNO, cx=0.5 + i * 0.004)
        p.pasar(puno if i < 20 else nada, puno)
    assert p.m.boton_abajo and nombres(p.log, *BOTONES) == ["bajar"]
    p.pasar(nada, nada, 30)
    assert nombres(p.log, *BOTONES) == ["bajar", "soltar"]


def test_no_mezcla_la_mano_derecha_con_la_izquierda():
    f = Fusion()
    a, b = obs(1.0), obs(1.0, lado="Left", pinza="indice")
    assert f.combinar(a, b, 1.0) == (a.punto, a.proporciones) and not f.combinadas


def test_ignora_un_cuadro_viejo_de_la_segunda():
    f = Fusion()
    a, b = obs(2.0), obs(1.0, pinza="indice")
    assert f.combinar(a, b, 2.0)[1] == pytest.approx(a.proporciones)
