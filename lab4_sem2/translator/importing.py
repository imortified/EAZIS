# Входной текст можно вставить в форму или извлечь из поддерживаемого документа.
from io import BytesIO
from pathlib import Path
import unicodedata
from bs4 import BeautifulSoup

EXTENSIONS = {'.txt', '.md', '.html', '.htm', '.pdf', '.docx'}


def validate_text(text):  # Нормализовать Unicode и ограничить объём одного перевода.
    text = unicodedata.normalize('NFC', text.replace('\r\n', '\n').replace('\r', '\n').replace('\x00', '')).strip()
    if not text or len(text) < 5:
        raise ValueError('Введите английский текст длиной не менее 5 символов.')
    if len(text) > 30000:
        raise ValueError('Максимум 30 000 символов за один перевод.')
    return text


def read_upload(filename, raw):  # Прочитать файл без выполнения встроенного содержимого.
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('Один файл должен быть не больше 8 МиБ.')
    extension = Path(filename).suffix.casefold()
    if extension not in EXTENSIONS:
        raise ValueError('Поддерживаются TXT, MD, HTML, PDF с текстовым слоем и DOCX.')
    try:
        if extension == '.pdf':
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted:
                raise ValueError('Зашифрованные PDF не поддерживаются.')
            text = '\n\n'.join(page.extract_text() or '' for page in reader.pages)
            if not text.strip():
                raise ValueError('В PDF нет текстового слоя. Распознавание сканов не выполняется.')
        elif extension == '.docx':
            from docx import Document
            text = '\n\n'.join(p.text for p in Document(BytesIO(raw)).paragraphs if p.text.strip())
        else:
            text = raw.decode('utf-16') if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else raw.decode('utf-8-sig')
            if extension in {'.html', '.htm'}:
                soup = BeautifulSoup(text, 'html.parser')
                for tag in soup.select('script,style,nav,header,footer,aside'):
                    tag.decompose()
                main = soup.find('article') or soup.find('main') or soup.body or soup
                paragraphs = main.find_all(['p', 'h1', 'h2', 'h3'])
                text = '\n\n'.join(p.get_text(' ', strip=True) for p in paragraphs) if paragraphs else main.get_text(' ', strip=True)
    except UnicodeError as exc:
        raise ValueError('Сохраните текстовый файл в UTF-8 или UTF-16.') from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Не удалось прочитать файл. Текстовые файлы сохраните в UTF-8 или UTF-16.') from exc
    return validate_text(text)
