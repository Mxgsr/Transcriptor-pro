# Ubicación: src/procesador.py
# Orquesta el flujo completo sin escribir en pantalla.
# Quien lo llama (la CLI) decide cómo mostrar el avance y el resultado.
import logging
import os
from datetime import date
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from src import config, errores
from src.avance import GuardadoParcial, ruta_parcial
from src.config import DIARIZATION_MODEL, DIARIZATION_DEVICE
from src.diarizer import cargar_pipeline, diarizar_audio, asignar_hablantes, aplicar_nombres, traducir_huellas
from src.downloader import descargar_audio
from src.transcriber import transcribir_audio, agrupar_segmentos_en_parrafos
from src.fragmentos import buscar_audio
from src.repeticiones import limpiar_segmentos, limpiar_parrafos
from utils.formatters import (guardar_txt_con_timestamps, guardar_json, cargar_transcripcion, a_fecha,
                              encabezado_de_transcripcion, nombre_de_archivo_seguro)
from utils.validators import es_url

# Configuramos el registro de eventos para este archivo
logger = logging.getLogger(__name__)


@dataclass
class Resultado:
    """Lo que produjo una transcripción, para que la CLI arme el resumen final."""
    audio_path: Path
    txt_path: Path
    json_path: Optional[Path]  # solo existe si la diarización salió bien
    parrafos: list             # ya con los nombres aplicados
    duracion: float            # segundos de audio transcritos
    error_hablantes: Optional[str] = None  # por qué falló la diarización, si falló
    # Huella de voz de cada hablante, {"Hablante 1": [floats]}, para proponer nombres (src/voces.py)
    huellas: dict = field(default_factory=dict)
    sin_voz: bool = False      # Whisper no encontró ninguna palabra (audio en silencio): el .txt queda vacío


def _token_actual():
    """La clave de Hugging Face de ahora: guardarla desde el menú vale sin reiniciar el programa."""
    return os.getenv("HF_TOKEN") or config.HF_TOKEN


def _sin_aviso(paso: str):
    pass


def _encabezado(titulo, fecha, duracion, parrafos) -> str:
    """El encabezado del .txt, o "" si la transcripción no tiene título (Grabador, .json antiguos)."""
    if titulo is None:
        return ""
    return encabezado_de_transcripcion(titulo, fecha, duracion, parrafos)


def anotar_avance(error: BaseException, ruta: Optional[Path]):
    """Deja en el error la ruta del avance guardado (si quedó alguno), para avance_guardado()."""
    if ruta is None:
        return
    try:
        error.avance_guardado = Path(ruta)
    except Exception:  # un error que no admite atributos: se pierde el aviso, no el archivo
        pass


def avance_guardado(error: BaseException) -> Optional[Path]:
    """La ruta del <nombre>.parcial.txt que quedó al fallar o cancelar una transcripción, o None."""
    ruta = getattr(error, "avance_guardado", None)
    return ruta if isinstance(ruta, Path) else None


def _ruta_libre(carpeta: Path, base: str) -> Path:
    """
    carpeta/"<base>.blocks.txt"; si ya existe (o su .json), "<base> (2).blocks.txt", "(3)"...
    para no pisar una transcripción anterior.
    """
    n, nombre = 1, base
    while (carpeta / f"{nombre}.blocks.txt").exists() or (carpeta / f"{nombre}.blocks.json").exists():
        n += 1
        nombre = f"{base} ({n})"
    return carpeta / f"{nombre}.blocks.txt"


def procesar_entrada(entrada: str, modelo: str, diarizar: bool = False, nombres: dict = None,
                     num_hablantes: int = None, min_hablantes: int = None, max_hablantes: int = None,
                     idioma: str = "es", salida: Path = None, carpeta_descargas: Path = None,
                     al_avanzar: Callable[[str], None] = _sin_aviso,
                     al_fallar: Callable[[str], None] = _sin_aviso,
                     al_progresar: Optional[Callable] = None,
                     silenciar_motores: bool = False, titulo: Optional[str] = None,
                     fecha: Optional[date | str] = None,
                     continuar_sin_hablantes: bool = False) -> Resultado:
    """
    Controla el flujo principal del programa:
    Descarga -> Transcripción -> (Diarización) -> Agrupación -> Guardado.

    al_avanzar recibe el nombre de cada paso al empezar, para mostrar el progreso.
    al_progresar(completado, total, unidad) informa el avance dentro del paso actual
    (unidad: "bytes" en la descarga, "audio" en segundos al transcribir, None si es una fracción).
    al_fallar recibe el error si falla la diarización: la transcripción se guarda igual, sin hablantes.
    silenciar_motores oculta la salida propia de yt-dlp y mlx-whisper.
    carpeta_descargas es dónde guardar el audio de una URL (por defecto, DOWNLOAD_DIR del .env).
    titulo y fecha (la de la grabación; hoy si falta) vienen del menú: con título el archivo se llama
    "<AAAA-MM-DD> <Título>.blocks.txt" y el .txt lleva encabezado. Sin título todo queda como siempre
    (<nombre del audio>.blocks.txt, sin encabezado).
    continuar_sin_hablantes: si preparar los hablantes falla (sin clave, sin internet, condiciones del modelo
    sin aceptar), sigue transcribiendo sin ellos y deja el motivo en error_hablantes. Es para cuando no hay
    nadie delante (Grabador, --sin-preguntas): lo peor sería quedarse sin .blocks.txt. Con False falla rápido.
    """
    nombres = nombres or {}
    if titulo is not None:
        # El título visible conserva sus signos (¿Qué pasó?); solo el nombre del archivo se sanea
        titulo = " ".join(titulo.split()) or "Reunión"
        fecha = a_fecha(fecha) or date.today()

    # Cargamos la diarización antes de transcribir para fallar rápido si falta el token
    pipeline = None
    error_preparacion = None
    if diarizar:
        al_avanzar("Preparando hablantes")
        try:
            pipeline = cargar_pipeline(_token_actual(), DIARIZATION_MODEL, DIARIZATION_DEVICE)
        except Exception as e:
            if not continuar_sin_hablantes:
                raise
            # Sin nadie delante (Grabador, clic derecho) este texto llega al resumen: mejor el mensaje simple
            # que «401 Unauthorized»; y se guarda el detalle para poder verlo después.
            error_preparacion = errores.mensaje_simple(e) or str(e) or type(e).__name__
            errores.guardar_detalle(e)
            logger.info(f"No se pudo preparar la diarización; se transcribe sin hablantes. Motivo: {error_preparacion}")
            al_fallar(error_preparacion)

    # PASO 1: Obtener la ruta local del archivo de audio
    if es_url(entrada):
        logger.info(f"Detectada URL. Iniciando descarga de: {entrada}")
        al_avanzar("Descargando audio")
        # Esto ejecutará yt-dlp y nos devolverá la ruta del archivo descargado.
        audio_path = descargar_audio(entrada, silencioso=silenciar_motores, progreso=al_progresar,
                                     carpeta=carpeta_descargas)
    else:
        logger.info(f"Detectado archivo local: {entrada}")
        # Convierte el texto de la ruta en un objeto Path de Python
        audio_path = Path(entrada).expanduser()
        # Antes de crear la carpeta de salida: con una ruta mal escrita no hay que crear nada
        if not audio_path.exists():
            raise FileNotFoundError(f"No se encontró el audio en: {audio_path}")

    # Dónde quedará la transcripción. Se decide (y se crea la carpeta) antes de transcribir: si la carpeta
    # no se puede usar, mejor saberlo ahora que después de una hora de trabajo; y el avance se guarda ahí.
    # Por defecto junto al audio; con salida, en esa carpeta. (.mp3 -> .blocks.txt)
    carpeta = Path(salida).expanduser() if salida else audio_path.parent
    carpeta.mkdir(parents=True, exist_ok=True)
    if titulo is None:
        txt_path = carpeta / f"{audio_path.stem}.blocks.txt"
    else:
        txt_path = _ruta_libre(carpeta, f"{fecha.isoformat()} {nombre_de_archivo_seguro(titulo)}")

    # PASO 2: Procesar el audio con Whisper
    logger.info(f"Iniciando transcripción con el modelo: {modelo}")
    al_avanzar("Transcribiendo")
    # Mientras transcribe, lo que va saliendo se guarda cada minuto en <nombre>.parcial.txt (src/avance.py)
    parcial = GuardadoParcial(ruta_parcial(txt_path))
    try:
        # Esto cargará el modelo en memoria y devolverá la lista de diccionarios.
        segmentos = transcribir_audio(audio_path, model_name=modelo, language=idioma,
                                      mostrar_progreso=not silenciar_motores, progreso=al_progresar,
                                      al_transcribir=parcial.recibir)
    except BaseException as e:
        # Falló o se canceló (Ctrl+C incluido): lo transcrito hasta aquí queda en el archivo de avance.
        # La ruta viaja en el propio error para que la CLI pueda decir dónde quedó.
        anotar_avance(e, parcial.dejar_lo_que_hay())
        raise
    duracion = max((s["end"] for s in segmentos), default=0.0)
    # Quita las frases que Whisper repitió en bucle ("Gracias. Gracias. Gracias...")
    segmentos = limpiar_segmentos(segmentos)

    # PASO 3: Escribir la transcripción en el disco duro antes de diarizar,
    # para no perderla si la diarización falla o se interrumpe.
    json_path = None
    error_hablantes = error_preparacion
    huellas = {}

    logger.info("Agrupando los segmentos en párrafos legibles...")
    # Esta función procesa la lista cruda y la divide según las pausas y puntos.
    parrafos = limpiar_parrafos(agrupar_segmentos_en_parrafos(segmentos))
    guardar_txt_con_timestamps(parrafos, txt_path, _encabezado(titulo, fecha, duracion, parrafos))
    # La transcripción completa ya está en el disco: el archivo de avance sobra
    parcial.borrar()

    # Sin ninguna palabra (audio en silencio) no hay nada que repartir entre hablantes: se salta ese paso
    # (antes corría entero para terminar preguntando por los nombres de «0 hablantes»)
    sin_voz = not parrafos

    # PASO 4 (opcional): identificar hablantes y re-escribir el TXT con sus nombres
    if pipeline is not None and not sin_voz:
        al_avanzar("Identificando hablantes")
        try:
            huellas_pyannote, etiquetas = {}, {}
            turnos = diarizar_audio(pipeline, audio_path, num_hablantes, min_hablantes, max_hablantes,
                                    progreso=al_progresar, huellas=huellas_pyannote)
            # Copias: si algo falla a medias, los segmentos originales quedan intactos
            con_hablantes = asignar_hablantes([dict(s) for s in segmentos], turnos, etiquetas=etiquetas)
            huellas = traducir_huellas(huellas_pyannote, etiquetas)
        except Exception as e:
            # Igual que al preparar: el mensaje simple si el error es de los conocidos, y el detalle
            # guardado para poder pedir ayuda (antes aquí solo quedaba el texto técnico en pantalla)
            error_hablantes = errores.mensaje_simple(e) or str(e) or type(e).__name__
            errores.guardar_detalle(e)
            logger.info(f"No se pudo identificar a los hablantes; la transcripción se guardó sin ellos. Motivo: {error_hablantes}")
            al_fallar(error_hablantes)
        else:
            # Al partir los segmentos por hablante el texto sale de sus palabras: se limpia otra vez
            parrafos = limpiar_parrafos(agrupar_segmentos_en_parrafos(con_hablantes))
            # El JSON guarda las etiquetas genéricas para poder renombrar después sin re-procesar
            json_path = txt_path.with_suffix(".json")
            guardar_json(parrafos, json_path, audio=audio_path.resolve(), nombres=nombres, huellas=huellas,
                         titulo=titulo, fecha=fecha, duracion=duracion)
            parrafos = aplicar_nombres(parrafos, nombres)
            guardar_txt_con_timestamps(parrafos, txt_path, _encabezado(titulo, fecha, duracion, parrafos))

    logger.info("Proceso completado con éxito.")

    return Resultado(
        audio_path=audio_path,
        txt_path=txt_path,
        json_path=json_path,
        parrafos=parrafos,
        duracion=duracion,
        error_hablantes=error_hablantes,
        huellas=huellas,
        sin_voz=sin_voz,
    )


def leer_transcripcion(json_path: Path) -> dict:
    """
    Lee un .blocks.json: {"audio": Path o None, "nombres": dict, "parrafos": list (etiquetas originales),
    "huellas": dict (vacío si el .json es antiguo)}.
    Si el audio no está donde se guardó (o el .json es antiguo), lo busca junto al .json.
    """
    datos = cargar_transcripcion(json_path)
    datos["audio"] = buscar_audio(Path(json_path), datos["audio"])
    return datos


def renombrar_hablantes(json_path: Path, nombres: dict) -> tuple:
    """
    Re-escribe el TXT de una transcripción ya diarizada con los nombres indicados,
    sumados a los que ya tenía guardados el .json. Sin nombres nuevos, el .json no se toca
    (así se respetan los cambios hechos a mano) y solo se rehace el TXT.
    Retorna (ruta del TXT, párrafos con los nombres aplicados).
    """
    logger.info(f"Aplicando nombres de hablantes a: {json_path}")
    datos = cargar_transcripcion(json_path)
    mapa = {**datos["nombres"], **nombres}
    if mapa != datos["nombres"]:
        guardar_json(datos["parrafos"], json_path, audio=datos["audio"], nombres=mapa, huellas=datos["huellas"],
                     titulo=datos["titulo"], fecha=datos["fecha"], duracion=datos["duracion"])
    parrafos = aplicar_nombres(datos["parrafos"], mapa)
    txt_path = json_path.with_suffix(".txt")
    # Los .json con título rehacen el encabezado con los participantes ya con nombre; los demás, sin encabezado
    guardar_txt_con_timestamps(parrafos, txt_path,
                               _encabezado(datos["titulo"], datos["fecha"], datos["duracion"], parrafos))
    logger.info("Nombres aplicados con éxito.")
    return txt_path, parrafos
