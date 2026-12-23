# SQLite: редактируемый словарь и неизменяемые снимки выполненных переводов.
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3

DOMAINS = {'medicine': 'Медицина', 'art': 'Художественная критика'}
ENTRY_DOMAINS = {'general': 'Общий словарь', **DOMAINS}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS dictionary(
 id INTEGER PRIMARY KEY, lemma TEXT NOT NULL, pos TEXT NOT NULL,
 translation TEXT NOT NULL DEFAULT '', domain TEXT NOT NULL,
 gender TEXT NOT NULL DEFAULT '', position TEXT NOT NULL DEFAULT 'after',
 forms_json TEXT NOT NULL DEFAULT '{}', updated TEXT NOT NULL,
 UNIQUE(lemma,pos,domain));
CREATE TABLE IF NOT EXISTS translations(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, domain TEXT NOT NULL,
 source_text TEXT NOT NULL, result_json TEXT NOT NULL,
 dictionary_revision INTEGER NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''


def now():  # Записать время в UTC с точностью до секунды.
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class Repository:  # Скрыть SQL-запросы за операциями со словарём и переводами.
    def __init__(self, path):  # Создать каталог базы и отсутствующие таблицы.
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            connection.execute("INSERT OR IGNORE INTO metadata VALUES('dictionary_revision','0')")

    @contextmanager
    def connect(self):  # Сохранить успешную транзакцию, откатить ошибочную и закрыть соединение.
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def revision(self):  # Прочитать номер редакции словаря.
        with self.connect() as connection:
            return int(connection.execute("SELECT value FROM metadata WHERE key='dictionary_revision'").fetchone()[0])

    def entries(self):  # Прочитать записи и восстановить словари готовых французских форм.
        with self.connect() as connection:
            rows = connection.execute('SELECT * FROM dictionary ORDER BY lemma,domain,pos').fetchall()
        values = []
        for row in rows:
            item = dict(row)
            item['forms'] = json.loads(item.pop('forms_json'))
            values.append(item)
        return values

    def upsert_entries(self, entries, overwrite=True):  # Атомарно добавить записи или исправить существующие переводы.
        added = updated = skipped = 0
        with self.connect() as connection:
            for item in entries:
                old = connection.execute('SELECT * FROM dictionary WHERE lemma=? AND pos=? AND domain=?',
                                         (item['lemma'], item['pos'], item['domain'])).fetchone()
                if old and (not overwrite or (old['translation'] and not item['translation'])):
                    skipped += 1
                    continue
                values = (item['translation'], item['gender'], item['position'], json.dumps(item['forms'], ensure_ascii=False))
                if old:
                    if values == (old['translation'], old['gender'], old['position'], old['forms_json']):
                        skipped += 1
                        continue
                    connection.execute('UPDATE dictionary SET translation=?,gender=?,position=?,forms_json=?,updated=? WHERE id=?', (*values, now(), old['id']))
                    updated += 1
                else:
                    connection.execute('INSERT INTO dictionary(lemma,pos,domain,translation,gender,position,forms_json,updated) VALUES(?,?,?,?,?,?,?,?)',
                                       (item['lemma'], item['pos'], item['domain'], *values, now()))
                    added += 1
            if added or updated:
                connection.execute("UPDATE metadata SET value=CAST(value AS INTEGER)+1 WHERE key='dictionary_revision'")
        return {'added': added, 'updated': updated, 'skipped': skipped}

    def update_entry(self, entry_id, item):  # Изменить существующую запись, включая её лемму и область.
        with self.connect() as connection:
            if not connection.execute('SELECT 1 FROM dictionary WHERE id=?', (entry_id,)).fetchone():
                raise ValueError('Запись словаря не найдена.')
            try:
                connection.execute('UPDATE dictionary SET lemma=?,pos=?,translation=?,domain=?,gender=?,position=?,forms_json=?,updated=? WHERE id=?',
                    (item['lemma'], item['pos'], item['translation'], item['domain'], item['gender'], item['position'], json.dumps(item['forms'], ensure_ascii=False), now(), entry_id))
            except sqlite3.IntegrityError as exc:
                raise ValueError('Запись с этой леммой, частью речи и областью уже есть.') from exc
            connection.execute("UPDATE metadata SET value=CAST(value AS INTEGER)+1 WHERE key='dictionary_revision'")

    def delete_entry(self, entry_id):  # Удалить запись словаря и изменить его редакцию.
        with self.connect() as connection:
            deleted = connection.execute('DELETE FROM dictionary WHERE id=?', (entry_id,)).rowcount
            if deleted:
                connection.execute("UPDATE metadata SET value=CAST(value AS INTEGER)+1 WHERE key='dictionary_revision'")
            return bool(deleted)

    def save_translation(self, title, domain, text, result, revision):  # Сохранить результат вместе с использованной редакцией словаря.
        with self.connect() as connection:
            cursor = connection.execute('INSERT INTO translations(title,domain,source_text,result_json,dictionary_revision,created) VALUES(?,?,?,?,?,?)',
                (title, domain, text, json.dumps(result, ensure_ascii=False), revision, now()))
            return cursor.lastrowid

    def translation(self, translation_id):  # Прочитать перевод и проверить, менялся ли после него словарь.
        with self.connect() as connection:
            row = connection.execute('SELECT * FROM translations WHERE id=?', (translation_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item['result'] = json.loads(item.pop('result_json'))
        item['stale'] = item['dictionary_revision'] != self.revision()
        return item

    def history(self):  # Показать последние 50 переводов без тяжёлых JSON-данных.
        with self.connect() as connection:
            return [dict(row) for row in connection.execute('SELECT id,title,domain,created FROM translations ORDER BY id DESC LIMIT 50')]

    def seeded(self, value=None):  # Прочитать или установить отметку первоначального заполнения словаря.
        with self.connect() as connection:
            if value is not None:
                connection.execute("INSERT OR REPLACE INTO metadata VALUES('seeded',?)", (value,))
            row = connection.execute("SELECT value FROM metadata WHERE key='seeded'").fetchone()
            return row[0] if row else None
