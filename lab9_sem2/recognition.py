from io import BytesIO
import json
from math import gcd
from threading import Lock
import wave

import numpy as np
from scipy.signal import resample_poly
from vosk import KaldiRecognizer, Model, SetLogLevel

SAMPLE_RATE = 16_000
MAX_SECONDS = 30
MAX_WAV_BYTES = 12_000_000
MODELS = {"fr": "vosk-model-small-fr-0.22", "en": "vosk-model-small-en-us-0.15"}


def decode_wav(data):  # Прочитать WAV и привести его к монофоническому PCM 16 кГц.
    try:
        with wave.open(BytesIO(data), "rb") as wav:
            rate, channels, frames = wav.getframerate(), wav.getnchannels(), wav.getnframes()
            if wav.getsampwidth() != 2 or channels not in (1, 2) or not 8000 <= rate <= 96000:
                raise ValueError("Нужен WAV PCM 16 бит, 1–2 канала, с частотой от 8 до 96 кГц.")
            if not 0 < frames <= rate * MAX_SECONDS:
                raise ValueError(f"Длительность записи должна быть больше 0 и не превышать {MAX_SECONDS} с.")
            payload = wav.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise ValueError("Файл не удалось прочитать. Загрузите WAV в формате PCM 16 бит.") from exc
    if len(payload) != frames * channels * 2:
        raise ValueError("Аудиоданные в WAV обрезаны.")

    mono = np.frombuffer(payload, dtype="<i2").reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE:
        divisor = gcd(rate, SAMPLE_RATE)
        mono = resample_poly(mono, SAMPLE_RATE // divisor, rate // divisor)
    pcm = np.rint(mono).clip(-32768, 32767).astype("<i2").tobytes()
    return pcm, frames / rate


class SpeechRecognizer:
    def __init__(self, models_dir):  # Хранить загруженные модели до завершения работы приложения.
        SetLogLevel(-1)
        self.models_dir = models_dir
        self.models = {}
        self.lock = Lock()

    def _model_for(self, language):  # Загрузить выбранную языковую модель при первом запросе.
        with self.lock:
            if language not in self.models:
                path = self.models_dir / MODELS[language]
                if not (path / "am" / "final.mdl").is_file() or not (path / "conf" / "model.conf").is_file():
                    raise FileNotFoundError(path)
                self.models[language] = Model(str(path))
            return self.models[language]

    def recognize(self, pcm, language):  # Декодировать блоки PCM и собрать окончательную расшифровку.
        recognizer = KaldiRecognizer(self._model_for(language), SAMPLE_RATE)
        results = []
        block_bytes = 8000
        for offset in range(0, len(pcm), block_bytes):
            if recognizer.AcceptWaveform(pcm[offset:offset + block_bytes]):
                results.append(json.loads(recognizer.Result())["text"])
        results.append(json.loads(recognizer.FinalResult())["text"])
        return " ".join(part for part in results if part)
