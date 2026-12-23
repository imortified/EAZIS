# Прямой перевод: словарный поиск, ограниченные грамматические правила и прозрачный подсчёт покрытия.
from time import perf_counter
from .dictionary import DictionaryManager, key
from .syntax import analyze_text


def plural(text):  # Образовать регулярное множественное число одного французского слова.
    if ' ' in text or '-' in text or text.endswith(('s', 'x', 'z')):
        return text
    if text.endswith(('eau', 'eu')):
        return text + 'x'
    return text + 's'


def person(token, tokens):  # Определить лицо и число по подлежащему английского глагола.
    owner = token
    if token['pos'] == 'AUX' and token['head_id'] is not None:
        owner = tokens[token['head_id']]
    visited = set()
    while owner['dep'] == 'conj' and owner['head_id'] is not None and owner['id'] not in visited:
        visited.add(owner['id'])
        owner = tokens[owner['head_id']]
    subjects = [item for item in tokens if item['head_id'] == owner['id'] and item['dep'] in {'nsubj', 'nsubjpass'}]
    if subjects:
        subject = subjects[0]
        pronouns = {'i': '1sg', 'you': '2pl', 'he': '3sg', 'she': '3sg', 'it': '3sg', 'we': '1pl', 'they': '3pl'}
        if subject['text'].casefold() in pronouns:
            return pronouns[subject['text'].casefold()]
        if subject['features'].get('Number') == 'Plur' or any(t['head_id'] == subject['id'] and t['dep'] == 'conj' for t in tokens):
            return '3pl'
    return '3sg'


def head_info(unit, token_map, tokens):  # Найти словарную запись и число существительного для согласования.
    head = unit['token']['head_id']
    if head is not None and unit['token']['pos'] == 'ADJ' and tokens[head]['pos'] in {'VERB', 'AUX'}:
        subjects = [t for t in tokens if t['head_id'] == head and t['dep'] in {'nsubj', 'nsubjpass'}]
        if subjects:
            head = subjects[0]['id']
    head_unit = token_map.get(head)
    return (head_unit['entry'] if head_unit else None, tokens[head]['features'].get('Number') == 'Plur' if head is not None else False)


def inflect(unit, token_map, tokens, trace):  # Применить формы словаря, род, число и настоящее время регулярных глаголов.
    entry, token = unit['entry'], unit['token']
    if entry is None:
        return
    target = entry.translation
    head_entry, head_plural = head_info(unit, token_map, tokens)
    feminine = bool(head_entry and head_entry.gender == 'f')
    if token['pos'] in {'NOUN', 'PROPN'} and token['features'].get('Number') == 'Plur':
        target = entry.forms.get('plural', plural(target))
        if target != entry.translation:
            trace.append(f'Множественное число: {entry.translation} → {target}.')
    elif token['pos'] == 'ADJ':
        if feminine:
            target = entry.forms.get('feminine', target if target.endswith('e') or ' ' in target else target + 'e')
        if head_plural:
            target = entry.forms.get('feminine_plural' if feminine else 'plural', plural(target))
        if target != entry.translation:
            trace.append(f'Согласование прилагательного: {entry.translation} → {target}.')
    elif token['dep'] in {'det', 'poss'}:
        lemma = token['lemma']
        if lemma == 'the':
            target = 'les' if head_plural else 'la' if feminine else 'le'
        elif lemma in {'a', 'an'}:
            target = 'une' if feminine else 'un'
        elif lemma in {'this', 'that', 'these', 'those'}:
            target = 'ces' if head_plural else 'cette' if feminine else 'ce'
        elif lemma in {'my', 'your', 'his', 'her', 'our', 'their'}:
            forms = {'my': ('mon', 'ma', 'mes'), 'your': ('votre', 'votre', 'vos'),
                     'his': ('son', 'sa', 'ses'), 'her': ('son', 'sa', 'ses'),
                     'our': ('notre', 'notre', 'nos'), 'their': ('leur', 'leur', 'leurs')}
            target = forms[lemma][2 if head_plural else 1 if feminine else 0]
        if target != entry.translation:
            trace.append(f'Согласование определителя: {entry.translation} → {target}.')
    elif token['pos'] in {'VERB', 'AUX'}:
        children = [item for item in tokens if item['head_id'] == token['id']]
        infinitive = any(child['lemma'] == 'to' and child['pos'] == 'PART' for child in children)
        infinitive |= any(child['lemma'] in {'can', 'must', 'will'} and child['dep'] == 'aux' for child in children)
        if token['tag'] in {'VBN', 'VBG'}:
            form_name = 'participle' if token['tag'] == 'VBN' else 'gerund'
            target = entry.forms.get(form_name, target)
            if form_name not in entry.forms:
                trace.append(f'Ограничение: для {token["text"]} нет готовой формы {form_name}; оставлена словарная форма.')
        elif not infinitive:
            tense = 'past' if token['features'].get('Tense') == 'Past' else 'present'
            form_name = f'{tense}_{person(token, tokens)}'
            if form_name in entry.forms:
                target = entry.forms[form_name]
            elif tense == 'present' and target.endswith('er') and ' ' not in target:
                endings = {'1sg': 'e', '2sg': 'es', '3sg': 'e', '1pl': 'ons', '2pl': 'ez', '3pl': 'ent'}
                target = target[:-2] + endings[person(token, tokens)]
                if person(token, tokens) == '1pl' and entry.translation.endswith('ger'):
                    target = entry.translation[:-2] + 'eons'
                if person(token, tokens) == '1pl' and entry.translation.endswith('cer'):
                    target = entry.translation[:-3] + 'çons'
            else:
                trace.append(f'Ограничение: для {token["text"]} нет правила {form_name}; оставлена словарная форма.')
        if target != entry.translation:
            trace.append(f'Форма глагола: {entry.translation} → {target}.')
    unit['target'] = target


def lexical_units(sentence, dictionary, domain):  # Подобрать наиболее длинные фразы, затем отдельные словоформы и леммы.
    tokens, units, index = sentence['tokens'], [], 0
    while index < len(tokens):
        token = tokens[index]
        if token['is_space']:
            index += 1
            continue
        entry, length, root = None, 1, token
        if token['is_word']:
            for size in range(min(5, len(tokens) - index), 0, -1):
                span = tokens[index:index + size]
                if not all(item['is_word'] for item in span):
                    continue
                roots = [item for item in span if item['head_id'] not in {t['id'] for t in span}]
                candidate_root = roots[0] if roots else span[-1]
                for variant in (' '.join(t['text'] for t in span), ' '.join(t['lemma'] for t in span)):
                    entry = dictionary.find(variant, candidate_root['pos'], domain)
                    if entry:
                        root, length = candidate_root, size
                        break
                if entry:
                    break
        units.append({'ids': list(range(index, index + length)), 'token': root, 'entry': entry,
                      'target': entry.translation if entry else token['text'],
                      'known': bool(entry), 'note': 'словарь' if entry else 'не найдено' if token['is_word'] else 'пунктуация/число'})
        index += length
    return units


def grammar(units, tokens, trace):  # Согласовать слова, переставить прилагательные и обработать простое отрицание.
    token_map = {index: unit for unit in units for index in unit['ids']}
    for unit in units:
        inflect(unit, token_map, tokens, trace)
    for unit in list(units):
        token = unit['token']
        if token['lemma'] == 'to' and token['pos'] == 'PART' and token['head_id'] is not None:
            verb = token_map.get(token['head_id'])
            if verb and verb['known'] and verb['token']['pos'] == 'VERB':
                unit.update(target='', known=True, note='правило инфинитива: to опущено')
                trace.append('Показатель английского инфинитива to опущен перед французским инфинитивом.')
        if token['lemma'] == 'do' and token['dep'] == 'aux' and token['head_id'] is not None:
            verb = token_map.get(token['head_id'])
            if verb and verb['known']:
                unit.update(target='', known=True, note='вспомогательное do опущено')
                trace.append('Вспомогательное do не переводится отдельным французским словом.')
    # Множественное дополнение без английского определителя получает французский артикль des.
    for unit in list(units):
        token = unit['token']
        children = [t for t in tokens if t['head_id'] == token['id']]
        if unit['known'] and token['pos'] == 'NOUN' and token['dep'] in {'dobj', 'obj'} and token['features'].get('Number') == 'Plur' and not any(t['dep'] in {'det', 'poss', 'nummod'} for t in children):
            index = units.index(unit)
            while index and units[index - 1]['token']['head_id'] == token['id'] and units[index - 1]['token']['pos'] == 'ADJ':
                index -= 1
            units.insert(index, {'ids': [], 'token': token, 'entry': None, 'target': 'des', 'known': True, 'note': 'неопределённый артикль'})
            trace.append('Перед множественным дополнением без определителя добавлен артикль des.')
    # Только соседнее известное прилагательное после согласования переносится за свой существительный узел.
    for unit in list(units):
        if not unit['entry'] or unit['token']['pos'] != 'ADJ' or unit['entry'].position != 'after':
            continue
        head = token_map.get(unit['token']['head_id'])
        if head and head is not unit and head['known']:
            first, second = units.index(unit), units.index(head)
            if first + 1 == second and head['token']['pos'] in {'NOUN', 'PROPN'}:
                units[first:second + 1] = [head, unit]
                trace.append(f'Прилагательное {unit["target"]} поставлено после существительного {head["target"]}.')
    for unit in list(units):
        token = unit['token']
        if token['dep'] != 'neg' or token['lemma'] not in {'not', "n't"} or not unit['known']:
            continue
        verb = token_map.get(token['head_id'])
        if verb and verb['known'] and verb is not unit:
            auxiliaries = [token_map.get(t['id']) for t in tokens if t['head_id'] == verb['token']['id'] and t['dep'] in {'aux', 'auxpass'}]
            finite = next((item for item in auxiliaries if item and item['known'] and item['target']), None)
            if finite:
                verb = finite
            units.remove(unit)
            index = units.index(verb)
            units.insert(index, {'ids': [], 'token': token, 'entry': None, 'target': 'ne', 'known': True, 'note': 'отрицание'})
            units.insert(index + 2, unit)
            unit['target'] = 'pas'
            trace.append('Простое отрицание оформлено конструкцией ne … pas вокруг глагола.')


def assemble(units, trace):  # Собрать фразу, применяя французские апострофы, слияния предлогов и пробелы.
    pieces = [{'text': unit['target'], 'known': unit['known']} for unit in units if unit['target']]
    elisions = {'le': "l'", 'la': "l'", 'de': "d'", 'je': "j'", 'ne': "n'", 'que': "qu'"}
    for index in range(len(pieces) - 2, -1, -1):
        current, following = pieces[index], pieces[index + 1]
        word = following['text'].casefold()
        if current['text'] in elisions and current['known'] and following['known'] and word[:1] in 'aeiouyàâäéèêëîïôöùûüœæh' and not word.startswith(('héros', 'haricot', 'hasard', 'haut')):
            original = current['text']
            current['text'] = elisions[original]
            trace.append(f'Элизия: {original} → {current["text"]} перед гласной или немым h.')
    index = 0
    contractions = {('de', 'le'): 'du', ('de', 'les'): 'des', ('à', 'le'): 'au', ('à', 'les'): 'aux'}
    while index + 1 < len(pieces):
        pair = pieces[index]['text'], pieces[index + 1]['text']
        if pair in contractions and pieces[index]['known'] and pieces[index + 1]['known']:
            pieces[index]['text'] = contractions[pair]
            del pieces[index + 1]
            trace.append(f'Слияние: {pair[0]} + {pair[1]} → {contractions[pair]}.')
        else:
            index += 1
    output = ''
    for piece in pieces:
        text = piece['text']
        separator = '' if not output or text[:1] in ',.)]}' or output.endswith(("'", '(', '[', '{')) else ' '
        output += separator + text
    for index, char in enumerate(output):
        if char.isalpha():
            output = output[:index] + char.upper() + output[index + 1:]
            break
    return output


def translate(text, domain, repository, nlp=None):  # Перевести текст, сохранив разбор, частоты и объяснения применённых правил.
    started = perf_counter()
    dictionary = DictionaryManager(repository)
    sentences = analyze_text(text, nlp)
    if not sentences:
        raise ValueError('Текст не содержит предложений.')
    words, total, translated = {}, 0, 0
    for sentence in sentences:
        units = lexical_units(sentence, dictionary, domain)
        trace = []
        grammar(units, sentence['tokens'], trace)
        sentence['translation'] = assemble(units, trace)
        sentence['rules'] = list(dict.fromkeys(trace))
        mapping = {index: unit for unit in units for index in unit['ids']}
        for token in sentence['tokens']:
            if not token['is_word']:
                continue
            total += 1
            unit = mapping[token['id']]
            covered = unit['known']
            translated += int(covered)
            row_key = (key(token['text']), token['lemma'], token['pos'])
            row = words.setdefault(row_key, {'word': key(token['text']), 'lemma': token['lemma'],
                'pos': token['pos'], 'pos_ru': token['pos_ru'], 'morph': token['morph'],
                'frequency': 0, 'translated_count': 0, 'variants': [], 'notes': []})
            row['frequency'] += 1
            row['translated_count'] += int(covered)
            target = unit['target'] or '∅ — грамматическое правило'
            if len(unit['ids']) > 1:
                target += f' [в составе: {unit["entry"].lemma}]'
            if target not in row['variants']:
                row['variants'].append(target)
            if unit['note'] not in row['notes']:
                row['notes'].append(unit['note'])
        for token in sentence['tokens']:
            unit = mapping.get(token['id'])
            token['translated'] = bool(unit and unit['known'])
    if not total:
        raise ValueError('Во входе нет слов с буквами. Ожидается английский текст.')
    rows = sorted(words.values(), key=lambda row: (-row['frequency'], row['word'], row['pos']))
    for row in rows:
        row['translated'] = row['translated_count'] == row['frequency']
        row['translation'] = ' / '.join(row.pop('variants'))
    return {'translation': '\n\n'.join(sentence['translation'] for sentence in sentences),
            'sentences': sentences, 'words': rows, 'total_words': total,
            'translated_words': translated, 'unknown_words': total - translated,
            'coverage': translated / total, 'elapsed_ms': (perf_counter() - started) * 1000}
