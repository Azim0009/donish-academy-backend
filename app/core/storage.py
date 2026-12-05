"""Временное хранилище файлов на диске — до S3 (этап 7).

Фронтенд пока присылает картинку как data URL: "data:image/png;base64,AAAA...".
Мы проверяем тип и размер и кладём файл в папку storage/:
  storage/public/...   — можно показывать всем (фото филиала), отдаётся по /api/v1/files/...
  storage/private/...  — только для сервера (паспорта), наружу не отдаётся
На этапе 7 эти функции начнут писать в S3, а код модулей не изменится.
"""

import base64
import binascii
import re
import uuid
from pathlib import Path

from app.core.config import settings
from app.core.responses import ApiError

IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
PUBLIC_URL = "/api/v1/files"

DATA_URL_RE = re.compile(r"^data:([\w/+.-]+);base64,(.+)$", re.DOTALL)


def root() -> Path:
    return Path(settings.storage_dir)


def save_image(data_url: str, folder: str, *, public: bool, max_mb: int = 5, field: str) -> str:
    """Сохраняет картинку. public=True → вернёт ссылку, иначе — путь внутри private/."""
    match = DATA_URL_RE.match(data_url or "")
    if not match or match.group(1) not in IMAGE_TYPES:
        raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {field: "Нужна картинка JPG, PNG или WEBP"})
    try:
        content = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {field: "Файл повреждён"}) from None
    if len(content) > max_mb * 1024 * 1024:
        raise ApiError(422, "VALIDATION_ERROR", "Проверьте поля", {field: f"Файл больше {max_mb} МБ"})

    # имя файла придумываем сами — имени от пользователя не доверяем
    name = f"{uuid.uuid4().hex}.{IMAGE_TYPES[match.group(1)]}"
    relative = f"{folder}/{name}"
    path = root() / ("public" if public else "private") / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return f"{PUBLIC_URL}/{relative}" if public else relative
