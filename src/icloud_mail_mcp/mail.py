"""Accès à iCloud Mail via IMAP (lecture) et SMTP (envoi)."""

from __future__ import annotations

import contextlib
import email
import imaplib
import mimetypes
import os
import re
import smtplib
import ssl
import time
from dataclasses import dataclass
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, make_msgid, parseaddr
from html.parser import HTMLParser
from pathlib import Path

IMAP_HOST = "imap.mail.me.com"
IMAP_PORT = 993
SMTP_HOST = "smtp.mail.me.com"
SMTP_PORT = 587
TIMEOUT = 30

SENT_FOLDER = "Sent Messages"
DRAFTS_FOLDER = "Drafts"
TRASH_FOLDER = "Deleted Messages"


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    email: str
    password: str
    display_name: str | None = None
    save_to_sent: bool = True

    @classmethod
    def from_env(cls) -> "Config":
        addr = os.environ.get("ICLOUD_EMAIL", "").strip()
        pwd = os.environ.get("ICLOUD_APP_PASSWORD", "").strip()
        if not addr or not pwd:
            raise ConfigError(
                "Variables d'environnement manquantes : ICLOUD_EMAIL et "
                "ICLOUD_APP_PASSWORD doivent être définies (mot de passe "
                "spécifique à l'app généré sur account.apple.com)."
            )
        return cls(
            email=addr,
            password=pwd,
            display_name=os.environ.get("ICLOUD_DISPLAY_NAME", "").strip() or None,
            # iCloud n'enregistre pas les mails envoyés en SMTP dans « Sent Messages » :
            # on y copie chaque envoi, sauf si ICLOUD_SAVE_TO_SENT vaut false.
            save_to_sent=os.environ.get("ICLOUD_SAVE_TO_SENT", "true").strip().lower()
            not in ("0", "false", "no", "non"),
        )

    @property
    def from_header(self) -> str:
        return formataddr((self.display_name, self.email)) if self.display_name else self.email


# --------------------------------------------------------------------------- utils


class _HTMLToText(HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self._skip:
            self._skip -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: str) -> str:
    parser = _HTMLToText()
    parser.feed(value)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def quote_mailbox(name: str) -> str:
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _imap_date(value: str) -> str:
    """Convertit YYYY-MM-DD en format IMAP (03-Dec-2026)."""
    dt = datetime.strptime(value.strip(), "%Y-%m-%d")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{dt.day:02d}-{months[dt.month - 1]}-{dt.year}"


def _imap_string(value: str) -> str:
    if not value.isascii():
        raise ValueError(
            "La recherche iCloud ne gère ici que les caractères ASCII. "
            "Retirez les accents du terme recherché (ex: 'reunion' au lieu de 'réunion')."
        )
    return quote_mailbox(value)


def _split_addresses(value: str | list[str] | None) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        value = [value]
    out: list[str] = []
    for item in value:
        out.extend(addr for _, addr in getaddresses([item]) if addr)
    return out


_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\) (?P<delim>"[^"]*"|NIL) (?P<name>.+)')


def _parse_list_line(line: bytes) -> tuple[str, list[str]] | None:
    m = _LIST_RE.match(line.decode("utf-8", "replace"))
    if not m:
        return None
    name = m.group("name").strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return name, m.group("flags").split()


# --------------------------------------------------------------------------- client


class ICloudMail:
    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config.from_env()

    # ---------------------------------------------------------------- IMAP

    @contextlib.contextmanager
    def imap(self, mailbox: str | None = None, readonly: bool = True):
        conn = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=TIMEOUT)
        try:
            try:
                conn.login(self.config.email, self.config.password)
            except imaplib.IMAP4.error as exc:
                raise ConfigError(
                    "Connexion IMAP refusée. Vérifiez ICLOUD_EMAIL et utilisez un mot de "
                    f"passe spécifique à l'app (pas votre mot de passe Apple). Détail : {exc}"
                ) from exc
            if mailbox is not None:
                typ, data = conn.select(quote_mailbox(mailbox), readonly=readonly)
                if typ != "OK":
                    raise ValueError(f"Dossier introuvable : {mailbox!r} ({data})")
            yield conn
        finally:
            with contextlib.suppress(Exception):
                conn.logout()

    def list_mailboxes(self) -> list[dict]:
        with self.imap() as conn:
            typ, data = conn.list()
            if typ != "OK":
                raise RuntimeError(f"LIST a échoué : {data}")
            result = []
            for line in data:
                if not isinstance(line, bytes):
                    continue
                parsed = _parse_list_line(line)
                if not parsed:
                    continue
                name, flags = parsed
                if "\\Noselect" in flags:
                    continue
                info = {"name": name}
                typ, st = conn.status(quote_mailbox(name), "(MESSAGES UNSEEN)")
                if typ == "OK" and st and st[0]:
                    s = st[0].decode("utf-8", "replace")
                    for key in ("MESSAGES", "UNSEEN"):
                        m = re.search(rf"{key} (\d+)", s)
                        if m:
                            info[key.lower()] = int(m.group(1))
                result.append(info)
            return result

    def _search(self, conn, criteria: list[str]) -> list[bytes]:
        typ, data = conn.uid("SEARCH", *criteria) if criteria else conn.uid("SEARCH", "ALL")
        if typ != "OK":
            raise RuntimeError(f"SEARCH a échoué : {data}")
        return data[0].split() if data and data[0] else []

    def _fetch_summaries(self, conn, uids: list[bytes]) -> list[dict]:
        if not uids:
            return []
        typ, data = conn.uid(
            "FETCH",
            b",".join(uids).decode(),
            "(UID FLAGS RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO CC SUBJECT DATE)])",
        )
        if typ != "OK":
            raise RuntimeError(f"FETCH a échoué : {data}")
        out = {}
        for item in data:
            if not isinstance(item, tuple):
                continue
            meta = item[0].decode("utf-8", "replace")
            uid_m = re.search(r"UID (\d+)", meta)
            if not uid_m:
                continue
            flags_m = re.search(r"FLAGS \(([^)]*)\)", meta)
            flags = flags_m.group(1).split() if flags_m else []
            msg = email.message_from_bytes(item[1], policy=policy.default)
            out[uid_m.group(1)] = {
                "uid": uid_m.group(1),
                "from": str(msg.get("From", "")),
                "to": str(msg.get("To", "")),
                "subject": str(msg.get("Subject", "")),
                "date": str(msg.get("Date", "")),
                "unread": "\\Seen" not in flags,
                "flagged": "\\Flagged" in flags,
            }
        # plus récents d'abord
        return [out[u.decode()] for u in reversed(uids) if u.decode() in out]

    def list_emails(self, mailbox: str = "INBOX", limit: int = 20, unread_only: bool = False) -> list[dict]:
        with self.imap(mailbox) as conn:
            uids = self._search(conn, ["UNSEEN"] if unread_only else [])
            return self._fetch_summaries(conn, uids[-limit:])

    def search_emails(
        self,
        mailbox: str = "INBOX",
        text: str | None = None,
        from_: str | None = None,
        to: str | None = None,
        subject: str | None = None,
        since: str | None = None,
        before: str | None = None,
        unread_only: bool = False,
        limit: int = 20,
    ) -> list[dict]:
        criteria: list[str] = []
        if text:
            criteria += ["TEXT", _imap_string(text)]
        if from_:
            criteria += ["FROM", _imap_string(from_)]
        if to:
            criteria += ["TO", _imap_string(to)]
        if subject:
            criteria += ["SUBJECT", _imap_string(subject)]
        if since:
            criteria += ["SINCE", _imap_date(since)]
        if before:
            criteria += ["BEFORE", _imap_date(before)]
        if unread_only:
            criteria.append("UNSEEN")
        with self.imap(mailbox) as conn:
            uids = self._search(conn, criteria)
            return self._fetch_summaries(conn, uids[-limit:])

    def _fetch_raw(self, conn, uid: str, peek: bool = True) -> bytes:
        section = "BODY.PEEK[]" if peek else "BODY[]"
        typ, data = conn.uid("FETCH", str(uid), f"({section})")
        if typ != "OK":
            raise RuntimeError(f"FETCH a échoué : {data}")
        for item in data:
            if isinstance(item, tuple) and item[1]:
                return item[1]
        raise ValueError(f"Mail introuvable (uid {uid}).")

    def get_message(self, uid: str, mailbox: str = "INBOX") -> EmailMessage:
        with self.imap(mailbox) as conn:
            return email.message_from_bytes(self._fetch_raw(conn, uid), policy=policy.default)

    def read_email(self, uid: str, mailbox: str = "INBOX", mark_as_read: bool = True, max_chars: int = 20000) -> dict:
        with self.imap(mailbox, readonly=not mark_as_read) as conn:
            raw = self._fetch_raw(conn, uid)
            if mark_as_read:
                conn.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")
        msg = email.message_from_bytes(raw, policy=policy.default)
        body = ""
        part = msg.get_body(preferencelist=("plain", "html"))
        if part is not None:
            content = part.get_content()
            body = html_to_text(content) if part.get_content_type() == "text/html" else content
        truncated = len(body) > max_chars
        attachments = [
            {
                "filename": a.get_filename() or "(sans nom)",
                "content_type": a.get_content_type(),
                "size": len(a.get_payload(decode=True) or b""),
            }
            for a in msg.iter_attachments()
        ]
        return {
            "uid": str(uid),
            "mailbox": mailbox,
            "from": str(msg.get("From", "")),
            "to": str(msg.get("To", "")),
            "cc": str(msg.get("Cc", "")),
            "reply_to": str(msg.get("Reply-To", "")),
            "subject": str(msg.get("Subject", "")),
            "date": str(msg.get("Date", "")),
            "message_id": str(msg.get("Message-ID", "")),
            "body": body[:max_chars] + ("\n[... tronqué ...]" if truncated else ""),
            "attachments": attachments,
        }

    def download_attachment(self, uid: str, filename: str, save_dir: str, mailbox: str = "INBOX") -> str:
        msg = self.get_message(uid, mailbox)
        for att in msg.iter_attachments():
            if (att.get_filename() or "") == filename:
                target_dir = Path(save_dir).expanduser()
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / Path(filename).name
                target.write_bytes(att.get_payload(decode=True) or b"")
                return str(target)
        raise ValueError(f"Pièce jointe {filename!r} introuvable dans le mail {uid}.")

    def set_flags(self, uid: str, mailbox: str = "INBOX", read: bool | None = None, flagged: bool | None = None) -> None:
        with self.imap(mailbox, readonly=False) as conn:
            if read is not None:
                conn.uid("STORE", str(uid), "+FLAGS" if read else "-FLAGS", "(\\Seen)")
            if flagged is not None:
                conn.uid("STORE", str(uid), "+FLAGS" if flagged else "-FLAGS", "(\\Flagged)")

    def move_email(self, uid: str, destination: str, mailbox: str = "INBOX") -> None:
        with self.imap(mailbox, readonly=False) as conn:
            typ, data = conn.uid("COPY", str(uid), quote_mailbox(destination))
            if typ != "OK":
                raise RuntimeError(f"Impossible de copier vers {destination!r} : {data}")
            conn.uid("STORE", str(uid), "+FLAGS", "(\\Deleted)")
            conn.expunge()

    def append(self, folder: str, msg: EmailMessage, flags: str = "(\\Seen)") -> None:
        with self.imap() as conn:
            typ, data = conn.append(
                quote_mailbox(folder), flags, imaplib.Time2Internaldate(time.time()), msg.as_bytes()
            )
            if typ != "OK":
                raise RuntimeError(f"Impossible d'enregistrer dans {folder!r} : {data}")

    # ---------------------------------------------------------------- composition / SMTP

    def build_message(
        self,
        to: str | list[str],
        subject: str,
        body: str,
        cc: str | list[str] | None = None,
        bcc: str | list[str] | None = None,
        html: bool = False,
        attachments: list[str] | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> tuple[EmailMessage, list[str]]:
        to_list, cc_list, bcc_list = _split_addresses(to), _split_addresses(cc), _split_addresses(bcc)
        if not to_list and not cc_list and not bcc_list:
            raise ValueError("Aucun destinataire valide.")
        msg = EmailMessage()
        msg["From"] = self.config.from_header
        if to_list:
            msg["To"] = ", ".join(to_list)
        if cc_list:
            msg["Cc"] = ", ".join(cc_list)
        msg["Subject"] = subject
        msg["Date"] = email.utils.formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=self.config.email.split("@")[-1])
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = references
        if html:
            msg.set_content(html_to_text(body))
            msg.add_alternative(body, subtype="html")
        else:
            msg.set_content(body)
        for path_str in attachments or []:
            path = Path(path_str).expanduser()
            if not path.is_file():
                raise ValueError(f"Pièce jointe introuvable : {path}")
            ctype, _ = mimetypes.guess_type(path.name)
            maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
            msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
        return msg, to_list + cc_list + bcc_list

    def send(self, msg: EmailMessage, recipients: list[str]) -> str | None:
        """Envoie le mail puis en copie un exemplaire dans « Sent Messages ».

        Renvoie un avertissement si l'envoi a réussi mais pas la copie, sinon None.
        """
        context = ssl.create_default_context()
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            try:
                smtp.login(self.config.email, self.config.password)
            except smtplib.SMTPAuthenticationError as exc:
                raise ConfigError(
                    "Connexion SMTP refusée. Utilisez un mot de passe spécifique à l'app. "
                    f"Détail : {exc}"
                ) from exc
            smtp.send_message(msg, from_addr=self.config.email, to_addrs=recipients)
        if not self.config.save_to_sent:
            return None
        try:
            self.append(SENT_FOLDER, msg)
        except Exception as exc:  # l'envoi a déjà réussi : on ne fait pas échouer l'outil
            return f"Mail envoyé, mais copie dans {SENT_FOLDER!r} impossible : {exc}"
        return None

    def reply_context(self, uid: str, mailbox: str, reply_all: bool) -> dict:
        """Calcule destinataires, sujet et en-têtes de fil pour une réponse."""
        orig = self.get_message(uid, mailbox)
        me = self.config.email.lower()
        reply_to = orig.get("Reply-To") or orig.get("From") or ""
        to = [a for _, a in getaddresses([str(reply_to)]) if a]
        cc: list[str] = []
        if reply_all:
            others = getaddresses([str(orig.get("To", "")), str(orig.get("Cc", ""))])
            cc = [a for _, a in others if a and a.lower() != me and a not in to]
        subject = str(orig.get("Subject", ""))
        if not re.match(r"^\s*(re|ré|aw)\s*:", subject, re.IGNORECASE):
            subject = f"Re: {subject}"
        msg_id = str(orig.get("Message-ID", "")).strip() or None
        refs = " ".join(x for x in [str(orig.get("References", "")).strip(), msg_id or ""] if x) or None
        part = orig.get_body(preferencelist=("plain", "html"))
        quoted = ""
        if part is not None:
            content = part.get_content()
            text = html_to_text(content) if part.get_content_type() == "text/html" else content
            sender = parseaddr(str(orig.get("From", "")))
            who = sender[0] or sender[1]
            quoted = f"\n\nLe {orig.get('Date', '')}, {who} a écrit :\n" + "\n".join(
                "> " + line for line in text.strip().splitlines()
            )
        return {"to": to, "cc": cc, "subject": subject, "in_reply_to": msg_id, "references": refs, "quoted": quoted}
