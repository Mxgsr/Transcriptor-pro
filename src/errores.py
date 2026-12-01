# Ubicación: src/errores.py
# Errores con salida: guarda el detalle de cada error en un archivo (para pedir ayuda sin abrir
# una terminal con -v) y traduce los errores comunes a un mensaje simple para quien no es técnico.
# Funciones pequeñas y sin librerías pesadas, para poder probarlas una por una.
import errno
import platform
import re
import socket
import sys
import traceback
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Optional

# Cuántos archivos de error se conservan (los más recientes)
MAX_ARCHIVOS = 30

MENSAJE_FALTA_TOKEN = ("Para identificar hablantes falta tu clave de Hugging Face. "
                       "Ponla en Configuración › Clave de Hugging Face.")
MENSAJE_SIN_INTERNET = ("No hay conexión a internet (o no se pudo llegar al servidor). "
                        "Revisa tu conexión y vuelve a intentarlo.")
MENSAJE_NO_ES_AUDIO = "Ese archivo no parece ser de audio o video, o está dañado."
MENSAJE_DISCO_LLENO = "El disco está lleno. Libera espacio y vuelve a intentarlo."

# Descargas de un enlace: el sitio sí respondió, pero no entregó el video. No es «sin internet».
CONSEJO_DESCARGAS = ("Si pasa con enlaces que antes funcionaban, actualiza las descargas en "
                     "Configuración › Buscar actualizaciones.")
MENSAJE_DESCARGA_MUCHAS = ("El sitio del video está rechazando las descargas por ahora (demasiadas solicitudes). "
                           "Espera unos minutos y vuelve a intentarlo.")
MENSAJE_DESCARGA_NO_EXISTE = ("No encuentro ese video: puede que el enlace esté mal copiado, "
                              "que el video sea privado o que ya no exista.")
MENSAJE_DESCARGA_RECHAZADA = ("El sitio no dejó descargar ese video: puede ser privado o tener restricciones. "
                              + CONSEJO_DESCARGAS)
MENSAJE_DESCARGA_FALLO = "No se pudo descargar ese enlace."

# Nombres de tipo de las librerías de red (se miran por nombre para no importarlas)
_TIPOS_SIN_INTERNET = {"ConnectionError", "ConnectError", "ConnectTimeout", "NewConnectionError", "MaxRetryError"}

# Textos típicos (en minúsculas)
_TEXTOS_SIN_INTERNET = (
    "getaddrinfo", "failed to resolve", "temporary failure in name resolution", "network is unreachable",
    "no address associated", "max retries exceeded", "name or service not known", "nodename nor servname",
)
_TEXTOS_NO_ES_AUDIO = (
    "invalid data found when processing input", "does not contain any stream", "could not find codec",
    "failed to load audio", "moov atom not found",
)


def cadena(e: BaseException) -> list:
    """El error y todas sus causas (__cause__ / __context__), sin repetirse ni caer en ciclos."""
    vistos, lista = set(), []
    while e is not None and id(e) not in vistos:
        vistos.add(id(e))
        lista.append(e)
        e = e.__cause__ or e.__context__
    return lista


def _textos(errores: list) -> str:
    return " | ".join(str(x) for x in errores).lower()


def falta_token(errores: list) -> bool:
    """El ValueError de diarizer.cargar_pipeline cuando no hay clave de Hugging Face."""
    return any(isinstance(x, ValueError) and str(x).startswith("Falta HF_TOKEN") for x in errores)


def codigo_http(errores: list) -> Optional[int]:
    """
    El código con que respondió el servidor (403, 404, 429...), o None si no respondió.
    Con un código hay conexión: el problema es otro (video privado, demasiadas solicitudes, enlace viejo).
    """
    for x in errores:
        # urllib y yt-dlp lo llaman distinto (code / status); requests y httpx lo traen en .response
        candidatos = [getattr(x, "status", None), getattr(getattr(x, "response", None), "status_code", None)]
        if isinstance(x, urllib.error.HTTPError):
            candidatos.insert(0, x.code)
        if isinstance(x, urllib.error.HTTPError) or "HTTP" in type(x).__name__.upper():
            for codigo in candidatos:
                if isinstance(codigo, int) and not isinstance(codigo, bool) and 400 <= codigo <= 599:
                    return codigo
    # yt-dlp a veces solo deja el código en el texto: «HTTP Error 403: Forbidden»
    coincide = re.search(r"http error (\d{3})\b", _textos(errores))
    return int(coincide.group(1)) if coincide else None


def es_descarga(errores: list) -> bool:
    """El error viene de bajar un enlace con yt-dlp (su DownloadError va en la cadena de causas)."""
    return any(type(x).__name__ == "DownloadError" for x in errores)


def mensaje_de_descarga(errores: list) -> Optional[str]:
    """Para una descarga que falló con el sitio respondiendo; None si no es una descarga o no hubo respuesta."""
    if not es_descarga(errores):
        return None
    codigo = codigo_http(errores)
    texto = _textos(errores)
    if codigo == 429 or "too many requests" in texto:
        return MENSAJE_DESCARGA_MUCHAS
    if codigo in (404, 410) or "video unavailable" in texto or "private video" in texto:
        return MENSAJE_DESCARGA_NO_EXISTE
    if codigo is not None:
        return MENSAJE_DESCARGA_RECHAZADA
    # Sin código: si es de conexión lo dirá sin_internet; lo demás es yt-dlp sin poder leer la página.
    # Su motivo viene en inglés, pero es lo único que dice qué pasó: se muestra corto, junto al consejo.
    if sin_internet(errores):
        return None
    motivo = _motivo_de_descarga(errores)
    return f"{MENSAJE_DESCARGA_FALLO}{' Motivo: ' + motivo if motivo else ''}\n{CONSEJO_DESCARGAS}"


def _motivo_de_descarga(errores: list, largo: int = 200) -> str:
    """Lo que dijo yt-dlp, sin su prefijo «ERROR:» ni colores, en una línea y recortado."""
    texto = next((str(x) for x in errores if type(x).__name__ == "DownloadError"), "")
    texto = re.sub(r"\x1b\[[0-9;]*m", "", texto)
    texto = " ".join(re.sub(r"^\s*ERROR:\s*", "", texto).split())
    return texto if len(texto) <= largo else texto[:largo].rstrip() + "…"


def sin_internet(errores: list) -> bool:
    for x in errores:
        # HTTPError hereda de URLError, pero significa lo contrario: el servidor sí respondió
        if isinstance(x, urllib.error.HTTPError):
            continue
        if isinstance(x, (urllib.error.URLError, socket.gaierror)):
            return True
        if type(x).__name__ in _TIPOS_SIN_INTERNET:
            return True
    texto = _textos(errores)
    return any(t in texto for t in _TEXTOS_SIN_INTERNET)


def no_es_audio(errores: list) -> bool:
    texto = _textos(errores)
    return any(t in texto for t in _TEXTOS_NO_ES_AUDIO)


def disco_lleno(errores: list) -> bool:
    return any(isinstance(x, OSError) and x.errno == errno.ENOSPC for x in errores)


def archivo_no_encontrado(errores: list) -> Optional[str]:
    """La ruta que no existe, si el error la trae (si no, el mensaje del error ya dice qué pasó)."""
    for x in errores:
        if isinstance(x, FileNotFoundError) and x.filename:
            return str(x.filename)
    return None


def mensaje_simple(e: BaseException) -> Optional[str]:
    """El mensaje para personas no técnicas si el error es uno de los comunes; None si no se reconoce."""
    errores = cadena(e)
    if falta_token(errores):
        return MENSAJE_FALTA_TOKEN
    if disco_lleno(errores):
        return MENSAJE_DISCO_LLENO
    ruta = archivo_no_encontrado(errores)
    if ruta:
        return f"No encuentro el archivo: {ruta}"
    descarga = mensaje_de_descarga(errores)
    if descarga:
        return descarga
    if sin_internet(errores):
        return MENSAJE_SIN_INTERNET
    if no_es_audio(errores):
        return MENSAJE_NO_ES_AUDIO
    return None


# --- Archivo con el detalle ---------------------------------------------------

def carpeta_errores() -> Path:
    from src import historial
    return historial.carpeta() / "errores"


def _version() -> str:
    try:
        # Importación diferida: actualizar importa ajustes e historial, y no hace falta al cargar este módulo
        from src import actualizar
        version = actualizar.version_instalada()
    except Exception:
        return "desconocida"
    # version_instalada() responde "0" cuando no pudo saber la versión
    return "desconocida" if version == "0" else version


def _sin_secretos(texto: str) -> str:
    """Quita la clave de Hugging Face si por casualidad aparece en el texto."""
    try:
        from src import config
        token = getattr(config, "HF_TOKEN", None)
    except Exception:
        token = None
    return texto.replace(token, "***") if token else texto


def armar_detalle(e: BaseException, ahora: Optional[datetime] = None) -> str:
    """El texto del archivo de error. A propósito NO incluye variables de entorno."""
    ahora = ahora or datetime.now()
    seguimiento = "".join(traceback.format_exception(type(e), e, e.__traceback__))
    lineas = [
        f"Fecha: {ahora:%Y-%m-%d %H:%M:%S}",
        f"Versión del programa: {_version()}",
        f"Sistema: {platform.platform()} ({sys.platform}, {platform.machine()})",
        f"Python: {platform.python_version()}",
        f"Comando: {' '.join(sys.argv)}",
        f"Error: {type(e).__name__}: {e}",
        "",
        seguimiento,
    ]
    return _sin_secretos("\n".join(lineas))


def guardar_detalle(e: BaseException) -> Optional[Path]:
    """Guarda el detalle en <historial>/errores/AAAA-MM-DD_HHMMSS.txt. Si no se puede, None (nunca lanza)."""
    try:
        ahora = datetime.now()
        # Privada: el detalle trae rutas, nombres de archivo y el comando usado
        from src import historial
        carpeta = historial.carpeta_privada("errores")
        base = f"{ahora:%Y-%m-%d_%H%M%S}"
        ruta, n = carpeta / f"{base}.txt", 2
        while ruta.exists():  # dos errores en el mismo segundo
            ruta = carpeta / f"{base}_{n}.txt"
            n += 1
        from utils.archivos import escribir_texto
        escribir_texto(ruta, armar_detalle(e, ahora), privado=True)
        _limpiar_viejos(carpeta)
        return ruta
    except Exception:
        return None


def _limpiar_viejos(carpeta: Path):
    """Deja solo los MAX_ARCHIVOS más recientes (el nombre lleva la fecha, así que ordena solo)."""
    archivos = sorted(carpeta.glob("*.txt"))
    for viejo in archivos[:-MAX_ARCHIVOS]:
        try:
            viejo.unlink()
        except OSError:
            pass


def ruta_corta(ruta: Path) -> str:
    """La ruta con ~ en lugar de la carpeta personal, para que se lea mejor."""
    try:
        relativa = Path(ruta).relative_to(Path.home())
    except (ValueError, RuntimeError):
        return str(ruta)
    return str(Path("~") / relativa)
