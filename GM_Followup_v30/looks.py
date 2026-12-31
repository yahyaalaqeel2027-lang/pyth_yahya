"""ملفات المظهر على هذا الجهاز: مجلد الخطوط، وصورة شاشة الدخول، وتحقق الألوان."""
import base64
import json
import re
import shutil
from pathlib import Path

from app_service import AppError

FONT_TYPES = {'.ttf': 'font/ttf', '.otf': 'font/otf', '.woff': 'font/woff', '.woff2': 'font/woff2'}
IMAGE_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}
MAX_FILE = 8 * 1024 * 1024
COLOR_KEYS = ('sidebar', 'accent', 'bg', 'header', 'surface', 'ink', 'title', 'head')


def _url(path, kind):
    return f'data:{kind};base64,' + base64.b64encode(path.read_bytes()).decode()


def font_folder(data):
    folder = Path(data) / 'fonts'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _fonts(data):
    return {p.stem: p for p in sorted(font_folder(data).iterdir())
            if p.suffix.lower() in FONT_TYPES and p.is_file() and p.stat().st_size <= MAX_FILE}


def font_names(data):
    return list(_fonts(data))


def font_data(data, name):
    path = _fonts(data).get(str(name))          # بالاسم من المجلد فقط، لا بمسار من الواجهة
    return _url(path, FONT_TYPES[path.suffix.lower()]) if path else None


def add_fonts(data, chosen):
    added = []
    for source in map(Path, chosen):
        if source.suffix.lower() not in FONT_TYPES:
            raise AppError('ملفات الخطوط المقبولة: ttf و otf و woff و woff2')
        if source.stat().st_size > MAX_FILE:
            raise AppError('حجم ملف الخط يتجاوز 8 ميغابايت')
        shutil.copyfile(source, font_folder(data) / source.name)
        added.append(source.stem)
    return added


LETTER_SLOTS = ('center', 'right')
LETTER_TYPES = ('.png', '.jpg', '.jpeg')          # ما يعرضه Excel


def letter_path(data, slot):
    folder = Path(data) / 'branding'
    if slot not in LETTER_SLOTS or not folder.is_dir():
        return None
    return next((p for p in sorted(folder.glob(f'letter_{slot}.*')) if p.suffix.lower() in LETTER_TYPES), None)


def set_letter(data, slot, source):
    source = Path(source)
    if slot not in LETTER_SLOTS:
        raise AppError('موضع شعار غير معروف')
    if source.suffix.lower() not in LETTER_TYPES:
        raise AppError('شعار الترويسة بصيغة png أو jpg')
    if source.stat().st_size > MAX_FILE:
        raise AppError('حجم الصورة يتجاوز 8 ميغابايت')
    try:
        from PIL import Image
        with Image.open(source) as image:
            image.verify()
    except Exception:
        raise AppError('الملف ليس صورة صالحة')
    content = source.read_bytes()
    clear_letter(data, slot)
    folder = Path(data) / 'branding'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f'letter_{slot}{source.suffix.lower()}').write_bytes(content)


def clear_letter(data, slot):
    old = letter_path(data, slot)
    if old:
        old.unlink()


def image_path(data):
    folder = Path(data) / 'branding'
    return next((p for p in sorted(folder.glob('login.*')) if p.suffix.lower() in IMAGE_TYPES), None) if folder.is_dir() else None


def image_data(data):
    path = image_path(data)
    return _url(path, IMAGE_TYPES[path.suffix.lower()]) if path else None


def clear_image(data):
    while path := image_path(data):
        path.unlink()


def set_image(data, source):
    source = Path(source)
    if source.suffix.lower() not in IMAGE_TYPES:
        raise AppError('الصور المقبولة: png و jpg و gif و webp و bmp')
    if source.stat().st_size > MAX_FILE:
        raise AppError('حجم الصورة يتجاوز 8 ميغابايت')
    folder = Path(data) / 'branding'
    folder.mkdir(parents=True, exist_ok=True)
    clear_image(data)
    shutil.copyfile(source, folder / ('login' + source.suffix.lower()))


def clean_colors(value):
    """{اسم: #rrggbb}. الفارغ = الألوان الأصلية."""
    if not str(value or '').strip():
        return ''
    try:
        items = json.loads(value)
        out = {k: str(items[k]).lower() for k in COLOR_KEYS if items.get(k)}
    except (ValueError, TypeError, AttributeError):
        raise AppError('إعداد الألوان غير صالح') from None
    if not all(re.fullmatch('#[0-9a-f]{6}', v) for v in out.values()):
        raise AppError('اللون يكتب بصيغة #rrggbb')
    return json.dumps(out) if out else ''
