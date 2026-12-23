from dataclasses import dataclass
from io import BytesIO
import re
from threading import Lock
import unicodedata
import wave

from piper import PiperVoice, SynthesisConfig

MAX_TEXT_LENGTH = 4000
SPEAKERS = {"jessica": "Jessica", "pierre": "Pierre"}
LIMITS = {"speed": (60, 160, 5), "volume": (0, 100, 5), "pause": (0, 600, 20)}
DEFAULTS = {"speed": 100, "volume": 80, "pause": 180}


def read_request(payload):  # Проверить входные данные и сохранить французскую пунктуацию.
    if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
        raise ValueError("Введите текст на французском языке.")
    raw = payload["text"]
    if len(raw) > MAX_TEXT_LENGTH:
        raise ValueError(f"Допустимо не более {MAX_TEXT_LENGTH} символов.")
    text = unicodedata.normalize("NFC", raw.replace("\r\n", "\n").replace("\r", "\n"))
    if not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿŒœÆæ0-9]", text):
        raise ValueError("Введите текст на французском языке.")
    if any(unicodedata.category(char) in {"Cc", "Cs"} and char not in "\n\t" for char in text):
        raise ValueError("В тексте обнаружены недопустимые управляющие символы.")
    speaker = payload.get("speaker")
    if speaker not in tuple(SPEAKERS):
        raise ValueError("Выберите доступный голос.")

    settings = {}
    labels = {"speed": "Темп", "volume": "Громкость", "pause": "Пауза"}
    for key, (minimum, maximum, _) in LIMITS.items():
        value = payload.get(key, DEFAULTS[key])
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"Допустимый диапазон для параметра «{labels[key]}» — {minimum}–{maximum}.")
        settings[key] = value
    return text.strip(), speaker, settings["speed"], settings["volume"], settings["pause"]


@dataclass(frozen=True)
class Speech:
    data: bytes
    duration: float
    chunks: int


class NoSpeechError(Exception):
    pass


class SpeechSynthesizer:
    def __init__(self, model_path):  # Подготовить загрузку модели при первом запросе.
        self.model_path = model_path
        self.voice = None
        self.lock = Lock()

    def render(self, text, speaker, speed, volume, pause):  # Синтезировать французский текст и записать PCM в WAV.
        output = BytesIO()
        with self.lock:
            if self.voice is None:
                config_path = self.model_path.with_suffix(".onnx.json")
                if not self.model_path.is_file() or not config_path.is_file():
                    raise FileNotFoundError(self.model_path)
                self.voice = PiperVoice.load(self.model_path, config_path=config_path)

            rate = self.voice.config.sample_rate
            config = SynthesisConfig(speaker_id=self.voice.config.speaker_id_map[speaker],
                                     length_scale=100 / speed, volume=volume / 100)
            silence = bytes(round(rate * pause / 1000) * 2)
            chunks = 0
            frames = 0
            with wave.open(output, "wb") as wav:
                wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                for paragraph in re.split(r"\n[ \t]*\n+", text):
                    paragraph = " ".join(paragraph.split())
                    if not paragraph:
                        continue
                    for chunk in self.voice.synthesize(paragraph, syn_config=config):
                        pcm = chunk.audio_int16_bytes
                        if not pcm:
                            continue
                        if chunks and silence:
                            wav.writeframesraw(silence)
                            frames += len(silence) // 2
                        wav.writeframesraw(pcm)
                        frames += len(pcm) // 2
                        chunks += 1
            if not chunks:
                raise NoSpeechError("В тексте не удалось найти фрагменты для озвучивания.")
        return Speech(output.getvalue(), frames / rate, chunks)
