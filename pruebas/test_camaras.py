import sys
import threading
from pathlib import Path
from types import SimpleNamespace as Cam

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
import camaras
import lector
from gestos import Ajustes


def nuevo(ajustes, segunda=False):
    return lector.Lector(ajustes, threading.Condition(), segunda)


class CapFalsa:
    def __init__(self, brillo):
        self.brillo, self.liberada = brillo, False

    def isOpened(self):
        return self.brillo is not None

    def set(self, *_):
        pass

    def read(self):
        return True, np.full((4, 4, 3), self.brillo, np.uint8)

    def release(self):
        self.liberada = True


@pytest.fixture
def equipo(monkeypatch):
    """Una virtual negra, una física ocupada y una física que anda."""
    import cv2_enumerate_cameras
    lista = [Cam(index=0, name="Virtual", path="", vid=None),
             Cam(index=1, name="Ocupada", path="usb#vid_1", vid=1),
             Cam(index=2, name="Buena", path="usb#vid_2", vid=2)]
    brillos, abiertas = {0: 0, 1: None, 2: 90}, []

    def captura(indice, _metodo):
        abiertas.append(CapFalsa(brillos[indice]))
        return abiertas[-1]

    monkeypatch.setattr(cv2_enumerate_cameras, "enumerate_cameras", lambda _m: lista)
    monkeypatch.setattr(camaras.cv2, "VideoCapture", captura)
    monkeypatch.setattr(camaras, "ESPERA_IMAGEN", 0.02)
    monkeypatch.setattr(camaras, "ESPERA_OCUPADA", 0)
    return Cam(lista=lista, brillos=brillos, abiertas=abiertas)


def test_fisicas_primero(equipo):
    assert list(camaras.buscar()) == ["Ocupada", "Buena", "Virtual"]


def test_automatica_elige_la_que_da_imagen(equipo):
    s = nuevo(Ajustes())
    assert s._abrir_camara().brillo == 90 and s.en_uso == "Buena"


def test_elegida_por_nombre_aunque_cambie_el_numero(equipo):
    equipo.lista[0].index, equipo.lista[2].index = 2, 0
    equipo.brillos.update({0: 90, 2: 0})
    s = nuevo(Ajustes(camara="Buena"))
    assert s._abrir_camara().brillo == 90


def test_mensajes_de_error(equipo):
    s = nuevo(Ajustes(camara="Otra"))
    assert s._abrir_camara() is None and "Otra" in s.estado
    s.ajustes.camara = "Ocupada"
    assert s._abrir_camara() is None and "No pude abrir" in s.estado
    s.ajustes.camara, equipo.brillos[2] = "", 0
    assert s._abrir_camara() is None and "negra" in s.estado
    assert all(c.liberada for c in equipo.abiertas if c.isOpened())
    equipo.lista.clear()
    assert s._abrir_camara() is None and "ninguna cámara" in s.estado


def test_ajustes_de_la_version_anterior(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "ARCHIVO_AJUSTES", tmp_path / "a.json")
    app.ARCHIVO_AJUSTES.write_text('{"velocidad": 7, "camara": 0}')
    a = app.cargar_ajustes()
    assert (a.velocidad, a.camara) == (7, "")


def test_automatica_no_toma_la_segunda(equipo):
    equipo.brillos[0] = 50
    ajustes = Ajustes(camara2="Buena")
    principal, segunda = nuevo(ajustes), nuevo(ajustes, segunda=True)
    assert principal._abrir_camara().brillo == 50 and principal.en_uso == "Virtual"
    assert segunda._abrir_camara().brillo == 90 and segunda.en_uso == "Buena"


def test_no_se_puede_repetir_la_camara(equipo):
    s = nuevo(Ajustes(camara="Buena", camara2="Buena"), segunda=True)
    assert s._abrir_camara() is None and "misma" in s.estado
