import argparse
import io
import json
from pathlib import Path
from time import perf_counter

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge

from synthesis import DEFAULTS, LIMITS, MAX_TEXT_LENGTH, SPEAKERS, NoSpeechError, SpeechSynthesizer, read_request

ROOT = Path(__file__).resolve().parent


def create_app():  # Создать страницы и обработчик локального синтеза.
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=64_000, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
    examples = json.loads((ROOT / "data" / "examples.json").read_text(encoding="utf-8"))
    engine = SpeechSynthesizer(ROOT / "data" / "voices" / "fr_FR-upmc-medium.onnx")

    @app.get("/")
    def index():  # Показать редактор, настройки и учебные тексты.
        return render_template("index.html", examples=examples, speakers=SPEAKERS,
                               limits=LIMITS, defaults=DEFAULTS, max_length=MAX_TEXT_LENGTH)

    @app.post("/api/synthesize")
    def synthesize():  # Проверить запрос, получить WAV и передать его проигрывателю.
        try:
            text, speaker, speed, volume, pause = read_request(request.get_json(silent=True))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400

        started = perf_counter()
        try:
            sound = engine.render(text, speaker, speed, volume, pause)
        except FileNotFoundError:
            return jsonify(error="Французская модель отсутствует. Установите её по инструкции в README."), 503
        except NoSpeechError as exc:
            return jsonify(error=str(exc)), 422
        except Exception:
            app.logger.exception("Ошибка синтеза речи")
            return jsonify(error="Синтез не удался. Проверьте модель и повторите запрос."), 500

        response = send_file(io.BytesIO(sound.data), mimetype="audio/wav",
                             download_name="lecture-fr.wav", conditional=False)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Audio-Duration"] = f"{sound.duration:.3f}"
        response.headers["X-Generation-Time"] = f"{perf_counter() - started:.3f}"
        response.headers["X-Sentence-Count"] = str(sound.chunks)
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):  # Вернуть понятное сообщение при слишком большом запросе.
        return jsonify(error="Запрос слишком большой. Сократите текст."), 413

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Синтез французской речи. Лабораторная № 8.")
    parser.add_argument("--port", type=int, default=5008, help="Порт локального сайта")
    args = parser.parse_args()
    create_app().run(host="127.0.0.1", port=args.port)
