import argparse
import json
from pathlib import Path
from time import perf_counter

from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from commands import LANGUAGES, OPERATIONS, PHRASES, decide
from recognition import MAX_SECONDS, MAX_WAV_BYTES, SpeechRecognizer, decode_wav

ROOT = Path(__file__).resolve().parent
DEMO_FILES = {**{f"fr-{name}": f"fr-{name}.wav" for name in OPERATIONS},
              "en-words": "en-words.wav", "fr-essay": "fr-essay.wav"}


def create_app():  # Создать приложение и загрузить корпус сочинений.
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=MAX_WAV_BYTES + 32_000,
                      TRUSTED_HOSTS=["127.0.0.1", "localhost"])
    essays = json.loads((ROOT / "data" / "essays.json").read_text(encoding="utf-8"))
    recognizer = SpeechRecognizer(ROOT / "data" / "models")

    @app.get("/")
    def index():  # Показать выбор языка, операции и окно сочинения.
        return render_template("index.html", languages=LANGUAGES, operations=OPERATIONS,
                               phrases=PHRASES, essays=essays, max_seconds=MAX_SECONDS,
                               max_bytes=MAX_WAV_BYTES)

    @app.get("/demo/<sample>")
    def demo(sample):  # Отдать WAV только из списка учебных примеров.
        filename = DEMO_FILES.get(sample)
        if filename is None:
            return jsonify(error="Аудиопример не найден."), 404
        return send_from_directory(ROOT / "data" / "demo", filename, mimetype="audio/wav")

    @app.post("/api/recognize")
    def recognize():  # Распознать речь и определить нужную операцию.
        language = request.form.get("language")
        if language not in LANGUAGES:
            return jsonify(error="Выберите французский или английский язык."), 400
        try:
            enabled = json.loads(request.form.get("enabled", "null"))
        except ValueError:
            enabled = None
        if not isinstance(enabled, list) or not all(isinstance(item, str) and item in OPERATIONS for item in enabled):
            return jsonify(error="Передайте список включённых операций."), 400

        audio = request.files.get("audio")
        if audio is None:
            return jsonify(error="Запишите команду или загрузите WAV."), 400
        data = audio.read(MAX_WAV_BYTES + 1)
        if len(data) > MAX_WAV_BYTES:
            return jsonify(error="Файл слишком большой."), 413
        try:
            pcm, duration = decode_wav(data)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400

        start = perf_counter()
        try:
            transcript = recognizer.recognize(pcm, language)
        except FileNotFoundError:
            return jsonify(error="Модель выбранного языка отсутствует. Установите её по инструкции в README."), 503
        except Exception:
            app.logger.exception("Ошибка распознавания речи")
            return jsonify(error="Распознавание не удалось. Проверьте файлы модели."), 500
        status, operation, message = decide(transcript, language, enabled)
        return jsonify(transcript=transcript, status=status, operation=operation,
                       message=message, duration=round(duration, 3),
                       elapsed=round(perf_counter() - start, 3))

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):  # Объяснить ограничения при превышении размера запроса.
        return jsonify(error="Запись слишком большая. Используйте короткий PCM WAV."), 413

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Распознавание речи. Лабораторная № 9.")
    parser.add_argument("--port", type=int, default=5009, help="Порт локального сайта")
    args = parser.parse_args()
    create_app().run(host="127.0.0.1", port=args.port)
