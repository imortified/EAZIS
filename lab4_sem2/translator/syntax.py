# Словари тегов и структура analyze_sentence перенесены из третьей весенней лабораторной.
from functools import lru_cache
import spacy

DEP_TRANSLATIONS = {
    "ROOT": "Корень", "nsubj": "Подлежащее", "nsubjpass": "Подлежащее (пассив)",
    "dobj": "Прямое дополнение", "obj": "Дополнение", "iobj": "Косвенное дополнение",
    "attr": "Атрибут", "amod": "Определение (прилагательное)", "nummod": "Числовое определение",
    "advmod": "Обстоятельство (наречие)", "advcl": "Придаточное обстоятельство",
    "det": "Артикль/Определитель", "poss": "Притяжательное",
    "xcomp": "Дополнение к сказуемому", "acomp": "Прилагательное сказуемое",
    "npadvmod": "Именное обстоятельство", "pobj": "Объект предлога", "prep": "Предлог",
    "pcomp": "Предложное дополнение", "relcl": "Относительное придаточное",
    "conj": "Союзная связь", "cc": "Сочинительный союз", "mark": "Маркер придаточного",
    "aux": "Вспомогательный глагол", "auxpass": "Вспомогательный (пассив)",
    "neg": "Отрицание", "compound": "Составное слово", "intj": "Междометие",
    "parataxis": "Паратаксис", "appos": "Приложение", "case": "Падеж",
    "ccomp": "Придаточное дополнительное", "acl": "Определительное придаточное",
    "clf": "Классификатор", "fixed": "Фиксированное выражение",
    "flat": "Плоская конструкция", "list": "Список",
    "dislocated": "Вынесенный элемент", "discourse": "Дискурсивный элемент",
    "expl": "Эксплетив", "csubj": "Подлежащее (придаточное)",
    "csubjpass": "Подлежащее придаточное (пассив)", "agent": "Агент",
    "dep": "Неопределённая зависимость", "obl": "Косвенное обстоятельство",
    "nmod": "Именной модификатор", "cop": "Связка", "prt": "Частица фразового глагола",
    "quantmod": "Модификатор количества", "tmod": "Временной модификатор",
    "npmod": "Именной модификатор", "oprd": "Объект предиката",
    "dative": "Дательный падеж", "predet": "Предопределитель",
    "preconj": "Предсоюз", "mwe": "Многословное выражение",
    "goeswith": "Связанное слово", "reparandum": "Исправление",
    "root": "Корень", "punct": "Пунктуация"
}

POS_TRANSLATIONS = {
    "NOUN": "существительное", "VERB": "глагол", "ADJ": "прилагательное",
    "ADV": "наречие", "PRON": "местоимение", "ADP": "предлог",
    "CCONJ": "сочинительный союз", "SCONJ": "подчинительный союз",
    "INTJ": "междометие", "DET": "определитель/артикль", "NUM": "числительное",
    "PROPN": "имя собственное", "AUX": "вспомогательный глагол",
    "PART": "частица", "SYM": "символ", "X": "прочее",
    "PUNCT": "пунктуация", "SPACE": "пробел"
}

@lru_cache(maxsize=1)
def load_pipeline():  # Один раз загрузить английскую модель анализа, без нейросетевого перевода.
    try:
        return spacy.load('en_core_web_sm', disable=['ner'])
    except OSError as exc:
        raise ValueError('Не установлена модель разбора. Выполните: python -m spacy download en_core_web_sm') from exc


def analyze_sentence(sentence_text, nlp=None):  # Построить токены, грамматические теги и зависимости, как в весенней работе.
    doc = (nlp or load_pipeline())(sentence_text)
    tokens = []
    for i, token in enumerate(doc):
        tokens.append({
            'id': i, 'text': token.text, 'lemma': token.lemma_.casefold(),
            'pos': token.pos_, 'pos_ru': POS_TRANSLATIONS.get(token.pos_, token.pos_),
            'tag': token.tag_, 'morph': str(token.morph),
            'features': token.morph.to_dict(),
            'dep': token.dep_, 'dep_ru': DEP_TRANSLATIONS.get(token.dep_, token.dep_),
            'head_id': token.head.i if token.head != token else None,
            'head_text': token.head.text if token.head != token else None,
            'is_punct': token.is_punct, 'is_space': token.is_space,
            'is_word': any(c.isalpha() for c in token.text) and not token.is_punct,
            'start': token.idx, 'end': token.idx + len(token.text),
        })
    arcs = []
    for token in doc:
        if token.dep_ != 'ROOT' and not token.is_space:
            arcs.append({'start': token.head.i, 'end': token.i, 'label': token.dep_,
                         'label_ru': DEP_TRANSLATIONS.get(token.dep_, token.dep_)})
    return {'text': sentence_text, 'tokens': tokens, 'arcs': arcs}


def analyze_text(text, nlp=None):  # Выделить предложения и разобрать каждое с локальными номерами токенов.
    pipeline = nlp or load_pipeline()
    doc = pipeline(text)
    sentences = [sent.text.strip() for sent in doc.sents if sent.text.strip()]
    if len(sentences) > 150:
        raise ValueError('Максимум 150 предложений за один перевод. Загрузите раздел статьи.')
    return [analyze_sentence(sentence, pipeline) for sentence in sentences]


def tree_layout(sentence):  # Разместить настоящее дерево зависимостей по уровням для SVG.
    tokens = sentence['tokens']
    levels = {}
    def level(index, visited=None):  # Вычислить глубину узла, сохраняя защиту от циклов в данных.
        visited = set() if visited is None else visited
        if index in visited:
            return 0
        parent = tokens[index]['head_id']
        return 0 if parent is None else 1 + level(parent, visited | {index})
    for token in tokens:
        levels.setdefault(level(token['id']), []).append(token)
    width = max(900, max((len(row) for row in levels.values()), default=1) * 170 + 40)
    nodes = []
    for depth, row in levels.items():
        for number, token in enumerate(row):
            nodes.append({**token, 'x': width / 2 + (number - (len(row) - 1) / 2) * 170,
                          'y': 42 + depth * 112})
    positions = {node['id']: node for node in nodes}
    edges = [{'source': positions[arc['start']], 'target': positions[arc['end']],
              'label': arc['label'], 'label_ru': arc['label_ru']} for arc in sentence['arcs']]
    return {'nodes': nodes, 'edges': edges, 'width': width,
            'height': max(190, (max(levels, default=0) + 1) * 112 + 10)}
