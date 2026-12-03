"""Stockage local de la signature ajoutée à la fin des mails envoyés."""

from __future__ import annotations

import html
import os
from pathlib import Path


def signature_path() -> Path:
    custom = os.environ.get("ICLOUD_SIGNATURE_FILE")
    if custom:
        return Path(custom).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "icloud-mail-mcp" / "signature.txt"


def get_signature() -> str | None:
    path = signature_path()
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip("\n")
    return text or None


def set_signature(text: str) -> Path:
    path = signature_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip("\n") + "\n", encoding="utf-8")
    return path


def delete_signature() -> bool:
    path = signature_path()
    if path.is_file():
        path.unlink()
        return True
    return False


def append_signature(body: str, is_html: bool = False) -> str:
    """Ajoute la signature enregistrée à la fin du corps, si elle existe
    et n'est pas déjà présente."""
    sig = get_signature()
    if not sig:
        return body
    if is_html:
        sig_html = html.escape(sig).replace("\n", "<br>\n")
        if sig_html in body:
            return body
        block = f'<br>\n<div class="signature">{sig_html}</div>'
        lower = body.lower()
        idx = lower.rfind("</body>")
        if idx != -1:
            return body[:idx] + block + body[idx:]
        return body + block
    if body.rstrip().endswith(sig):
        return body
    return body.rstrip("\n") + "\n\n" + sig + "\n"
