# Лабораторная работа 4 — вариант 11

Веб-приложение для перевода с английского на французский. Режимы перевода — словарь и правила, MarianMT.

## Запуск в Windows

Выполните из этой папки с Python 3.13 x64:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B docs\scripts\download_model.py
.\.venv\Scripts\python.exe -B app.py
```

Откройте [http://127.0.0.1:5004](http://127.0.0.1:5004).
Установщик скачивает модель [Helsinki-NLP/opus-mt-en-fr](https://huggingface.co/Helsinki-NLP/opus-mt-en-fr) для MarianMT.
Для работы только со словарём и правилами достаточно установить зависимости и запустить приложение.
Рабочая база SQLite создаётся автоматически из `data/lexicon.json`.
