from __future__ import annotations

import re
import unicodedata


def safe_filename(value: str) -> str:
    if not value or "\x00" in value or "/" in value or "\\" in value:
        raise ValueError("Filename must be a single filename without path separators")
    normalized = unicodedata.normalize("NFC", value).strip().rstrip(".")
    if normalized in {"", ".", ".."} or any(part == ".." for part in normalized.split(".")):
        raise ValueError("Filename is not valid")
    normalized = "".join(ch for ch in normalized if unicodedata.category(ch)[0] != "C")
    normalized = re.sub(r'[<>:"|?*]', "_", normalized).strip(" .")
    if not normalized:
        raise ValueError("Filename is not valid")
    stem = normalized.split(".", 1)[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        normalized = f"_{normalized}"
    return normalized[:240]
