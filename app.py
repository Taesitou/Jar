"""Control por mano: mueve el mouse de Windows con la cámara."""
import argparse
import json
import os
import sys
import threading
import time
import tkinter as tk
from dataclasses import asdict
from pathlib import Path
from tkinter import messagebox, ttk

from lector import Lector   # primero: prepara OpenCV antes de que se importe
import cv2
import numpy as np
from PIL import Image, ImageTk

from calibracion import Calibrador
from cursor import Cursor
from fusion import Fusion
from gestos import Ajustes, Motor
from iman import Iman
from mouse import VK_F8, VK_F9, activar_dpi, crear_mouse, ya_esta_abierta

AUTOMATICA, NINGUNA = "Automática", "Ninguna"
REFRESCO_VISTA = 0.05      # s entre dibujos de la ventana: más seguido solo gasta procesador
SIN_CUADROS = 0.5          # s sin imagen de la principal para seguir solo con la segunda
CARPETA = Path(__file__).resolve().parent
ARCHIVO_AJUSTES = CARPETA / "ajustes.json"
PAUSA_MOUSE_FISICO = 1.0   # s que la mano cede el control si se mueve el mouse de verdad
HUESOS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
          (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
          (18, 19), (19, 20), (0, 17)]


def cargar_ajustes():
    a = Ajustes()
    try:
        datos = json.loads(ARCHIVO_AJUSTES.read_text(encoding="utf-8"))
        for campo, (minimo, maximo) in {"velocidad": (1, 10), "suavizado": (1, 10),
                                        "sensibilidad": (1, 10), "iman": (0, 10)}.items():
            setattr(a, campo, min(maximo, max(minimo, int(datos.get(campo, getattr(a, campo))))))
        for campo in ("camara", "camara2"):
            if isinstance(datos.get(campo), str):
                setattr(a, campo, datos[campo])
        a.calibracion = dict(datos.get("calibracion") or {})
        a.camara_activa = a.calibracion.get("camara", "")
        a.limites(), a.zona         # si está dañada, falla acá y se descarta
        a.camara_activa = ""
        return a
    except (OSError, ValueError, TypeError, AttributeError, LookupError):
        a.calibracion = {}
    return a


class Seguidor(threading.Thread):
    """Junta lo que ven las cámaras y mueve el mouse."""

    def __init__(self, ajustes, video=None, video2=None):
        super().__init__(daemon=True)
        self.ajustes = ajustes
        self.aviso = threading.Condition()
        self.principal = Lector(ajustes, self.aviso, video=video)
        self.segunda = Lector(ajustes, self.aviso, segunda=True, video=video2)
        self.lectores = (self.principal, self.segunda)
        self.mouse = crear_mouse()
        self.iman = Iman(ajustes, self.mouse.pantalla)
        self.cursor = Cursor(self.mouse, self.iman)
        self.calibrador, self.mensaje = None, ""
        self.dibujado = 0.0
        self.motor, self.fusion = Motor(ajustes), Fusion()
        self.activo = False
        self.terminar = threading.Event()
        self.pedir_salida = False
        self.cuadro = None
        self.estado = self.principal.estado
        self._error = None
        self.cede_hasta, self.estaba_activo = 0.0, False

    @property
    def error(self):
        return self._error or self.principal.error or self.segunda.error

    def _ejecutar(self, acciones):
        for nombre, *datos in acciones:
            getattr(self.cursor, nombre)(*datos)
        if not any(a[0] == "mover" for a in acciones):
            self.cursor.detener()

    def _teclas(self):
        if self.mouse.tecla_recien_apretada(VK_F8):
            self.activo = not self.activo and not self.calibrador
        if self.mouse.tecla_recien_apretada(VK_F9):
            self.pedir_salida = True

    def run(self):
        for lector in self.lectores:
            lector.start()
        self.cursor.start()
        self.iman.start()
        a = b = None
        try:
            while not self.terminar.is_set():
                with self.aviso:
                    self.aviso.wait_for(
                        lambda: self.principal.obs is not a or self.segunda.obs is not b, timeout=0.05)
                    antes_a, antes_b = a, b
                    a, b = self.principal.obs, self.segunda.obs
                self._teclas()
                ahora = time.perf_counter()
                principal_muda = a is None or ahora - a.t > SIN_CUADROS
                # La principal marca el ritmo; la segunda, solo si la principal no da imagen.
                if a is not antes_a or principal_muda and (b is not antes_b or b is None or ahora - b.t > SIN_CUADROS):
                    self._paso(a, b, ahora)
        except Exception as e:  # se muestra en la ventana: no hay consola a la vista
            self._error = f"{type(e).__name__}: {e}"
        finally:
            self._ejecutar(self.motor.soltar_todo())
            self.cursor.terminar.set()
            self.iman.terminar.set()
            for lector in self.lectores:
                lector.terminar.set()
                lector.recargar.set()

    def _paso(self, a, b, ahora):
        activo = self.activo and not self.calibrador
        self.ajustes.camara_activa = self.principal.en_uso
        if activo and not self.estaba_activo:
            self.motor.soltar_todo()
            self.cursor.olvidar()
            self.cede_hasta = 0.0
        if self.estaba_activo and not activo:
            self._ejecutar(self.motor.soltar_todo())
            self.cursor.olvidar()
        self.estaba_activo = activo

        punto, forma = self.fusion.combinar(a, b, ahora)
        if activo and self.cursor.lo_movio_la_persona():
            self._ejecutar(self.motor.soltar_todo())
            self.cursor.olvidar()
            self.cede_hasta = ahora + PAUSA_MOUSE_FISICO
        if activo and ahora < self.cede_hasta:
            self.estado = "Estás usando el mouse: la mano espera"
        elif self.calibrador:
            self._calibrar(punto, forma, ahora)
        else:
            acciones = self.motor.procesar(punto, forma, ahora)
            if activo:
                self._ejecutar(acciones)
            self.estado = self.motor.estado
            if punto is None:
                if self.principal.estado:
                    self.estado = self.principal.estado
                elif a is not None and a.negra:
                    self.estado = "La imagen sale negra: ¿la cámara está tapada?"
        if ahora - self.dibujado >= REFRESCO_VISTA:
            self.dibujado = ahora
            self.cuadro = self._dibujar(a, b, activo)

    def calibrar(self):
        """Empieza la calibración o, si ya estaba en marcha, la cancela."""
        self.activo = False
        self.mensaje = "Calibración cancelada: quedó todo como estaba." if self.calibrador else ""
        self.calibrador = None if self.calibrador else Calibrador(self.principal.en_uso)

    def _calibrar(self, punto, forma, ahora):
        c = self.calibrador
        c.paso(punto, forma, ahora)
        self.estado = c.texto
        if c.terminado:
            self.ajustes.calibracion = c.resultado
            if "zona" in c.resultado:
                self.ajustes.velocidad = 5      # el recorrido medido equivale a toda la pantalla
            self.mensaje, self.calibrador = c.resumen, None

    def _dibujar(self, a, b, activo):
        if self.segunda.apagado:
            return None if a is None else self._dibujar_una(a, activo, True, 480, 360)
        vistas = [np.full((270, 360, 3), 25, np.uint8) if o is None
                  else self._dibujar_una(o, activo, i == 0, 480, 270) for i, o in enumerate((a, b))]
        for i, (vista, titulo) in enumerate(zip(vistas, ("Principal", "Segunda"))):
            usada = self.fusion.manda == i + 1 or self.fusion.combinadas
            cv2.putText(vista, titulo, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (60, 220, 120) if usada else (170, 170, 170), 2, cv2.LINE_AA)
        return np.hstack(vistas)

    def _dibujar_una(self, obs, activo, con_zona, ancho_max, alto_max):
        alto, ancho = obs.rgb.shape[:2]
        k = min(ancho_max / ancho, alto_max / alto)
        ancho, alto = round(ancho * k), round(alto * k)
        rgb = cv2.resize(obs.rgb, (ancho, alto), interpolation=cv2.INTER_AREA)
        color = (60, 220, 120) if activo else (170, 170, 170)
        if con_zona:
            x0, y0, x1, y1 = self.ajustes.zona
            cv2.rectangle(rgb, (int(x0 * ancho), int(y0 * alto)), (int(x1 * ancho), int(y1 * alto)), color, 1)
        if obs.puntos:
            p = [(int(x * ancho), int(y * alto)) for x, y in obs.puntos]
            for i, j in HUESOS:
                cv2.line(rgb, p[i], p[j], color, 2, cv2.LINE_AA)
            for i in (4, 8, 12):
                cv2.circle(rgb, p[i], 5, (255, 170, 40), -1, cv2.LINE_AA)
            centro = (int(obs.punto[0] * ancho), int(obs.punto[1] * alto))
            cv2.circle(rgb, centro, 6, (255, 255, 255), 2, cv2.LINE_AA)
        return rgb


class Ventana:
    AYUDA = ("Mano abierta: mover el cursor\n"
             "Juntar pulgar e índice: clic (dos veces: doble clic)\n"
             "Cerrar el puño y moverlo: arrastrar (abrir la mano suelta)\n"
             "Juntar pulgar y medio: clic derecho\n"
             "Índice y medio arriba, los otros cerrados: subir o bajar la página")

    def __init__(self, raiz, seguidor):
        self.raiz, self.s, self.foto, self.mostrado = raiz, seguidor, None, None
        raiz.title("Control por mano")
        raiz.resizable(False, False)
        raiz.attributes("-topmost", True)
        raiz.geometry("+80+40")     # arriba: con los textos de la calibración no entra más abajo
        raiz.protocol("WM_DELETE_WINDOW", self.salir)
        marco = ttk.Frame(raiz, padding=12)
        marco.grid()
        self.negro = ImageTk.PhotoImage(Image.new("RGB", (480, 360), (25, 25, 25)))
        self.vista = ttk.Label(marco, image=self.negro)
        self.vista.grid(row=0, column=0, columnspan=3)
        self.texto = ttk.Label(marco, font=("Segoe UI", 12, "bold"), wraplength=470)
        self.texto.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 4))
        self.boton = tk.Button(marco, font=("Segoe UI", 12, "bold"), fg="white", relief="flat",
                               command=self.alternar, pady=6)
        self.boton.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        self.barras = {}
        self._deslizador(marco, 3, "Velocidad", "velocidad")
        self._deslizador(marco, 4, "Suavizado", "suavizado")
        self._deslizador(marco, 5, "Sensibilidad del clic", "sensibilidad")
        self._deslizador(marco, 6, "Imán (0 = apagado)", "iman", 0)
        self.listas = {"camara": self._lista(marco, 7, "Cámara principal", "camara"),
                       "camara2": self._lista(marco, 8, "Segunda cámara", "camara2")}
        self.nombres = {"camara": [], "camara2": []}
        botones = ttk.Frame(marco)
        botones.grid(row=9, column=1, columnspan=2, sticky="w")
        ttk.Button(botones, text="Buscar cámaras", command=self.buscar).grid(row=0, column=0)
        self.boton_calibrar = ttk.Button(botones, command=self.s.calibrar)
        self.boton_calibrar.grid(row=1, column=0, sticky="ew", pady=4)
        self.boton_borrar = ttk.Button(botones, text="Borrar calibración", command=self.borrar_calibracion)
        if sys.platform == "win32":
            ttk.Button(botones, text="Permisos de cámara",
                       command=lambda: os.startfile("ms-settings:privacy-webcam")).grid(row=0, column=1, padx=6)
        self.texto2 = ttk.Label(marco, wraplength=470)
        self.texto2.grid(row=10, column=0, columnspan=3, sticky="w")
        ttk.Label(marco, text=self.AYUDA, justify="left").grid(row=11, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.actualizar()

    def _deslizador(self, marco, fila, titulo, campo, minimo=1):
        ttk.Label(marco, text=titulo).grid(row=fila, column=0, sticky="w")
        numero = ttk.Label(marco, text=str(getattr(self.s.ajustes, campo)), width=3)
        numero.grid(row=fila, column=2)

        def cambio(v):
            v = round(float(v))
            setattr(self.s.ajustes, campo, v)
            numero.config(text=str(v))

        barra = ttk.Scale(marco, from_=minimo, to=10, length=280, value=getattr(self.s.ajustes, campo), command=cambio)
        barra.grid(row=fila, column=1, sticky="ew", pady=2)
        self.barras[campo] = barra

    def borrar_calibracion(self):
        self.s.ajustes.calibracion = {}
        self.s.mensaje = "Volví a los valores de fábrica."

    def alternar(self):
        self.s.activo = not self.s.activo and not self.s.calibrador

    def _lista(self, marco, fila, titulo, campo):
        ttk.Label(marco, text=titulo).grid(row=fila, column=0, sticky="w")
        lista = ttk.Combobox(marco, state="readonly", width=38)
        lista.grid(row=fila, column=1, columnspan=2, sticky="ew", pady=4)
        lista.bind("<<ComboboxSelected>>", lambda _e: self.elegir_camara(campo))
        return lista

    def buscar(self):
        for lector in self.s.lectores:
            lector.recargar.set()

    def elegir_camara(self, campo):
        lista = self.listas[campo]
        i = lista.current()
        nombre = "" if i <= 0 else self.nombres[campo][i - 1]
        lista.selection_clear()
        if nombre == getattr(self.s.ajustes, campo):
            return
        setattr(self.s.ajustes, campo, nombre)
        principal, segunda = self.s.lectores
        if campo == "camara":
            principal.recargar.set()
        else:
            segunda.recargar.set()
            if nombre and principal.en_uso == nombre:
                principal.recargar.set()    # estaba en automática con esa misma cámara: que busque otra

    def _actualizar_listas(self):
        ajustes, principal = self.s.ajustes, self.s.principal
        for campo, otro in (("camara", "camara2"), ("camara2", "camara")):
            elegida = getattr(ajustes, campo)
            nombres = [n for n in principal.camaras if n != getattr(ajustes, otro) or n == elegida]
            if elegida and elegida not in nombres:
                nombres.append(elegida)
            vacia = AUTOMATICA if campo == "camara" else NINGUNA
            if campo == "camara" and principal.en_uso and not elegida:
                vacia = f"{AUTOMATICA} ({principal.en_uso})"
            valores, lista = (vacia, *nombres), self.listas[campo]
            self.nombres[campo] = nombres
            if valores != lista["values"]:
                lista["values"] = valores
            actual = nombres.index(elegida) + 1 if elegida else 0
            if lista.get() != valores[actual]:
                lista.current(actual)

    def actualizar(self):
        if self.s.error:
            messagebox.showerror("Control por mano", "La app se detuvo por un error:\n\n" + self.s.error)
            return self.salir()
        if self.s.pedir_salida:
            return self.salir()
        self._actualizar_listas()
        cuadro = self.s.cuadro
        if cuadro is None:
            self.vista.config(image=self.negro)
        elif cuadro is not self.mostrado:
            self.foto = ImageTk.PhotoImage(Image.fromarray(cuadro))
            self.vista.config(image=self.foto)
        self.mostrado = cuadro
        fps = " y ".join(f"{x.fps:.0f}" for x in self.s.lectores if x.obs is not None)
        fps = f"   ({fps} cuadros/s)" if fps else ""
        self.texto.config(text=self.s.estado + fps)
        segunda = self.s.segunda.estado
        avisos = [f"Segunda cámara: {segunda}" if segunda else "", self.s.iman.error, self.s.mensaje]
        self.texto2.config(text="\n".join(x for x in avisos if x))
        self.boton_calibrar.config(text="Cancelar calibración" if self.s.calibrador else "Calibrar mi mano")
        if self.s.ajustes.calibracion and not self.s.calibrador:
            self.boton_borrar.grid(row=1, column=1, padx=6, sticky="ew")
        else:
            self.boton_borrar.grid_remove()
        velocidad = self.s.ajustes.velocidad
        if round(self.barras["velocidad"].get()) != velocidad:
            self.barras["velocidad"].set(velocidad)     # la cambió la calibración
        if self.s.activo:
            self.boton.config(text="ACTIVO: la mano mueve el mouse  (F8 pausa)", bg="#1b8a4b", activebackground="#1b8a4b")
        else:
            self.boton.config(text="EN PAUSA: apretá acá o F8 para activar", bg="#666666", activebackground="#666666")
        self.raiz.after(30, self.actualizar)

    def salir(self):
        self.s.activo = False
        self.s.terminar.set()
        for hilo in (self.s, *self.s.lectores):
            if hilo.is_alive():
                hilo.join(timeout=3)
        try:
            ARCHIVO_AJUSTES.write_text(json.dumps(asdict(self.s.ajustes), indent=2), encoding="utf-8")
        except OSError:
            pass
        self.raiz.destroy()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--video", help="usar un archivo de video en vez de la cámara (para pruebas)")
    p.add_argument("--video2", help="lo mismo para la segunda cámara")
    args = p.parse_args()
    activar_dpi()
    if ya_esta_abierta():
        return
    seguidor = Seguidor(cargar_ajustes(), args.video, args.video2)
    raiz = tk.Tk()
    Ventana(raiz, seguidor)
    seguidor.start()
    raiz.mainloop()


if __name__ == "__main__":
    main()
