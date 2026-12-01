# Ubicación: tests/test_avance.py
# Pruebas del guardado del avance mientras se transcribe (src/avance.py).
from pathlib import Path

from src import avance
from src.avance import GuardadoParcial, ruta_parcial


def seg(start, end, text):
    return {"start": start, "end": end, "text": text}


class Reloj:
    def __init__(self):
        self.ahora = 0.0

    def __call__(self):
        return self.ahora


def test_ruta_parcial():
    assert ruta_parcial(Path("/x/reunion.blocks.txt")) == Path("/x/reunion.parcial.txt")
    assert ruta_parcial(Path("/x/2026-12-01 Comité (2).blocks.txt")) == Path("/x/2026-12-01 Comité (2).parcial.txt")
    assert ruta_parcial(Path("/x/otra.txt")) == Path("/x/otra.parcial.txt")
    # No termina como una transcripción final: las listas y el Grabador no lo confunden
    assert not ruta_parcial(Path("/x/reunion.blocks.txt")).name.endswith(".blocks.txt")


def test_no_escribe_hasta_que_pasa_el_intervalo(tmp_path):
    reloj = Reloj()
    parcial = GuardadoParcial(tmp_path / "a.parcial.txt", cada=60, reloj=reloj)

    parcial.recibir([seg(0, 5, "Hola.")])
    reloj.ahora = 59
    parcial.recibir([seg(5, 9, "Seguimos.")])
    assert not parcial.ruta.exists()

    reloj.ahora = 61
    parcial.recibir([seg(9, 12, "Vamos bien.")])
    texto = parcial.ruta.read_text(encoding="utf-8")
    assert texto.startswith("(Transcripción sin terminar: llega hasta 00:00:12.")
    assert texto.endswith("[00:00:00] Hola. Seguimos. Vamos bien.")

    # Y el reloj vuelve a contar desde ese guardado
    reloj.ahora = 100
    parcial.recibir([seg(12, 15, "Otra frase.")])
    assert "Otra frase." not in parcial.ruta.read_text(encoding="utf-8")
    reloj.ahora = 122
    parcial.recibir([seg(15, 18, "Y otra.")])
    assert parcial.ruta.read_text(encoding="utf-8").endswith("Otra frase. Y otra.")


def test_si_el_motor_repite_un_tramo_lo_nuevo_reemplaza_a_lo_anterior(tmp_path):
    parcial = GuardadoParcial(tmp_path / "a.parcial.txt")
    parcial.recibir([seg(0, 10, "Uno."), seg(10, 20, "Dos mal.")])
    parcial.recibir([seg(10, 18, "Dos."), seg(18, 25, "Tres.")])
    assert [s["text"] for s in parcial.segmentos] == ["Uno.", "Dos.", "Tres."]
    assert parcial.hasta() == 25


def test_limpia_los_bucles_como_la_transcripcion_final(tmp_path):
    parcial = GuardadoParcial(tmp_path / "a.parcial.txt")
    parcial.recibir([seg(i, i + 1, "Gracias.") for i in range(8)] + [seg(8, 70, "Sigamos con el tema.")])
    assert parcial.dejar_lo_que_hay() == parcial.ruta
    assert parcial.ruta.read_text(encoding="utf-8").count("Gracias.") == 1


def test_dejar_lo_que_hay_exige_un_minimo_de_audio(tmp_path):
    parcial = GuardadoParcial(tmp_path / "a.parcial.txt")
    parcial.recibir([seg(0, 30, "Poco.")])
    assert parcial.dejar_lo_que_hay() is None
    assert not parcial.ruta.exists()


def test_nunca_lanza_si_no_se_puede_escribir(tmp_path):
    reloj = Reloj()
    parcial = GuardadoParcial(tmp_path / "no-existe" / "a.parcial.txt", cada=1, reloj=reloj)
    reloj.ahora = 5
    parcial.recibir([seg(0, 90, "Hola.")])          # intenta guardar y falla en silencio
    assert parcial.activo is False
    reloj.ahora = 50
    parcial.recibir([seg(90, 180, "Sigue.")])        # ya no lo intenta más
    assert parcial.dejar_lo_que_hay() is None
    parcial.borrar()                                  # borrar algo que no existe tampoco falla


def test_recibir_tolera_datos_raros(tmp_path):
    parcial = GuardadoParcial(tmp_path / "a.parcial.txt")
    parcial.recibir(None)
    parcial.recibir([])
    parcial.recibir([{"sin": "tiempos"}])
    assert parcial.segmentos == []


def test_los_segmentos_vacios_no_generan_un_archivo(tmp_path):
    parcial = GuardadoParcial(tmp_path / "a.parcial.txt")
    parcial.recibir([seg(0, 120, "  ")])
    assert parcial.dejar_lo_que_hay() is None
    assert avance.SUFIJO_PARCIAL == ".parcial.txt"
