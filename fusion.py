"""Combina lo que ven dos cámaras en una sola mano.

La posición del cursor sale de una sola cámara por vez: cada una ve la mano desde otro ángulo
y promediar posiciones haría temblar el cursor. La forma de la mano (dedos juntos, puño) no
depende del ángulo, así que esas medidas sí se promedian.
"""
import math
from typing import Any, NamedTuple, Optional

from gestos import combinar_proporciones

VIGENCIA_PRINCIPAL = 0.30   # s: después de esto un cuadro ya no cuenta
VIGENCIA_SEGUNDA = 0.15
APRENDER = 0.05             # qué tan rápido se aprende la diferencia entre las dos imágenes
TIEMPO_AJUSTE = 0.25        # s en que se disimula el cambio de una cámara a la otra


class Observacion(NamedTuple):
    """Lo que vio una cámara en un cuadro. Sin mano, punto y proporciones son None."""
    t: float
    punto: Optional[tuple] = None         # nudillos, de 0 a 1 en la imagen espejada
    proporciones: Optional[dict] = None
    lado: str = ""                        # "Left" o "Right"
    puntos: Optional[list] = None         # los 21, para dibujar
    rgb: Any = None
    negra: bool = False


class Fusion:
    def __init__(self):
        self.diferencia = None      # principal menos segunda, cuando las dos ven la mano
        self.reiniciar()

    def reiniciar(self):
        self.manda = None           # cámara que da la posición: 1, 2 o None
        self.combinadas = False
        self.ultimo = None
        self.resto = (0.0, 0.0)
        self.t = None

    def combinar(self, a, b, t):
        """Devuelve (punto, proporciones) en coordenadas de la cámara principal, o (None, None)."""
        ve_a = a is not None and a.punto is not None and t - a.t < VIGENCIA_PRINCIPAL
        ve_b = b is not None and b.punto is not None and t - b.t < VIGENCIA_SEGUNDA
        self.combinadas = ve_a and ve_b and a.lado == b.lado
        if ve_a and ve_b and not self.combinadas:
            ve_b = False            # una ve la mano derecha y la otra la izquierda
        if self.combinadas:
            d = (a.punto[0] - b.punto[0], a.punto[1] - b.punto[1])
            v = self.diferencia
            self.diferencia = d if v is None else (v[0] + APRENDER * (d[0] - v[0]),
                                                   v[1] + APRENDER * (d[1] - v[1]))
        if not ve_a and not ve_b:
            self.manda = None
            return None, None

        manda = 1 if ve_a else 2
        if manda == 1:
            punto = a.punto
        else:
            d = self.diferencia or (0.0, 0.0)
            punto = (b.punto[0] + d[0], b.punto[1] + d[1])
        if self.manda not in (None, manda):
            # Cambió la cámara: se sigue desde donde estaba y la diferencia se va de a poco.
            self.resto = (self.ultimo[0] - punto[0], self.ultimo[1] - punto[1])
        elif self.manda is None:
            self.resto = (0.0, 0.0)
        else:
            k = math.exp(-(t - self.t) / TIEMPO_AJUSTE)
            self.resto = (self.resto[0] * k, self.resto[1] * k)
        self.manda, self.t = manda, t
        self.ultimo = (punto[0] + self.resto[0], punto[1] + self.resto[1])
        if self.combinadas:
            return self.ultimo, combinar_proporciones(a.proporciones, b.proporciones)
        return self.ultimo, (a if ve_a else b).proporciones
