"""Envoi d'emails par SMTP standard : tout fournisseur (Brevo, Mailjet...) se
branche par la configuration, sans changer le code. En local, Mailpit capte les
emails (docker-compose.dev.yml, interface sur http://localhost:8025).

Un echec ne bloque jamais l'appelant : send() renvoie False, et l'admin peut
toujours transmettre le lien lui-meme.
"""

import smtplib
import ssl
from email.errors import MessageError
from email.message import EmailMessage

from app.core.config import get_settings
from app.core.logging import log

BAD_ADDRESS = (ValueError, AttributeError, IndexError, TypeError)


def send(to: str, subject: str, body: str) -> bool:
    settings = get_settings()
    if not settings.SMTP_HOST:
        log.info("email.not_configured", subject=subject)
        return False
    try:
        message = EmailMessage()
        message["From"] = settings.SMTP_FROM
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            if settings.SMTP_STARTTLS:
                smtp.starttls(context=ssl.create_default_context())
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD.get_secret_value())
            smtp.send_message(message)
    # Tout le reste : adresse que le module email ne sait pas ecrire. Selon l'adresse, il leve
    # ValueError, AttributeError, IndexError, TypeError ou MessageError.
    except (OSError, smtplib.SMTPException, MessageError, *BAD_ADDRESS) as exc:
        log.warning("email.failed", subject=subject, error=type(exc).__name__)
        return False
    log.info("email.sent", subject=subject)
    return True


def send_invitation(to: str, url: str, days: int) -> bool:
    return send(
        to,
        "Votre invitation a la beta de Sentinel",
        f"Bonjour,\n\nVous etes invite a la beta de Sentinel. Creez votre compte "
        f"avec ce lien, valable {days} jours et utilisable une seule fois :\n\n"
        f"{url}\n\nSi vous n'attendiez pas cette invitation, ignorez ce message.\n",
    )


def send_password_reset(to: str, url: str, minutes: int) -> bool:
    return send(
        to,
        "Reinitialisation de votre mot de passe Sentinel",
        f"Bonjour,\n\nPour choisir un nouveau mot de passe, ouvrez ce lien, valable "
        f"{minutes} minutes et utilisable une seule fois :\n\n{url}\n\n"
        "Si vous n'avez rien demande, ignorez ce message : votre mot de passe "
        "reste inchange.\n",
    )
