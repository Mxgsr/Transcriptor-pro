# Ubicación: tests/test_transcriber.py
import sys
import types
from types import SimpleNamespace

import pytest

from src.transcriber import AJUSTES_CONTRA_BUCLES, agrupar_segmentos_en_parrafos, resolver_modelo, transcribir_audio


def seg(start, end, text):
    return {"start": start, "end": end, "text": text}


# --- agrupar_segmentos_en_parrafos ---

def test_agrupar_lista_vacia():
    assert agrupar_segmentos_en_parrafos([]) == []


def test_agrupar_un_solo_segmento():
    assert agrupar_segmentos_en_parrafos([seg(0.0, 2.0, "  Hola.  ")]) == [
        seg(0.0, 2.0, "Hola.")
    ]


def test_agrupar_une_segmentos_sin_pausa():
    segmentos = [seg(0.0, 1.0, "Hola"), seg(1.1, 2.0, "a todos."), seg(2.1, 3.0, "Bienvenidos.")]
    assert agrupar_segmentos_en_parrafos(segmentos) == [
        seg(0.0, 3.0, "Hola a todos. Bienvenidos.")
    ]


def test_agrupar_corta_por_pausa_larga():
    largo = "a" * 150
    segmentos = [seg(0.0, 5.0, largo), seg(7.0, 9.0, "Nuevo tema.")]
    assert agrupar_segmentos_en_parrafos(segmentos) == [
        seg(0.0, 5.0, largo),
        seg(7.0, 9.0, "Nuevo tema."),
    ]


def test_agrupar_pausa_larga_no_corta_si_el_parrafo_es_corto():
    # Por debajo de min_chars_for_pause_break la pausa no basta para cortar.
    corto = "a" * 149
    segmentos = [seg(0.0, 5.0, corto), seg(10.0, 12.0, "Sigue.")]
    assert agrupar_segmentos_en_parrafos(segmentos) == [
        seg(0.0, 12.0, f"{corto} Sigue.")
    ]


def test_agrupar_pausa_corta_no_corta():
    largo = "a" * 200
    segmentos = [seg(0.0, 5.0, largo), seg(6.9, 8.0, "Sigue.")]
    assert len(agrupar_segmentos_en_parrafos(segmentos)) == 1


def test_agrupar_corta_por_largo_al_terminar_oracion():
    largo = "a" * 599 + "."
    segmentos = [seg(0.0, 30.0, largo), seg(30.1, 32.0, "Otra oración.")]
    assert agrupar_segmentos_en_parrafos(segmentos) == [
        seg(0.0, 30.0, largo),
        seg(30.1, 32.0, "Otra oración."),
    ]


@pytest.mark.parametrize("signo", ["?", "!", "¿", "¡"])
def test_agrupar_corta_por_largo_con_otros_signos(signo):
    largo = "a" * 599 + signo
    segmentos = [seg(0.0, 30.0, largo), seg(30.1, 32.0, "Otra.")]
    assert len(agrupar_segmentos_en_parrafos(segmentos)) == 2


def test_agrupar_largo_sin_punto_final_no_corta():
    largo = "a" * 700
    segmentos = [seg(0.0, 30.0, largo), seg(30.1, 32.0, "continúa")]
    assert agrupar_segmentos_en_parrafos(segmentos) == [
        seg(0.0, 32.0, f"{largo} continúa")
    ]


def test_agrupar_ignora_segmentos_vacios():
    segmentos = [seg(0.0, 1.0, "Hola."), seg(1.0, 2.0, "   "), seg(2.0, 3.0, "Chao.")]
    assert agrupar_segmentos_en_parrafos(segmentos) == [seg(0.0, 3.0, "Hola. Chao.")]


def test_agrupar_descarta_parrafo_final_vacio():
    segmentos = [seg(0.0, 1.0, "")]
    assert agrupar_segmentos_en_parrafos(segmentos) == []


def test_agrupar_parametros_personalizados():
    segmentos = [seg(0.0, 1.0, "Uno."), seg(1.6, 2.0, "Dos.")]
    resultado = agrupar_segmentos_en_parrafos(
        segmentos, pause_threshold=0.5, min_chars_for_pause_break=1
    )
    assert resultado == [seg(0.0, 1.0, "Uno."), seg(1.6, 2.0, "Dos.")]


# --- resolver_modelo ---

@pytest.mark.parametrize("nombre, repo", [
    ("tiny", "mlx-community/whisper-tiny"),
    ("medium", "mlx-community/whisper-medium-mlx"),
    ("large", "mlx-community/whisper-large-v3-mlx"),
    ("turbo", "mlx-community/whisper-large-v3-turbo"),
    ("mlx-community/whisper-small-mlx-4bit", "mlx-community/whisper-small-mlx-4bit"),
    ("./modelos/mi-whisper", "./modelos/mi-whisper"),
])
def test_resolver_modelo(nombre, repo):
    assert resolver_modelo(nombre) == repo


def test_resolver_modelo_desconocido():
    with pytest.raises(ValueError, match="no reconocido"):
        resolver_modelo("gigante")


# --- transcribir_audio (mlx_whisper mockeado) ---

def test_transcribir_archivo_inexistente(tmp_path, mlx_transcribe):
    with pytest.raises(FileNotFoundError):
        transcribir_audio(tmp_path / "no_existe.mp3", model_name="tiny")
    mlx_transcribe.assert_not_called()


def test_transcribir_devuelve_segmentos(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    segmentos = [seg(0.0, 1.0, "Hola.")]
    mlx_transcribe.return_value = {"text": "Hola.", "segments": segmentos}

    assert transcribir_audio(audio, model_name="small") == segmentos
    mlx_transcribe.assert_called_once_with(
        str(audio), path_or_hf_repo="mlx-community/whisper-small-mlx", language="es", verbose=False,
        condition_on_previous_text=False, word_timestamps=True, hallucination_silence_threshold=2.0,
    )


def test_transcribir_sin_progreso_oculta_la_barra_de_mlx(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    mlx_transcribe.return_value = {"text": "", "segments": [seg(0, 1, "Hola.")]}

    transcribir_audio(audio, model_name="tiny", mostrar_progreso=False)
    assert mlx_transcribe.call_args.kwargs["verbose"] is None


def test_transcribir_informa_el_progreso_en_segundos_de_audio(tmp_path, mlx_transcribe, monkeypatch):
    """Captura la barra tqdm interna de mlx-whisper (frames de 10 ms) y la convierte en segundos."""
    import sys
    import types

    modulo_transcribe = types.ModuleType("mlx_whisper.transcribe")
    modulo_transcribe.tqdm = "tqdm original"
    monkeypatch.setitem(sys.modules, "mlx_whisper.transcribe", modulo_transcribe)

    def transcribe_con_barra(*args, **kwargs):
        # Así usa mlx-whisper su barra: tqdm.tqdm(total=content_frames, ...) y update(frames)
        assert kwargs["verbose"] is False
        with modulo_transcribe.tqdm.tqdm(total=6000, unit="frames", disable=False) as barra:
            barra.update(3000)
            barra.update(3000)
        return {"text": "", "segments": [seg(0, 60, "Hola.")]}

    mlx_transcribe.side_effect = transcribe_con_barra
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    avance = []

    transcribir_audio(audio, model_name="tiny", mostrar_progreso=False, progreso=lambda *a: avance.append(a))

    assert avance == [(0, 60.0, "audio"), (30.0, 60.0, "audio"), (60.0, 60.0, "audio")]
    assert modulo_transcribe.tqdm == "tqdm original"


def test_mlx_entrega_los_segmentos_de_cada_ventana_para_guardar_el_avance(tmp_path, mlx_transcribe, monkeypatch):
    """mlx-whisper no avisa por segmento: se envuelve su add_word_timestamps, que corre una vez por ventana."""
    import sys
    import types

    modulo_transcribe = types.ModuleType("mlx_whisper.transcribe")
    llamadas = []

    def add_word_timestamps(*, segments, **kwargs):
        llamadas.append(kwargs)
        for s in segments:
            s["words"] = []

    modulo_transcribe.add_word_timestamps = add_word_timestamps
    monkeypatch.setitem(sys.modules, "mlx_whisper.transcribe", modulo_transcribe)

    def transcribe_por_ventanas(*args, **kwargs):
        # Así la llama mlx-whisper: el nombre se busca en el módulo en cada ventana
        modulo_transcribe.add_word_timestamps(segments=[{"start": 0.0, "end": 28.0, "text": " Hola.", "tokens": [1]}],
                                              model="m")
        modulo_transcribe.add_word_timestamps(segments=[], model="m")   # ventana sin voz
        modulo_transcribe.add_word_timestamps(segments=[{"start": 30.0, "end": 55.0, "text": " Chao."}], model="m")
        return {"text": "", "segments": [seg(0, 28, "Hola."), seg(30, 55, "Chao.")]}

    mlx_transcribe.side_effect = transcribe_por_ventanas
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    recibidos = []

    transcribir_audio(audio, model_name="tiny", al_transcribir=recibidos.append)

    assert recibidos == [[{"start": 0.0, "end": 28.0, "text": " Hola."}], [{"start": 30.0, "end": 55.0, "text": " Chao."}]]
    assert llamadas == [{"model": "m"}] * 3                           # la función original se sigue llamando igual
    assert modulo_transcribe.add_word_timestamps is add_word_timestamps  # y queda restaurada


def test_un_fallo_al_guardar_el_avance_no_detiene_a_mlx(tmp_path, mlx_transcribe, monkeypatch):
    import sys
    import types

    modulo_transcribe = types.ModuleType("mlx_whisper.transcribe")
    modulo_transcribe.add_word_timestamps = lambda **kwargs: None
    monkeypatch.setitem(sys.modules, "mlx_whisper.transcribe", modulo_transcribe)

    def transcribe(*args, **kwargs):
        modulo_transcribe.add_word_timestamps(segments=[{"start": 0.0, "end": 1.0, "text": "Hola."}])
        return {"text": "", "segments": [seg(0, 1, "Hola.")]}

    mlx_transcribe.side_effect = transcribe
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")

    def roto(segmentos):
        raise OSError("disco lleno")

    assert transcribir_audio(audio, model_name="tiny", al_transcribir=roto) == [seg(0, 1, "Hola.")]


def test_faster_whisper_entrega_cada_segmento_para_guardar_el_avance(tmp_path, faster):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    recibidos = []

    transcribir_audio(audio, model_name="tiny", al_transcribir=recibidos.append)

    assert recibidos == [[{"start": 0.0, "end": 1.0, "text": " Hola mundo."}],
                         [{"start": 1.5, "end": 2.5, "text": " Chao."}]]


def test_transcribir_sin_barra_interna_sigue_funcionando(tmp_path, mlx_transcribe, monkeypatch):
    import sys

    monkeypatch.delitem(sys.modules, "mlx_whisper.transcribe", raising=False)
    mlx_transcribe.return_value = {"text": "", "segments": [seg(0, 1, "Hola.")]}
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")

    assert transcribir_audio(audio, model_name="tiny", mostrar_progreso=False, progreso=lambda *a: None)
    assert mlx_transcribe.call_args.kwargs["verbose"] is None


def test_transcribir_respeta_idioma(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    mlx_transcribe.return_value = {"text": "", "segments": [seg(0, 1, "Hi.")]}

    transcribir_audio(audio, model_name="tiny", language="en")
    assert mlx_transcribe.call_args.kwargs["language"] == "en"


def test_transcribir_sin_segmentos_devuelve_texto_completo(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    mlx_transcribe.return_value = {"text": "  Todo junto.  ", "segments": []}

    assert transcribir_audio(audio, model_name="tiny") == [seg(0.0, 0.0, "Todo junto.")]


def test_transcribir_modelo_desconocido_no_llama_al_motor(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")

    with pytest.raises(ValueError):
        transcribir_audio(audio, model_name="inexistente")
    mlx_transcribe.assert_not_called()


def test_transcribir_propaga_error_del_motor(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    mlx_transcribe.side_effect = RuntimeError("fallo")

    with pytest.raises(RuntimeError, match="fallo"):
        transcribir_audio(audio, model_name="tiny")


def test_sin_puntuacion_los_parrafos_igual_se_cortan():
    """Si Whisper no pone puntos, antes toda la reunión quedaba en un solo párrafo enorme."""
    segmentos = [seg(i, i + 1, "palabras sin ningún signo de puntuación al final") for i in range(200)]
    parrafos = agrupar_segmentos_en_parrafos(segmentos)
    assert len(parrafos) > 3
    assert max(len(p["text"]) for p in parrafos) < 600 * 3 + 100
    # No se pierde ni una palabra
    assert " ".join(p["text"] for p in parrafos) == " ".join(s["text"] for s in segmentos)


def test_con_puntuacion_el_corte_sigue_siendo_en_un_punto():
    segmentos = [seg(i, i + 1, "Una frase completa que termina bien.") for i in range(60)]
    parrafos = agrupar_segmentos_en_parrafos(segmentos)
    assert all(p["text"].endswith(".") for p in parrafos)
    assert max(len(p["text"]) for p in parrafos) < 700


# --- faster-whisper (Windows, Linux y Macs con Intel) ---

class _FasterWhisperFalso:
    """Imita faster_whisper.WhisperModel: transcribe() da un generador de segmentos y la info."""

    def __init__(self, segmentos, duracion):
        self.segmentos, self.duracion = segmentos, duracion
        self.creado_con, self.transcrito_con = None, None

    def modulo(self):
        falso = self

        class WhisperModel:
            def __init__(self, modelo, **kwargs):
                falso.creado_con = (modelo, kwargs)

            def transcribe(self, audio, **kwargs):
                falso.transcrito_con = (audio, kwargs)
                return iter(falso.segmentos), SimpleNamespace(duration=falso.duracion)

        return SimpleNamespace(WhisperModel=WhisperModel)


@pytest.fixture
def faster(monkeypatch):
    """Sin mlx-whisper (como en Windows): el motor es faster-whisper, simulado."""
    import src.transcriber as transcriber

    palabras = [SimpleNamespace(word=" Hola", start=0.0, end=0.5, probability=0.9),
                SimpleNamespace(word=" mundo.", start=0.5, end=1.0, probability=0.8)]
    falso = _FasterWhisperFalso(
        [SimpleNamespace(start=0.0, end=1.0, text=" Hola mundo.", words=palabras),
         SimpleNamespace(start=1.5, end=2.5, text=" Chao.", words=None)],
        duracion=3.0,
    )
    monkeypatch.setattr(transcriber, "mlx_whisper", None)
    monkeypatch.setitem(sys.modules, "faster_whisper", falso.modulo())
    return falso


def test_sin_mlx_el_motor_es_faster_whisper(faster):
    import src.transcriber as transcriber

    assert transcriber.motor() == transcriber.MOTOR_FASTER


@pytest.mark.parametrize("nombre,modelo", [("turbo", "turbo"), ("large", "large-v3"), ("small", "small"),
                                           ("Systran/faster-whisper-small", "Systran/faster-whisper-small")])
def test_resolver_modelo_con_faster_whisper(faster, nombre, modelo):
    assert resolver_modelo(nombre) == modelo


def test_faster_whisper_devuelve_segmentos_como_mlx(tmp_path, faster):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")

    segmentos = transcribir_audio(audio, model_name="large", language="en")

    assert segmentos == [
        {"start": 0.0, "end": 1.0, "text": " Hola mundo.", "words": [
            {"word": " Hola", "start": 0.0, "end": 0.5, "probability": 0.9},
            {"word": " mundo.", "start": 0.5, "end": 1.0, "probability": 0.8},
        ]},
        {"start": 1.5, "end": 2.5, "text": " Chao."},
    ]
    assert faster.creado_con == ("large-v3", {"device": "cpu", "compute_type": "int8"})
    ruta, opciones = faster.transcrito_con
    assert ruta == str(audio)
    assert opciones == {"language": "en", **AJUSTES_CONTRA_BUCLES}


def test_faster_whisper_informa_el_progreso_y_recibe_opciones_extra(tmp_path, faster):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    avances = []

    transcribir_audio(audio, model_name="tiny", progreso=lambda n, total, unidad: avances.append((n, total, unidad)),
                      opciones={"initial_prompt": "COSAM, FOSIS"})

    assert avances == [(0, 3.0, "audio"), (1.0, 3.0, "audio"), (2.5, 3.0, "audio"), (3.0, 3.0, "audio")]
    assert faster.transcrito_con[1]["initial_prompt"] == "COSAM, FOSIS"


def test_las_opciones_extra_tambien_llegan_a_mlx(tmp_path, mlx_transcribe):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"")
    mlx_transcribe.return_value = {"segments": [{"start": 0.0, "end": 1.0, "text": "Hola"}]}

    transcribir_audio(audio, model_name="tiny", opciones={"initial_prompt": "COSAM"})

    assert mlx_transcribe.call_args.kwargs["initial_prompt"] == "COSAM"
    assert mlx_transcribe.call_args.kwargs["word_timestamps"] is True


def test_cargar_audio_con_faster_whisper(tmp_path, monkeypatch):
    import numpy as np
    import src.transcriber as transcriber

    llamadas = []
    audio_falso = types.ModuleType("faster_whisper.audio")
    audio_falso.decode_audio = lambda ruta, sampling_rate: llamadas.append((ruta, sampling_rate)) or [0.0, 0.5]
    monkeypatch.setattr(transcriber, "mlx_whisper", None)
    monkeypatch.setitem(sys.modules, "faster_whisper", types.ModuleType("faster_whisper"))
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", audio_falso)

    onda = transcriber.cargar_audio(tmp_path / "a.mp3")

    assert llamadas == [(str(tmp_path / "a.mp3"), 16000)]
    assert onda.dtype == np.float32 and onda.tolist() == [0.0, 0.5]


def test_agrupar_lleva_las_frases_dudosas_al_parrafo():
    segs = [
        {**seg(0, 2, "Primera frase."), "speaker": "Hablante 1"},
        {**seg(2, 3, "Dudosa."), "speaker": "Hablante 1", "dudosa": {"otro": "Hablante 2", "motivo": "borde"}},
        {**seg(3, 5, "Respuesta."), "speaker": "Hablante 2"},
    ]
    parrafos = agrupar_segmentos_en_parrafos(segs)
    assert parrafos[0]["text"] == "Primera frase. Dudosa."
    assert parrafos[0]["dudosas"] == [{"start": 2, "end": 3, "text": "Dudosa.", "otro": "Hablante 2", "motivo": "borde"}]
    assert "dudosas" not in parrafos[1]


def test_agrupar_sin_dudas_no_agrega_la_clave():
    segs = [{**seg(0, 2, "Hola."), "speaker": "Hablante 1"}]
    assert agrupar_segmentos_en_parrafos(segs) == [{"start": 0, "end": 2, "text": "Hola.", "speaker": "Hablante 1"}]


def test_dudosas_sobreviven_a_limpiar_parrafos_y_a_guardar_json(tmp_path):
    from src.repeticiones import limpiar_parrafos
    from utils.formatters import cargar_transcripcion, guardar_json
    segs = [{**seg(0, 2, "Hola."), "speaker": "Hablante 1",
             "dudosa": {"otro": "Hablante 2", "motivo": "repartida"}}]
    parrafos = limpiar_parrafos(agrupar_segmentos_en_parrafos(segs))
    guardar_json(parrafos, tmp_path / "a.blocks.json")
    assert cargar_transcripcion(tmp_path / "a.blocks.json")["parrafos"][0]["dudosas"][0]["motivo"] == "repartida"
