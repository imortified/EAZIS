# Управление словарём адаптировано из DictionaryManager первой весенней лабораторной.
from io import StringIO
import csv
import json
import re
from .models import Dictionary, Lexeme
from .storage import ENTRY_DOMAINS
from .syntax import POS_TRANSLATIONS

POSITIONS = {'before': 'Перед существительным', 'after': 'После существительного'}
FORM_FIELDS = ['plural', 'feminine', 'feminine_plural', 'participle', 'gerund'] + [f'{tense}_{person}' for tense in ('present', 'past') for person in ('1sg', '2sg', '3sg', '1pl', '2pl', '3pl')]
CSV_FIELDS = ['lemma', 'translation', 'pos', 'domain', 'gender', 'position', *FORM_FIELDS]


def key(text):  # Привести словарный ключ к единому регистру, пробелам и апострофам.
    return ' '.join(text.casefold().replace('’', "'").split())


def validate_entry(data):  # Проверить запись до изменения базы; пустой перевод означает незаполненную запись.
    lemma = key(str(data.get('lemma', '')))
    if not lemma or len(lemma) > 120 or not re.fullmatch(r"['\wÀ-ÿ’-]+(?: ['\wÀ-ÿ’-]+){0,4}", lemma) or not any(c.isalpha() for c in lemma):
        raise ValueError('Лемма: от одного до пяти слов, без служебных символов, до 120 знаков.')
    translation = str(data.get('translation', '')).strip()
    if len(translation) > 200 or any(ord(c) < 32 for c in translation):
        raise ValueError('Перевод: одна строка, максимум 200 знаков.')
    pos = str(data.get('pos', '*')).upper()
    domain = str(data.get('domain', 'general'))
    gender = str(data.get('gender', ''))
    position = str(data.get('position', 'after')) or 'after'
    if pos not in {*POS_TRANSLATIONS, '*'} or domain not in ENTRY_DOMAINS:
        raise ValueError('Неизвестная часть речи или предметная область.')
    if gender not in {'', 'm', 'f'} or position not in POSITIONS:
        raise ValueError('Недопустимый род или положение прилагательного.')
    forms = dict(data.get('forms') or {})
    for name in FORM_FIELDS:
        if name in data:
            value = str(data.get(name, '')).strip()
            if value:
                forms[name] = value
            else:
                forms.pop(name, None)
    if any(not isinstance(value, str) or len(value) > 200 or any(ord(c) < 32 for c in value) for value in forms.values()):
        raise ValueError('Готовые формы должны быть однострочным текстом до 200 знаков.')
    return {'lemma': lemma, 'translation': translation, 'pos': pos, 'domain': domain,
            'gender': gender, 'position': position, 'forms': forms}


class DictionaryManager:  # Загрузить объекты весеннего словаря из SQLite и подобрать перевод по контексту.
    def __init__(self, repository):  # Создать снимок записей для одного согласованного расчёта.
        self.repository = repository
        self.current_dictionary = Dictionary()
        self.index = {}
        for item in repository.entries():
            lexeme = Lexeme.from_dict(item)
            self.current_dictionary.add_lexeme(lexeme)
            self.index.setdefault(lexeme.lemma, []).append(lexeme)

    def find(self, source, pos, domain):  # Предпочесть словарь области общему и точную часть речи универсальной.
        candidates = [entry for entry in self.index.get(key(source), [])
                      if entry.translation and entry.domain in {'general', domain} and entry.pos in {'*', pos}]
        return min(candidates, key=lambda entry: (entry.domain != domain, entry.pos != pos, entry.id)) if candidates else None

    def search(self, query='', pos_filter=None):  # Использовать поиск по лексемам из первой весенней работы.
        return self.current_dictionary.search(query, pos_filter)

    def add_lexeme_manual(self, data):  # Добавить или исправить одну проверенную запись.
        return self.repository.upsert_entries([validate_entry(data)])

    def collect_unknown(self, result, domain):  # Автоматически создать незаполненные записи для неизвестных лемм.
        entries = {}
        for row in result['words']:
            if row['translated']:
                continue
            item = validate_entry({'lemma': row['lemma'], 'pos': row['pos'], 'domain': domain})
            entries[item['lemma'], item['pos']] = item
        return self.repository.upsert_entries(list(entries.values()), overwrite=False)

    def import_csv(self, raw, overwrite=True):  # Проверить весь CSV и только потом атомарно пополнить или исправить словарь.
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError('CSV должен быть не больше 2 МиБ.')
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('Сохраните CSV в UTF-8.') from exc
        if not text.strip():
            raise ValueError('CSV не содержит записей.')
        delimiter = ';' if ';' in text.splitlines()[0] else ','
        reader = csv.DictReader(StringIO(text), delimiter=delimiter)
        if not reader.fieldnames or not {'lemma', 'translation', 'pos', 'domain'} <= set(reader.fieldnames):
            raise ValueError('CSV должен содержать колонки lemma, translation, pos, domain.')
        entries = []
        for number, row in enumerate(reader, 2):
            if number > 2001:
                raise ValueError('За один импорт допускается не более 2000 записей.')
            try:
                # Дополнительные готовые формы существующей записи сохраняются при исправлении CSV.
                old = next((entry for entry in self.index.get(key(row.get('lemma', '')), [])
                            if entry.pos == row.get('pos', '').upper() and entry.domain == row.get('domain')), None)
                entries.append(validate_entry({**row, 'forms': dict(old.forms) if old else {}}))
            except (ValueError, TypeError) as exc:
                raise ValueError(f'Строка CSV {number}: {exc}') from exc
        if not entries:
            raise ValueError('CSV не содержит записей.')
        return self.repository.upsert_entries(entries, overwrite)

    def export_csv(self):  # Выгрузить редактируемые колонки словаря в CSV для автоматического повторного импорта.
        stream = StringIO()
        writer = csv.DictWriter(stream, CSV_FIELDS)
        writer.writeheader()
        for entry in self.current_dictionary.get_all_lexemes():
            writer.writerow({'lemma': entry.lemma, 'translation': entry.translation, 'pos': entry.pos,
                             'domain': entry.domain, 'gender': entry.gender, 'position': entry.position,
                             **{name: entry.forms.get(name, '') for name in FORM_FIELDS}})
        return stream.getvalue()


def seed_dictionary(repository, path):  # Один раз добавить комплектные переводы, сохраняя последующие правки пользователя.
    if repository.seeded():
        return
    data = json.loads(path.read_text(encoding='utf-8'))
    repository.upsert_entries([validate_entry(item) for item in data['entries']], overwrite=False)
    repository.seeded('1')
