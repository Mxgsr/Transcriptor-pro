# Ubicación: src/avance.py
# Guarda el avance mientras Whisper transcribe. Antes nada llegaba al disco hasta que Whisper terminaba:
# si el computador se apagaba, se llenaba la memoria o se cancelaba en el minuto 50 de una reunión de una
# hora, se perdía todo. Ahora, más o menos una vez por minuto, lo transcrito hasta ese momento se escribe
# en "<nombre>.parcial.txt" junto a donde quedará la transcripción. Al terminar bien, ese archivo se borra.
# Nunca interrumpe la transcripción: si no se puede escribir, simplemente no hay avance guardado.
import logging
import time
from pathlib import Path
from typing import Optional

from src.repeticiones import limpiar_parrafos, limpiar_segmentos
from utils.formatters import format_timestamp_hhmmss, guardar_txt_con_timestamps

logger = logging.getLogger(__name__)

# Cada cuántos segundos de reloj se escribe el avance (más seguido solo gastaría disco)
SEGUNDOS_ENTRE_GUARDADOS = 60.0
# Al fallar o cancelar, el avance solo se deja si hay al menos este audio transcrito: menos no vale un archivo
SEGUNDOS_MINIMOS_DE_AUDIO = 60.0

SUFIJO_FINAL = ".blocks.txt"
SUFIJO_PARCIAL = ".parcial.txt"


def ruta_parcial(txt_path: Path) -> Path:
    """reunion.blocks.txt -> reunion.parcial.txt (no termina en .blocks.txt: nadie lo confunde con la final)."""
    txt_path = Path(txt_path)
    nombre = txt_path.name
    base = nombre[:-len(SUFIJO_FINAL)] if nombre.endswith(SUFIJO_FINAL) else txt_path.stem
    return txt_path.with_name(base + SUFIJO_PARCIAL)


class GuardadoParcial:
    """Junta los segmentos a medida que Whisper los entrega y los escribe cada cierto tiempo."""

    def __init__(self, ruta: Path, cada: float = SEGUNDOS_ENTRE_GUARDADOS, reloj=time.monotonic):
        self.ruta = Path(ruta)
        self.cada = cada
        self.reloj = reloj
        self.segmentos = []
        self.ultimo_guardado = reloj()  # el primer guardado llega tras `cada` segundos, no al empezar
        self.escrito = False
        self.activo = True

    def recibir(self, nuevos: list):
        """Lo llama el motor con los segmentos recién transcritos. Nunca lanza."""
        try:
            nuevos = [{"start": float(s["start"]), "end": float(s["end"]), "text": str(s.get("text") or "")}
                      for s in nuevos or []]
            if not nuevos:
                return
            # Si el motor vuelve atrás y repite un tramo, lo nuevo reemplaza a lo que ya había desde ahí
            desde = min(s["start"] for s in nuevos)
            self.segmentos = [s for s in self.segmentos if s["start"] < desde]
            self.segmentos.extend(nuevos)
            if self.activo and self.reloj() - self.ultimo_guardado >= self.cada:
                self.guardar()
        except Exception as e:
            logger.debug(f"No se pudo anotar el avance ({type(e).__name__}): {e}")

    def hasta(self) -> float:
        """Hasta qué segundo del audio llega lo transcrito."""
        return max((s["end"] for s in self.segmentos), default=0.0)

    def guardar(self) -> bool:
        """Escribe lo que hay. Retorna True si quedó escrito; si falla, no se vuelve a intentar."""
        # Importación diferida: transcriber importa el motor de Whisper al cargarse
        from src.transcriber import agrupar_segmentos_en_parrafos

        self.ultimo_guardado = self.reloj()
        try:
            parrafos = limpiar_parrafos(agrupar_segmentos_en_parrafos(limpiar_segmentos(self.segmentos)))
            if not parrafos:
                return False
            nota = (f"(Transcripción sin terminar: llega hasta {format_timestamp_hhmmss(self.hasta())}. "
                    "Este archivo se borra solo cuando la transcripción termina.)\n\n")
            guardar_txt_con_timestamps(parrafos, self.ruta, nota)
            self.escrito = True
            return True
        except Exception as e:
            # Carpeta de solo lectura, disco lleno...: transcribir importa más que el avance
            logger.debug(f"No se pudo guardar el avance en {self.ruta} ({type(e).__name__}): {e}")
            self.activo = False
            return False

    def dejar_lo_que_hay(self) -> Optional[Path]:
        """
        La transcripción falló o se canceló: deja escrito lo último. Retorna la ruta del avance si existe
        y vale la pena (al menos SEGUNDOS_MINIMOS_DE_AUDIO transcritos); None si no quedó nada.
        """
        try:
            if self.activo and self.hasta() >= SEGUNDOS_MINIMOS_DE_AUDIO:
                self.guardar()
            return self.ruta if self.escrito and self.ruta.exists() else None
        except Exception as e:
            logger.debug(f"No se pudo dejar el avance ({type(e).__name__}): {e}")
            return None

    def borrar(self):
        """La transcripción completa ya está guardada: el avance sobra (también uno viejo de un intento anterior)."""
        try:
            self.ruta.unlink(missing_ok=True)
        except OSError as e:
            logger.debug(f"No se pudo borrar el avance {self.ruta}: {e}")
