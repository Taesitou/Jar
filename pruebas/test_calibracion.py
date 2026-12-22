import json

import pytest
from test_gestos import BOTONES, DT, PUNO, nombres, ver

import app
from calibracion import PASOS, Calibrador
from gestos import Ajustes, Motor

# Una mano "difícil": la pinza no llega a cerrar del todo y el puño queda flojo.
CORRIMIENTO = {"pinza_indice": 0.35, "pinza_medio": 0.35, **{"largo_" + d: 0.25 for d in PUNO}}
POSES = {"mover": {}, "abierta": {}, "pinza_indice": {"pinza": "indice"}, "pinza_medio": {"pinza": "medio"},
         "puno": {"cerrados": PUNO}, "dos_dedos": {"cerrados": ("anular", "menique")}}


def dificil(**k):
    punto, forma = ver(**k)
    return punto, {c: v + CORRIMIENTO.get(c, 0) for c, v in forma.items()}


def calibrar(mano=dificil):
    c, t, i = Calibrador("C920"), 1.0, 0
    while not c.terminado:
        nombre = PASOS[c.numero][0]
        lugar = {"cx": 0.3 + 0.4 * (i % 40) / 39, "cy": 0.3 + 0.3 * (i % 23) / 22} if nombre == "mover" else {}
        c.paso(*mano(**POSES[nombre], **lugar), t)
        t, i = t + DT, i + 1
        assert t < 120
    return c


def usar(ajustes, *poses):
    m, t, log = Motor(ajustes), 1.0, []
    for pose in poses:
        for _ in range(10):
            t += DT
            log += m.procesar(*dificil(**pose), t)
    return log


def test_reconoce_una_mano_que_de_fabrica_no_anda():
    pinza = [{}, {"pinza": "indice"}, {}, {"pinza": "medio"}, {}]
    assert not nombres(usar(Ajustes(), *pinza), *BOTONES)
    c = calibrar()
    assert not c.fallas and "lista" in c.resumen
    a = Ajustes(calibracion=c.resultado)
    assert nombres(usar(a, *pinza), *BOTONES) == ["bajar", "soltar", "derecho"]
    puno = [{}, {"cerrados": PUNO}, {"cerrados": PUNO, "cx": 0.7}, {"cx": 0.7}]
    assert nombres(usar(a, *puno), *BOTONES) == ["bajar", "soltar"]


def test_la_zona_es_la_que_recorrio_y_solo_con_esa_camara():
    a = Ajustes(calibracion=calibrar().resultado)
    assert a.zona == Ajustes().zona
    a.camara_activa = "C920"
    assert a.zona == pytest.approx((0.32, 0.315, 0.68, 0.585), abs=0.02)
    chica = a.zona[2] - a.zona[0]
    a.velocidad = 8
    assert a.zona[2] - a.zona[0] < chica


def test_un_gesto_que_no_se_distingue_queda_de_fabrica():
    c = calibrar(lambda **k: dificil(**({} if k.get("pinza") == "medio" else k)))
    assert c.fallas == ["el clic derecho"] and "medio" not in c.resultado["pinza"]
    assert Ajustes(calibracion=c.resultado).limites()["cierra"]["medio"] == Ajustes().pinza_cierra


def test_sin_mano_espera():
    c = Calibrador()
    for i in range(300):
        c.paso(None, None, i * DT)
    assert c.numero == 0 and "No veo" in c.texto


def test_se_guarda_y_una_danada_se_descarta(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "ARCHIVO_AJUSTES", tmp_path / "a.json")
    r = calibrar().resultado
    app.ARCHIVO_AJUSTES.write_text(json.dumps({"velocidad": 7, "iman": 3, "calibracion": r}))
    a = app.cargar_ajustes()
    assert a.calibracion == r and a.iman == 3 and a.camara_activa == ""
    for mala in ({"largo": {"indice": [1, 2]}}, {"pinza": {"indice": 3}}, [1], "x"):
        app.ARCHIVO_AJUSTES.write_text(json.dumps({"velocidad": 7, "calibracion": mala}))
        a = app.cargar_ajustes()
        assert a.calibracion == {} and a.velocidad == 7
