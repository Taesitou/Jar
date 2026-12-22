"""Calibración personal: mide la mano de la persona haciendo cada gesto y saca sus límites."""
import math
import statistics

from gestos import DEDOS

PREPARAR = 2.5         # s para acomodar la mano antes de medir cada paso
MINIMO_MUESTRAS = 15
SEPARACION_MINIMA = 0.08
ZONA_MINIMA = 0.20     # recorridos más chicos que esto no sirven para fijar la zona

PASOS = [
    ("mover", "Con la mano abierta, recorré cómodo todo el espacio que quieras usar: "
              "arriba, abajo y a los costados", 8.0),
    ("abierta", "Dejá la mano abierta y relajada, como cuando movés el cursor", 3.0),
    ("pinza_indice", "Juntá el pulgar y el índice, como para hacer clic", 3.0),
    ("pinza_medio", "Juntá el pulgar y el medio, como para el clic derecho", 3.0),
    ("puno", "Cerrá el puño, como para arrastrar", 3.0),
    ("dos_dedos", "Índice y medio arriba, los otros cerrados", 3.0),
    ("pinza_indice", "Otra vez: juntá el pulgar y el índice", 2.0),
    ("pinza_medio", "Otra vez: juntá el pulgar y el medio", 2.0),
    ("puno", "Última: cerrá el puño", 2.0),
]


def _percentil(valores, p):
    return statistics.quantiles(valores, n=20, method="inclusive")[round(p / 5) - 1]


def _separar(bajos, altos):
    """[tope de los bajos, piso de los altos], o None si se mezclan."""
    if min(len(bajos), len(altos)) < MINIMO_MUESTRAS:
        return None
    a, b = _percentil(bajos, 90), _percentil(altos, 10)
    return [round(a, 4), round(b, 4)] if b - a >= SEPARACION_MINIMA else None


class Calibrador:
    """Recibe la mano cuadro por cuadro. Al terminar, resultado tiene los límites."""

    def __init__(self, camara=""):
        self.camara = camara
        self.numero, self.reloj, self.ultima = 0, 0.0, None
        self.formas = {nombre: [] for nombre, _, _ in PASOS}
        self.puntos = []
        self.resultado = None
        self.fallas = []

    @property
    def terminado(self):
        return self.numero >= len(PASOS)

    @property
    def texto(self):
        if self.terminado:
            return "Calibración lista"
        _, consigna, dura = PASOS[self.numero]
        titulo = f"Calibración {self.numero + 1} de {len(PASOS)}. {consigna}."
        if self.ultima is None:
            return titulo + " No veo tu mano."
        if self.reloj < PREPARAR:
            return f"{titulo} Empiezo en {math.ceil(PREPARAR - self.reloj)}…"
        return f"{titulo} Midiendo, seguí así: {math.ceil(dura - (self.reloj - PREPARAR))}…"

    def paso(self, punto, forma, t):
        if self.terminado:
            return
        if punto is None:          # sin mano el reloj no corre
            self.ultima = None
            return
        if self.ultima is not None:
            self.reloj += min(t - self.ultima, 0.2)
        self.ultima = t
        nombre, _, dura = PASOS[self.numero]
        if self.reloj < PREPARAR:
            return
        if self.reloj < PREPARAR + dura:
            self.formas[nombre].append(forma)
            if nombre == "mover":
                self.puntos.append(punto)
            return
        self.numero, self.reloj = self.numero + 1, 0.0
        if self.terminado:
            self._calcular()

    def _calcular(self):
        f = self.formas
        valores = lambda paso, clave: [x[clave] for x in f[paso]]
        abierta = lambda clave: valores("abierta", clave) + valores("mover", clave)
        r = {"camara": self.camara, "pinza": {}, "largo": {}, "estirado": {}}
        for dedo, gesto in (("indice", "el clic"), ("medio", "el clic derecho")):
            limite = _separar(valores("pinza_" + dedo, "pinza_" + dedo), abierta("pinza_" + dedo))
            if limite:
                r["pinza"][dedo] = limite
            else:
                self.fallas.append(gesto)
        for dedo in DEDOS:
            r["largo"][dedo] = _separar(valores("puno", "largo_" + dedo), abierta("largo_" + dedo))
            clave = "estirado_" + dedo
            if dedo in ("indice", "medio"):
                r["estirado"][dedo] = _separar(valores("puno", clave), valores("dos_dedos", clave))
            else:
                r["estirado"][dedo] = _separar(valores("dos_dedos", clave), abierta(clave))
        for grupo, gesto in (("largo", "el puño"), ("estirado", "los dos dedos")):
            # Un gesto usa los cuatro dedos: si uno no se distingue, quedan los límites de fábrica.
            if None in r[grupo].values():
                r[grupo] = {}
                self.fallas.append(gesto)
        if len(self.puntos) >= MINIMO_MUESTRAS:
            xs, ys = zip(*self.puntos)
            zona = [_percentil(xs, 5), _percentil(ys, 5), _percentil(xs, 95), _percentil(ys, 95)]
            if min(zona[2] - zona[0], zona[3] - zona[1]) >= ZONA_MINIMA:
                r["zona"] = [round(v, 4) for v in zona]
        if "zona" not in r:
            self.fallas.append("el espacio")
        self.resultado = r

    @property
    def resumen(self):
        if not self.fallas:
            return "Calibración lista: la app ya usa las medidas de tu mano."
        return ("Calibración lista, pero no distinguí bien " + ", ".join(self.fallas) +
                ". Ahí sigo con los valores de fábrica; con más luz podés repetirla.")
