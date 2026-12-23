# Адаптация классов WordForm, Lexeme и Dictionary из первой весенней лабораторной.
from dataclasses import dataclass, field, asdict


@dataclass
class WordForm:  # Готовая форма французского слова и её грамматическая метка.
    ending: str = ''
    gram_info: str = ''
    form: str = ''

    def to_dict(self):  # Представить словоформу обычным словарём.
        return asdict(self)

    @classmethod
    def from_dict(cls, data):  # Восстановить словоформу из сохранённых данных.
        return cls(**{key: data.get(key, '') for key in ('ending', 'gram_info', 'form')})


@dataclass
class Lexeme:  # Английская лемма, её французский эквивалент и параметры согласования.
    lemma: str
    pos: str
    translation: str = ''
    domain: str = 'general'
    gender: str = ''
    position: str = 'after'
    forms: dict = field(default_factory=dict)
    id: int | None = None
    wordforms: list = field(default_factory=list)

    def add_wordform(self, ending, gram_info, form=''):  # Добавить словоформу, сохранив интерфейс весеннего класса.
        self.wordforms.append(WordForm(ending, gram_info, form))

    def remove_wordform(self, index):  # Удалить словоформу по её номеру.
        if 0 <= index < len(self.wordforms):
            del self.wordforms[index]

    def to_dict(self):  # Подготовить запись к сохранению и выгрузке словаря.
        return asdict(self)

    @classmethod
    def from_dict(cls, data):  # Собрать объект лексемы из строки SQLite или импортированных данных.
        values = {key: data[key] for key in ('lemma', 'pos', 'translation', 'domain', 'gender', 'position', 'forms', 'id') if key in data}
        lexeme = cls(**values)
        lexeme.wordforms = [WordForm.from_dict(item) for item in data.get('wordforms', [])]
        return lexeme


class Dictionary:  # Коллекция лексем; операции добавления, поиска и фильтрации перенесены из весенней работы.
    def __init__(self, name='Словарь EN → FR'):  # Создать пустую коллекцию лексем.
        self.name = name
        self.lexemes = {}

    def add_lexeme(self, lexeme):  # Добавить запись по идентификатору базы.
        self.lexemes[lexeme.id] = lexeme

    def get_lexeme(self, lexeme_id):  # Найти лексему по идентификатору.
        return self.lexemes.get(lexeme_id)

    def remove_lexeme(self, lexeme_id):  # Удалить запись из коллекции в памяти.
        self.lexemes.pop(lexeme_id, None)

    def get_all_lexemes(self, sort_by='alphabet'):  # Получить записи в алфавитном порядке.
        values = list(self.lexemes.values())
        return sorted(values, key=lambda item: item.lemma) if sort_by == 'alphabet' else values

    def search(self, query, pos_filter=None):  # Найти записи по фрагменту английской леммы или французского перевода.
        query = query.casefold()
        return [item for item in self.get_all_lexemes() if (query in item.lemma.casefold() or query in item.translation.casefold()) and (not pos_filter or item.pos == pos_filter)]

    def filter_by_pos(self, pos):  # Отфильтровать словарь по части речи.
        return [item for item in self.get_all_lexemes() if item.pos == pos]
