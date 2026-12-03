"""Serveur MCP iCloud Mail : lire, rechercher, écrire et envoyer des mails,
avec une signature enregistrée ajoutée automatiquement."""

from __future__ import annotations

import contextlib
import functools

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from . import signature as sig
from .mail import DRAFTS_FOLDER, TRASH_FOLDER, ICloudMail

mcp = MCPServer(
    name="icloud-mail",
    instructions=(
        "Outils pour la boîte iCloud Mail de l'utilisateur. Les mails sont identifiés "
        "par leur 'uid' dans un dossier (INBOX par défaut). Avant d'envoyer un mail, "
        "montrez le brouillon à l'utilisateur et attendez sa confirmation. La signature "
        "enregistrée est ajoutée automatiquement à chaque envoi (send_email, reply_email, "
        "save_draft) : ne l'écrivez pas vous-même dans le corps."
    ),
)

_client: ICloudMail | None = None

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
SENDS = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)


def tool(**kwargs):
    """Comme mcp.tool, mais renvoie au modèle un message d'erreur lisible
    (au lieu d'un message générique) quand l'outil échoue."""

    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kw):
            try:
                return fn(*args, **kw)
            except ToolError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ToolError(f"{type(exc).__name__}: {exc}") from exc

        return mcp.tool(**kwargs)(wrapper)

    return decorator


def client() -> ICloudMail:
    global _client
    if _client is None:
        _client = ICloudMail()
    return _client


# ----------------------------------------------------------------- lecture


@tool(annotations=READ_ONLY)
def list_mailboxes() -> list[dict]:
    """Liste les dossiers de la boîte (INBOX, Sent Messages, Drafts, Junk, Archive, ...)
    avec le nombre de messages et de non lus."""
    return client().list_mailboxes()


@tool(annotations=READ_ONLY)
def list_emails(mailbox: str = "INBOX", limit: int = 20, unread_only: bool = False) -> list[dict]:
    """Liste les mails les plus récents d'un dossier (expéditeur, sujet, date, lu/non lu).

    Args:
        mailbox: dossier à lire (ex: "INBOX", "Sent Messages").
        limit: nombre maximum de mails (1-200).
        unread_only: ne renvoyer que les non lus.
    """
    return client().list_emails(mailbox, max(1, min(limit, 200)), unread_only)


@tool(annotations=READ_ONLY)
def search_emails(
    mailbox: str = "INBOX",
    text: str | None = None,
    from_address: str | None = None,
    to_address: str | None = None,
    subject: str | None = None,
    since: str | None = None,
    before: str | None = None,
    unread_only: bool = False,
    limit: int = 20,
) -> list[dict]:
    """Recherche des mails. Tous les critères sont combinés (ET).

    Args:
        mailbox: dossier où chercher.
        text: texte présent dans les en-têtes ou le corps.
        from_address: expéditeur (adresse ou nom, partiel accepté).
        to_address: destinataire.
        subject: texte dans le sujet.
        since: date au format YYYY-MM-DD (inclus).
        before: date au format YYYY-MM-DD (exclu).
        unread_only: seulement les non lus.
        limit: nombre maximum de résultats (1-200).
    """
    return client().search_emails(
        mailbox, text, from_address, to_address, subject, since, before, unread_only, max(1, min(limit, 200))
    )


@tool()
def read_email(uid: str, mailbox: str = "INBOX", mark_as_read: bool = True) -> dict:
    """Lit le contenu complet d'un mail (corps en texte, liste des pièces jointes).

    Args:
        uid: identifiant renvoyé par list_emails / search_emails.
        mailbox: dossier du mail.
        mark_as_read: marquer le mail comme lu.
    """
    return client().read_email(uid, mailbox, mark_as_read)


@tool()
def download_attachment(uid: str, filename: str, save_dir: str = "~/Downloads", mailbox: str = "INBOX") -> str:
    """Enregistre une pièce jointe d'un mail sur le disque et renvoie son chemin."""
    return client().download_attachment(uid, filename, save_dir, mailbox)


# ----------------------------------------------------------------- organisation


@tool()
def mark_email(uid: str, mailbox: str = "INBOX", read: bool | None = None, flagged: bool | None = None) -> str:
    """Marque un mail comme lu/non lu et/ou avec/sans drapeau."""
    client().set_flags(uid, mailbox, read, flagged)
    return "OK"


@tool()
def move_email(uid: str, destination: str, mailbox: str = "INBOX") -> str:
    """Déplace un mail vers un autre dossier (ex: "Archive", "Junk")."""
    client().move_email(uid, destination, mailbox)
    return f"Mail {uid} déplacé vers {destination}."


@tool(annotations=ToolAnnotations(destructiveHint=True))
def delete_email(uid: str, mailbox: str = "INBOX") -> str:
    """Met un mail à la corbeille (dossier "Deleted Messages")."""
    client().move_email(uid, TRASH_FOLDER, mailbox)
    return f"Mail {uid} mis à la corbeille."


# ----------------------------------------------------------------- écriture / envoi


@tool(annotations=SENDS)
def send_email(
    to: list[str],
    subject: str,
    body: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    html: bool = False,
    attachments: list[str] | None = None,
    include_signature: bool = True,
) -> str:
    """Envoie un mail depuis l'adresse iCloud. La signature enregistrée est ajoutée
    automatiquement à la fin du corps (sauf include_signature=False).

    Args:
        to: destinataires.
        subject: sujet.
        body: corps du mail (texte brut, ou HTML si html=True), sans signature.
        cc: copie.
        bcc: copie cachée.
        html: le corps est du HTML.
        attachments: chemins de fichiers locaux à joindre.
        include_signature: ajouter la signature enregistrée.
    """
    c = client()
    if include_signature:
        body = sig.append_signature(body, is_html=html)
    msg, recipients = c.build_message(to, subject, body, cc, bcc, html, attachments)
    warning = c.send(msg, recipients)
    result = f"Mail envoyé à {', '.join(recipients)} (sujet : {subject!r})."
    return f"{result} {warning}" if warning else result


@tool(annotations=SENDS)
def reply_email(
    uid: str,
    body: str,
    mailbox: str = "INBOX",
    reply_all: bool = False,
    attachments: list[str] | None = None,
    include_signature: bool = True,
    quote_original: bool = True,
) -> str:
    """Répond à un mail (dans le même fil). La signature est ajoutée automatiquement,
    puis le message d'origine est cité en dessous.

    Args:
        uid: mail auquel répondre.
        body: texte de la réponse, sans signature.
        mailbox: dossier du mail d'origine.
        reply_all: répondre à tous.
        attachments: chemins de fichiers locaux à joindre.
        include_signature: ajouter la signature enregistrée.
        quote_original: citer le mail d'origine sous la réponse.
    """
    c = client()
    ctx = c.reply_context(uid, mailbox, reply_all)
    if include_signature:
        body = sig.append_signature(body)
    if quote_original:
        body = body.rstrip("\n") + ctx["quoted"]
    msg, recipients = c.build_message(
        ctx["to"], ctx["subject"], body, ctx["cc"], None, False, attachments,
        in_reply_to=ctx["in_reply_to"], references=ctx["references"],
    )
    warning = c.send(msg, recipients)
    with contextlib.suppress(Exception):
        c.set_flags(uid, mailbox, read=True)
    result = f"Réponse envoyée à {', '.join(recipients)} (sujet : {ctx['subject']!r})."
    return f"{result} {warning}" if warning else result


@tool()
def save_draft(
    to: list[str],
    subject: str,
    body: str,
    cc: list[str] | None = None,
    html: bool = False,
    include_signature: bool = True,
) -> str:
    """Enregistre un brouillon dans le dossier Drafts d'iCloud (sans l'envoyer),
    avec la signature ajoutée automatiquement."""
    c = client()
    if include_signature:
        body = sig.append_signature(body, is_html=html)
    msg, _ = c.build_message(to, subject, body, cc, None, html)
    c.append(DRAFTS_FOLDER, msg, flags="(\\Seen \\Draft)")
    return "Brouillon enregistré dans Drafts."


# ----------------------------------------------------------------- signature


@tool()
def set_signature(text: str) -> str:
    """Enregistre (ou remplace) la signature ajoutée automatiquement à la fin
    de chaque mail envoyé. Texte brut, retours à la ligne acceptés."""
    path = sig.set_signature(text)
    return f"Signature enregistrée ({path})."


@tool(annotations=ToolAnnotations(readOnlyHint=True))
def get_signature() -> str:
    """Affiche la signature actuellement enregistrée."""
    return sig.get_signature() or "Aucune signature enregistrée."


@tool(annotations=ToolAnnotations(destructiveHint=True))
def delete_signature() -> str:
    """Supprime la signature enregistrée (les mails ne seront plus signés)."""
    return "Signature supprimée." if sig.delete_signature() else "Aucune signature à supprimer."


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
