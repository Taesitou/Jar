"""Mouse del sistema en Windows (SendInput). En otros sistemas, uno simulado para pruebas."""
import ctypes
import sys

MOVER, IZQ_BAJA, IZQ_SUBE = 0x0001, 0x0002, 0x0004
DER_BAJA, DER_SUBE, RUEDA, ABSOLUTO = 0x0008, 0x0010, 0x0800, 0x8000
VK_F8, VK_F9 = 0x77, 0x78


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("mouseData", ctypes.c_uint32),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("mi", _MOUSEINPUT)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32)]


class MouseWindows:
    def __init__(self):
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.u.SendInput.argtypes = [ctypes.c_uint32, ctypes.POINTER(_INPUT), ctypes.c_int]
        self.u.SendInput.restype = ctypes.c_uint32
        self.u.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
        self.u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.u.GetAsyncKeyState.restype = ctypes.c_short
        self.ultimo = None
        self.teclas = {}

    def _enviar(self, banderas, dx=0, dy=0, dato=0):
        if banderas & (IZQ_BAJA | IZQ_SUBE | DER_BAJA | DER_SUBE) and self.u.GetSystemMetrics(23):
            # Botones invertidos en Windows (zurdos): se cambian para que la pinza siga siendo clic.
            banderas = {IZQ_BAJA: DER_BAJA, IZQ_SUBE: DER_SUBE,
                        DER_BAJA: IZQ_BAJA, DER_SUBE: IZQ_SUBE}[banderas]
        e = _INPUT(0, _MOUSEINPUT(dx, dy, dato & 0xFFFFFFFF, banderas, 0, 0))
        self.u.SendInput(1, ctypes.byref(e), ctypes.sizeof(_INPUT))

    def mover(self, x, y):
        ancho, alto = self.pantalla()
        self.ultimo = (round(x * (ancho - 1)), round(y * (alto - 1)))
        self._enviar(MOVER | ABSOLUTO, round(x * 65535), round(y * 65535))

    def bajar(self):
        self._enviar(IZQ_BAJA)

    def soltar(self):
        self._enviar(IZQ_SUBE)

    def derecho(self):
        self._enviar(DER_BAJA)
        self._enviar(DER_SUBE)

    def scroll(self, pasos):
        self._enviar(RUEDA, dato=pasos * 120)

    def pantalla(self):
        return self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def desvio(self):
        """Píxeles entre donde está el cursor y donde lo dejamos."""
        p = _POINT()
        if self.ultimo is None or not self.u.GetCursorPos(ctypes.byref(p)):
            return 0, 0
        return p.x - self.ultimo[0], p.y - self.ultimo[1]

    def tecla_recien_apretada(self, vk):
        abajo = bool(self.u.GetAsyncKeyState(vk) & 0x8000)
        antes, self.teclas[vk] = self.teclas.get(vk, False), abajo
        return abajo and not antes


class MouseSimulado:
    def __init__(self):
        self.acciones = []

    def __getattr__(self, nombre):
        if nombre not in ("mover", "bajar", "soltar", "derecho", "scroll"):
            raise AttributeError(nombre)
        return lambda *a: self.acciones.append((nombre, *a))

    def pantalla(self):
        return 1920, 1080

    def desvio(self):
        return 0, 0

    def tecla_recien_apretada(self, vk):
        return False


def activar_dpi():
    """Coordenadas en píxeles reales aunque Windows tenga la pantalla escalada (125 %, 150 %)."""
    if sys.platform == "win32":
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except OSError:
            ctypes.WinDLL("user32").SetProcessDPIAware()


def ya_esta_abierta():
    """True si hay otra copia de la app; en ese caso la trae al frente."""
    if sys.platform != "win32":
        return False
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    # El identificador no se cierra: Windows lo libera cuando termina la app.
    k.CreateMutexW(None, False, "Local\\ControlPorMano")
    if ctypes.get_last_error() != 183:     # ERROR_ALREADY_EXISTS
        return False
    u = ctypes.WinDLL("user32")
    u.FindWindowW.restype = ctypes.c_void_p
    ventana = u.FindWindowW("TkTopLevel", "Control por mano")
    if ventana:
        ventana = ctypes.c_void_p(ventana)
        u.ShowWindow(ventana, 9)
        u.SetForegroundWindow(ventana)
    return True


def crear_mouse():
    return MouseWindows() if sys.platform == "win32" else MouseSimulado()
