# Веб-интерфейс переводчика EN → FR, вариант 11: словарь, правила, частоты и дерево.
from io import BytesIO
from pathlib import Path
import argparse
import hmac
import json
import secrets
from flask import Flask, abort, flash, redirect, render_template, request, send_file, session, url_for
from translator.dictionary import DictionaryManager, FORM_FIELDS, seed_dictionary, validate_entry
from translator.engine import translate
from translator.importing import read_upload, validate_text
from translator.storage import Repository, DOMAINS, ENTRY_DOMAINS
from translator.syntax import POS_TRANSLATIONS, load_pipeline, tree_layout
from translator.neural import model_available, translate_neural

ROOT = Path(__file__).resolve().parent
METHODS = {'dictionary': 'Словарь и правила', 'neural': 'MarianMT — нейросетевой перевод'}


def create_app(test_config=None):  # Создать приложение и подставить отдельную базу при автоматических проверках.
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secrets.token_hex(32), DATABASE=str(ROOT / 'data/lab4.db'), MAX_CONTENT_LENGTH=10 * 1024 * 1024)
    if test_config:
        app.config.update(test_config)
    repository = Repository(app.config['DATABASE'])
    seed_dictionary(repository, ROOT / 'data/lexicon.json')
    app.extensions['repository'] = repository
    try:
        pipeline = app.config.get('NLP') or load_pipeline()
        model_error = None
    except ValueError as exc:
        pipeline, model_error = None, str(exc)
    examples_path = ROOT / 'data/examples/manifest.json'
    examples = json.loads(examples_path.read_text(encoding='utf-8')) if examples_path.exists() else []

    @app.context_processor
    def common():  # Передать подписи областей, частей речи и защитный токен во все формы.
        if 'csrf' not in session:
            session['csrf'] = secrets.token_hex(24)
        return {'domains': DOMAINS, 'entry_domains': ENTRY_DOMAINS, 'parts': POS_TRANSLATIONS,
                'csrf_token': session['csrf'], 'model_error': model_error, 'form_fields': FORM_FIELDS,
                'methods': METHODS, 'neural_ready': model_available()}

    @app.before_request
    def protect_forms():  # Разрешать изменение локальной базы только из форм открытой сессии.
        if request.method == 'POST' and not app.config.get('TESTING'):
            expected, supplied = session.get('csrf', ''), request.form.get('csrf', '')
            if not expected or not hmac.compare_digest(expected.encode(), supplied.encode()):
                abort(400, 'Форма устарела. Обновите страницу и повторите действие.')

    def saved_or_404(translation_id):  # Получить сохранённый перевод либо вернуть ошибку 404.
        saved = repository.translation(translation_id)
        if saved is None:
            abort(404)
        return saved

    def entry_or_404(entry_id):  # Найти редактируемую запись словаря.
        item = next((row for row in repository.entries() if row['id'] == entry_id), None)
        if item is None:
            abort(404)
        return item

    def import_message(result):  # Сформировать отчёт об автоматическом пополнении и исправлении словаря.
        return f'Добавлено: {result["added"]}; исправлено: {result["updated"]}; без изменения: {result["skipped"]}.'

    def perform_translation(text, domain, method):  # Выбрать метод, сохраняя словарный режим для старых форм и результатов.
        if method not in METHODS:
            raise ValueError('Выберите один из двух методов перевода.')
        result = translate_neural(text, domain, repository, pipeline) if method == 'neural' else translate(text, domain, repository, pipeline)
        result['method'] = method
        return result

    @app.get('/')
    def index():  # Показать ввод текста, готовые примеры и историю переводов.
        selected = next((item for item in examples if item['id'] == request.args.get('example')), None)
        sample = (ROOT / 'data/examples' / selected['file']).read_text(encoding='utf-8') if selected else ''
        return render_template('index.html', examples=examples, selected=selected, sample=sample, history=repository.history())

    @app.post('/translate')
    def translate_document():  # Прочитать вход, выполнить выбранный перевод и сохранить результат.
        try:
            if pipeline is None:
                raise ValueError(model_error)
            domain = request.form.get('domain', '')
            if domain not in DOMAINS:
                raise ValueError('Выберите медицину или художественную критику.')
            file = request.files.get('file')
            if file and file.filename:
                text = read_upload(file.filename, file.read())
                fallback = Path(file.filename).stem
            else:
                text, fallback = validate_text(request.form.get('text', '')), 'Новый перевод'
            title = request.form.get('title', '').strip()[:160] or fallback
            revision = repository.revision()
            result = perform_translation(text, domain, request.form.get('method', 'dictionary'))
            translation_id = repository.save_translation(title, domain, text, result, revision)
            return redirect(url_for('translation_view', translation_id=translation_id))
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('index'))

    @app.get('/translations/<int:translation_id>')
    def translation_view(translation_id):  # Показать перевод, частотную таблицу и дерево выбранного предложения.
        saved = saved_or_404(translation_id)
        try:
            selected = int(request.args.get('sentence', '0'))
        except ValueError:
            selected = 0
        sentences = saved['result']['sentences']
        selected = min(max(0, selected), len(sentences) - 1)
        sentence = sentences[selected]
        return render_template('translation.html', saved=saved, result=saved['result'], selected=selected,
                               sentence=sentence, tree=tree_layout(sentence))

    @app.post('/translations/<int:translation_id>/repeat')
    def repeat_translation(translation_id):  # Перевести исходный текст с текущим словарём, сохранив прежний снимок.
        saved = saved_or_404(translation_id)
        try:
            if pipeline is None:
                raise ValueError(model_error)
            revision = repository.revision()
            result = perform_translation(saved['source_text'], saved['domain'], saved['result'].get('method', 'dictionary'))
            new_id = repository.save_translation(saved['title'], saved['domain'], saved['source_text'], result, revision)
            return redirect(url_for('translation_view', translation_id=new_id))
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('translation_view', translation_id=translation_id))

    @app.post('/translations/<int:translation_id>/collect')
    def collect_unknown(translation_id):  # Автоматически добавить неизвестные леммы как записи с пустым переводом.
        saved = saved_or_404(translation_id)
        result = DictionaryManager(repository).collect_unknown(saved['result'], saved['domain'])
        flash(import_message(result) + ' Новые записи ожидают французского перевода.', 'ok')
        return redirect(url_for('dictionary_page', pending='1'))

    @app.get('/translations/<int:translation_id>/export.txt')
    def export_translation(translation_id):  # Сохранить перевод и частотную таблицу в одном Unicode TXT.
        saved = saved_or_404(translation_id)
        result = saved['result']
        neural = result.get('method') == 'neural'
        lines = [saved['title'], 'EN → FR · ' + DOMAINS[saved['domain']],
                 'Метод: ' + METHODS[result.get('method', 'dictionary')],
                 f'Слов в исходнике: {result["total_words"]}; покрыто словарём/правилами: {result["translated_words"]}; нет в словаре: {result["unknown_words"]}',
                 f'Словарное покрытие: {result["coverage"]:.1%}. Покрытие не является оценкой качества.',
                 '', 'ИСХОДНЫЙ ТЕКСТ', saved['source_text'], '', 'ПЕРЕВОД', result['translation'], '',
                 'ЧАСТОТНЫЙ СЛОВАРЬ', 'Слово\tЛемма\tСловарный перевод\tЧастота\tПокрыто словарём\tPOS\tЧасть речи\tГрамматика']
        if neural:
            lines[5:5] = [f'Предложений переведено MarianMT: {result["translated_sentences"]}.',
                          'Таблица содержит словарные соответствия исходных слов, а не выравнивание слов нейросетевого перевода.']
        for row in result['words']:
            lines.append('\t'.join(str(value) for value in [row['word'], row['lemma'], row['translation'], row['frequency'],
                         f'{row["translated_count"]}/{row["frequency"]}', row['pos'], row['pos_ru'], row['morph']]))
        if neural:
            lines.extend(['', 'СЛОВАРНЫЙ ВАРИАНТ ДЛЯ СРАВНЕНИЯ', result['dictionary_translation']])
        return send_file(BytesIO('\n'.join(lines).encode('utf-8-sig')), mimetype='text/plain', as_attachment=True,
                         download_name=f'translation_{translation_id}.txt')

    @app.get('/dictionary')
    def dictionary_page():  # Показать поиск и фильтры редактируемого словаря.
        manager = DictionaryManager(repository)
        query, domain, pending = request.args.get('q', ''), request.args.get('domain', ''), request.args.get('pending') == '1'
        entries = [entry for entry in manager.search(query) if (not domain or entry.domain == domain) and (not pending or not entry.translation)]
        return render_template('dictionary.html', entries=entries, total=len(manager.current_dictionary.lexemes),
                               query=query, domain=domain, pending=pending)

    @app.post('/dictionary/add')
    def add_entry():  # Вручную добавить или исправить перевод с известным ключом.
        try:
            result = DictionaryManager(repository).add_lexeme_manual(request.form)
            flash(import_message(result), 'ok')
        except ValueError as exc:
            flash(str(exc), 'error')
        return redirect(url_for('dictionary_page'))

    @app.route('/dictionary/<int:entry_id>', methods=['GET', 'POST'])
    def edit_entry(entry_id):  # Отредактировать перевод, род и готовые французские формы.
        entry = entry_or_404(entry_id)
        if request.method == 'POST':
            try:
                values = request.form.to_dict()
                values['forms'] = entry['forms'] if values.get('translation', '').strip() == entry['translation'] else {}
                # При смене базового перевода старые неизменённые формы не переносятся к новому слову.
                if values.get('translation', '').strip() != entry['translation']:
                    for name in FORM_FIELDS:
                        if values.get(name, '') == entry['forms'].get(name, ''):
                            values.pop(name, None)
                repository.update_entry(entry_id, validate_entry(values))
                flash('Запись обновлена. Сохранённые переводы можно пересчитать.', 'ok')
                return redirect(url_for('dictionary_page', q=values['lemma']))
            except ValueError as exc:
                flash(str(exc), 'error')
        return render_template('entry.html', entry=entry)

    @app.post('/dictionary/<int:entry_id>/delete')
    def delete_entry(entry_id):  # Удалить запись по явному действию пользователя.
        entry_or_404(entry_id)
        repository.delete_entry(entry_id)
        flash('Запись удалена.', 'ok')
        return redirect(url_for('dictionary_page'))

    @app.post('/dictionary/import')
    def import_dictionary():  # Автоматически пополнить и при разрешении исправить словарь из CSV.
        try:
            file = request.files.get('file')
            if not file or not file.filename:
                raise ValueError('Выберите CSV-файл словаря.')
            result = DictionaryManager(repository).import_csv(file.read(), request.form.get('overwrite') == '1')
            flash(import_message(result), 'ok')
        except ValueError as exc:
            flash(str(exc), 'error')
        return redirect(url_for('dictionary_page'))

    @app.get('/dictionary/export.csv')
    def export_dictionary():  # Выгрузить словарь вместе с готовыми формами для последующего исправления и импорта.
        text = DictionaryManager(repository).export_csv()
        return send_file(BytesIO(text.encode('utf-8-sig')), mimetype='text/csv', as_attachment=True, download_name='dictionary_en_fr.csv')

    @app.get('/help')
    def help_page():  # Объяснить алгоритм, переиспользование весенних работ и ограничения правил.
        return render_template('help.html')

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def error_page(error):  # Показать сообщение вместо технической страницы ошибки.
        messages = {400: 'Запрос не принят. Обновите форму и повторите действие.',
                    404: 'Страница или запись не найдена.', 413: 'Общий размер загрузки превышает 10 МиБ.'}
        return render_template('error.html', message=messages.get(error.code, 'Ошибка запроса.')), error.code

    return app


if __name__ == '__main__':  # Запустить локальный сервер; остановка выполняется сочетанием Ctrl+C.
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=5004)
    args = parser.parse_args()
    create_app().run(host='127.0.0.1', port=args.port, debug=False)
