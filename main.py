import threading
import time
from jnius import autoclass
from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.utils import platform

MAC_OBD = "00:0D:18:A0:4E:35" # Pon aquí la MAC real de tu ELM327
UUID_SPP = "00001101-0000-1000-8000-00805F9B34FB"
COMANDOS = [
    "ATZ", "ATE0", "ATSP5", "ATSW 96",
    "0100", "0120", "0160",
    "0110", "010B", "0123", "0169", "016D", "0170", "0178",
]

def decodificar(resp):
    b = [
        int(x, 16)
        for x in resp.upper().split()
        if len(x) == 2 and all(c in "0123456789ABCDEF" for c in x)
    ]
    if 0x41 not in b:
        return ""
    i = b.index(0x41)
    if i + 1 >= len(b):
        return ""
    pid, d = b[i + 1], b[i + 2:]
    if pid == 0x10 and len(d) >= 2:
        return f" -> MAF: {(256 * d[0] + d[1]) / 100:.2f} g/s"
    if pid == 0x0B and len(d) >= 1:
        return f" -> MAP: {d[0]} kPa"
    if pid == 0x23 and len(d) >= 2:
        return f" -> Rail: {(256 * d[0] + d[1]) / 10:.1f} bar"
    if pid == 0x69 and len(d) >= 3:
        return f" -> EGR dem: {100 * d[1] / 255:.1f}% | real: {100 * d[2] / 255:.1f}%"
    if pid == 0x6D and len(d) >= 5:
        return f" -> Rail dem: {(256 * d[1] + d[2]) / 10:.1f} bar | real: {(256 * d[3] + d[4]) / 10:.1f} bar"
    if pid == 0x70 and len(d) >= 5:
        return f" -> Turbo dem: {0.03125 * (256 * d[1] + d[2]) / 100:.2f} bar | real: {0.03125 * (256 * d[3] + d[4]) / 100:.2f} bar"
    if pid == 0x78 and len(d) >= 3:
        return f" -> EGT: {(256 * d[1] + d[2]) / 10 - 40:.1f} °C"
    return ""

class LectorOBDApp(App):
    def build(self):
        raiz = BoxLayout(orientation="vertical", padding=12, spacing=8)
        btn = Button(text="Leer ELM327", size_hint_y=None, height=120)
        btn.bind(on_release=self.iniciar)
        self.salida_lbl = Label(text="Pulsa 'Leer ELM327'", size_hint_y=None, halign="left", valign="top")
        self.salida_lbl.bind(
            width=lambda inst, val: setattr(inst, "text_size", (val, None)),
            texture_size=lambda inst, val: setattr(inst, "height", val[1]),
        )
        scroll = ScrollView()
        scroll.add_widget(self.salida_lbl)
        raiz.add_widget(btn)
        raiz.add_widget(scroll)
        return raiz

    def agregar_linea(self, texto):
        Clock.schedule_once(lambda dt: setattr(self.salida_lbl, "text", self.salida_lbl.text + "\n" + texto))

    def iniciar(self, *_):
        self.salida_lbl.text = "Preparando conexión..."
        if platform == "android":
            from android.permissions import request_permissions, Permission
            request_permissions(
                [Permission.BLUETOOTH_CONNECT, Permission.BLUETOOTH_SCAN],
                lambda perms, grants: threading.Thread(target=self.ejecutar_obd, daemon=True).start(),
            )
        else:
            threading.Thread(target=self.ejecutar_obd, daemon=True).start()

    def ejecutar_obd(self):
        sock = entrada = salida = None
        try:
            BluetoothAdapter = autoclass("android.bluetooth.BluetoothAdapter")
            UUID = autoclass("java.util.UUID")
            adaptador = BluetoothAdapter.getDefaultAdapter()
            if adaptador is None or not adaptador.isEnabled():
                self.agregar_linea("Activa el Bluetooth antes de conectar.")
                return
            adaptador.cancelDiscovery()
            dispositivo = adaptador.getRemoteDevice(MAC_OBD)
            sock = dispositivo.createRfcommSocketToServiceRecord(UUID.fromString(UUID_SPP))
            sock.connect()
            entrada = sock.getInputStream()
            salida = sock.getOutputStream()

            for cmd in COMANDOS:
                salida.write((cmd + "\r").encode("ascii"))
                salida.flush()
                buf, t0 = bytearray(), time.time()
                while time.time() - t0 < 4.5:
                    disp = entrada.available()
                    if disp > 0:
                        fin = False
                        for _ in range(disp):
                            b = entrada.read()
                            if b == -1:
                                fin = True
                                break
                            buf.append(b)
                            if b == ord(">"):
                                fin = True
                                break
                        if fin:
                            break
                    else:
                        time.sleep(0.02)
                resp = buf.decode("ascii", "ignore").split(">")[0].replace("\r", " ").replace("\n", " ").strip()
                self.agregar_linea(f"> {cmd}\n< {resp}{decodificar(resp)}")
        except Exception as exc:
            self.agregar_linea(f"Error: {exc}")
        finally:
            for recurso in (entrada, salida, sock):
                if recurso is not None:
                    try:
                        recurso.close()
                    except Exception:
                        pass

if __name__ == "__main__":
    LectorOBDApp().run()
