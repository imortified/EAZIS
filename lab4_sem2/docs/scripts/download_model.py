# Однократная подготовка локальной MarianMT; приложение само ничего не скачивает.
from pathlib import Path
import hashlib
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('HF_HOME', str(ROOT / 'docs/_cache/huggingface'))
os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')

from translator.neural import MODEL_ID, MODEL_PATH, model_available


def main():  # Скачать официальный снимок, преобразовать веса в safetensors и записать происхождение.
    if model_available():
        print('Модель уже подготовлена:', MODEL_PATH)
        return
    import torch
    import transformers
    from huggingface_hub import HfApi, snapshot_download
    from transformers import MarianMTModel, MarianTokenizer
    revision = HfApi().model_info(MODEL_ID).sha
    cache = ROOT / 'docs/_cache/huggingface/hub'
    snapshot = Path(snapshot_download(MODEL_ID, revision=revision, cache_dir=str(cache),
                    allow_patterns=['config.json', 'generation_config.json', 'pytorch_model.bin',
                                    'source.spm', 'target.spm', 'vocab.json', 'tokenizer_config.json', 'README.md']))
    tokenizer = MarianTokenizer.from_pretrained(str(snapshot), local_files_only=True)
    # В официальном исходном снимке веса находятся в pytorch_model.bin; локально сохраняется safetensors.
    model = MarianMTModel.from_pretrained(str(snapshot), local_files_only=True, use_safetensors=False)
    MODEL_PATH.mkdir(parents=True, exist_ok=True)
    tokenizer.save_pretrained(str(MODEL_PATH))
    model.save_pretrained(str(MODEL_PATH), safe_serialization=True)
    (MODEL_PATH / 'README.md').write_bytes((snapshot / 'README.md').read_bytes())
    manifest = {'model': MODEL_ID, 'revision': revision, 'url': f'https://huggingface.co/{MODEL_ID}',
                'license': 'apache-2.0', 'torch': torch.__version__, 'transformers': transformers.__version__,
                'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in MODEL_PATH.iterdir() if p.is_file()}}
    (MODEL_PATH / 'source.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    assert model_available()
    print('Локальная модель готова:', MODEL_PATH)
    print('Ревизия:', revision)


if __name__ == '__main__':
    main()
