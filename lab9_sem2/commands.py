import re
import unicodedata

LANGUAGES = {"fr": "Французский", "en": "Английский"}
OPERATIONS = {
    "prince": "Открыть «Маленького принца»",
    "hugo": "Открыть «Отверженных»",
    "moliere": "Открыть «Мнимого больного»",
    "intro": "Показать вступление",
    "words": "Посчитать слова",
}

# Первые фразы отображаются в интерфейсе. Остальные — допустимые варианты команды.
PHRASES = {
    "fr": {
        "prince": ("Ouvre le petit prince", "Ouvrir le petit prince", "Ouvre Le Petit-Prince"),
        "hugo": ("Ouvre les misérables", "Ouvrir les misérables"),
        "moliere": ("Ouvre le malade imaginaire", "Ouvrir le malade imaginaire"),
        "intro": ("Montre l’introduction", "Montrez l’introduction", "Afficher l’introduction"),
        "words": ("Calcule le nombre de mots", "Donne le nombre de mots", "Compter les mots", "Comptez les mots"),
    },
    "en": {
        "prince": ("Open the little prince", "Show the little prince"),
        "hugo": ("Open Hugo's essay", "Open Hugo", "Open Victor Hugo"),
        "moliere": ("Open the imaginary invalid", "Show the imaginary invalid"),
        "intro": ("Show the introduction", "Read the introduction"),
        "words": ("Calculate the word count", "Count the words", "Count words", "Tell me the number of words"),
    },
}


def normalize(text):  # Свести регистр, диакритику, апострофы и дефисы к единой форме.
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe").replace("æ", "ae"))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    words = re.findall(r"[a-z0-9]+", plain)
    return " ".join(words)


LOOKUP = {
    language: {normalize(phrase): operation for operation, phrases in operations.items() for phrase in phrases}
    for language, operations in PHRASES.items()
}


def decide(transcript, language, enabled):  # Выполнению подлежит только целиком совпавшая и включённая команда.
    if not transcript:
        return "no_speech", None, "Речь не распознана."
    operation = LOOKUP[language].get(normalize(transcript))
    if operation is None:
        return "unknown", None, "Речь распознана, совпадений со списком команд нет."
    if operation not in enabled:
        return "disabled", None, "Команда распознана, но её операция отключена."
    return "matched", operation, OPERATIONS[operation]
