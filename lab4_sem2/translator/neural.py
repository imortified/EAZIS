# Локальный нейросетевой перевод EN → FR; словарный вариант сохраняется для сравнения.
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import perf_counter
from .engine import translate

MODEL_ID = 'Helsinki-NLP/opus-mt-en-fr'
MODEL_PATH = Path(__file__).resolve().parents[1] / 'data/models/opus-mt-en-fr'
MODEL_FILES = ('config.json', 'model.safetensors', 'source.spm', 'target.spm', 'vocab.json', 'tokenizer_config.json')
INFERENCE_LOCK = Lock()


def model_available(path=MODEL_PATH):  # Проверить наличие локальных весов без загрузки PyTorch и обращения в сеть.
    return all((Path(path) / name).is_file() for name in MODEL_FILES)


@lru_cache(maxsize=1)
def load_model():  # Лениво загрузить только локальную модель и сохранить её в памяти процесса.
    if not model_available():
        raise ValueError('Модель MarianMT не установлена. Выполните: .venv\\Scripts\\python.exe -B docs\\scripts\\download_model.py')
    try:
        import torch
        from transformers import MarianMTModel, MarianTokenizer
        torch.set_num_threads(4)
        tokenizer = MarianTokenizer.from_pretrained(str(MODEL_PATH), local_files_only=True)
        model = MarianMTModel.from_pretrained(str(MODEL_PATH), local_files_only=True, use_safetensors=True)
        model.to('cpu').eval()
        return tokenizer, model
    except (ImportError, OSError, RuntimeError) as exc:
        raise ValueError('Не удалось загрузить MarianMT. Проверьте requirements.txt и файлы data/models/opus-mt-en-fr.') from exc


def generate_sentences(texts, tokenizer, model):  # Перевести каждое предложение полностью, не обрезая слишком длинный вход.
    import torch
    translations = []
    limit = min(int(model.config.max_position_embeddings), 512)
    with torch.inference_mode():
        for number, text in enumerate(texts, 1):
            inputs = tokenizer(text, return_tensors='pt', truncation=False)
            if inputs['input_ids'].shape[-1] > limit:
                raise ValueError(f'Предложение №{number} превышает лимит MarianMT ({limit} подслов). Разбейте его на несколько предложений.')
            sequences = model.generate(**inputs, num_beams=4, do_sample=False, max_new_tokens=limit - 1, forced_eos_token_id=None)
            ids = sequences[0].tolist()
            if model.config.eos_token_id not in ids[1:]:
                raise ValueError(f'Перевод предложения №{number} достиг предела длины. Разбейте исходное предложение; неполный результат не сохранён.')
            target = tokenizer.decode(ids, skip_special_tokens=True).strip()
            if not target:
                raise ValueError(f'MarianMT вернула пустой перевод предложения №{number}.')
            translations.append(target)
    return translations


def translate_neural(text, domain, repository, nlp=None):  # Сравнить нейросетевой текст со словарным, сохранив честные исходные частоты.
    result = translate(text, domain, repository, nlp)
    result['dictionary_translation'] = result['translation']
    result['dictionary_elapsed_ms'] = result['elapsed_ms']
    with INFERENCE_LOCK:
        cold = not load_model.cache_info().currsize
        started = perf_counter()
        tokenizer, model = load_model()
        loading_ms = (perf_counter() - started) * 1000 if cold else 0.0
        started = perf_counter()
        targets = generate_sentences([sentence['text'] for sentence in result['sentences']], tokenizer, model)
        inference_ms = (perf_counter() - started) * 1000
    for sentence, target in zip(result['sentences'], targets, strict=True):
        sentence['dictionary_translation'] = sentence['translation']
        sentence['translation'] = target
    result.update(method='neural', model=MODEL_ID, translation='\n\n'.join(targets),
                  translated_sentences=len(targets), neural_elapsed_ms=inference_ms,
                  model_load_ms=loading_ms, elapsed_ms=result['dictionary_elapsed_ms'] + inference_ms)
    return result
