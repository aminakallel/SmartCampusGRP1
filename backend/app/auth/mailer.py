"""Email delivery helper for password reset links and generated temporary passwords."""

from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings

_LOGGER = logging.getLogger(__name__)


def _extract_token(reset_url: str) -> str:
    if "#token=" in reset_url:
        return reset_url.split("#token=", 1)[1]
    if "?token=" in reset_url:
        return reset_url.split("?token=", 1)[1]
    return ""


def send_password_reset_email(
    *,
    to_email: str,
    recipient_name: str,
    reset_url: str,
    expire_minutes: int,
    settings: Settings,
    temp_password: str | None = None,
) -> bool:
    """Send a password reset email via SMTP when configured.

    Includes the newly generated functional password (when supplied) so the user
    can log in immediately, plus a link to choose a custom password.
    """
    smtp_host = settings.smtp_host.strip()
    smtp_user = settings.smtp_username.strip()
    if not smtp_host or (smtp_user and not settings.smtp_password):
        _LOGGER.info(
            "SMTP is incomplete (host/password missing); password reset email skipped in %s mode.",
            settings.environment,
        )
        return False

    from_email = (settings.smtp_from_email or smtp_user or "no-reply@smartcampus.local").strip()
    token = _extract_token(reset_url)
    safe_name = html.escape(recipient_name or "utilisateur")
    safe_url = html.escape(reset_url, quote=True)
    safe_token = html.escape(token)
    safe_temp_pw = html.escape(temp_password) if temp_password else ""

    msg = EmailMessage()
    msg["Subject"] = "SmartCampus AI — Votre nouveau mot de passe"
    msg["From"] = f"SmartCampus AI <{from_email}>"
    msg["To"] = to_email
    msg.set_content(
        (
            f"Bonjour {recipient_name},\n\n"
            "Vous avez demandé un nouveau mot de passe sur SmartCampus AI.\n\n"
            + (
                f"Votre nouveau mot de passe fonctionnel (utilisable dès maintenant sur /connexion) :\n"
                f"{temp_password}\n\n"
                "Il remplace votre ancien mot de passe.\n\n"
                if temp_password
                else ""
            )
            + f"Vous pouvez aussi choisir un mot de passe personnalisé via ce lien (valide {expire_minutes} minutes) :\n"
            f"{reset_url}\n\n"
            + (f"Code de réinitialisation :\n{token}\n\n" if token else "")
            + "Si vous n'êtes pas à l'origine de cette demande, contactez immédiatement l'administrateur.\n"
        )
    )
    msg.add_alternative(
        (
            "<!DOCTYPE html><html lang='fr'><body style='font-family:sans-serif;color:#111827;line-height:1.5;'>"
            f"<p>Bonjour {safe_name},</p>"
            "<p>Vous avez demandé un nouveau mot de passe sur <strong>SmartCampus AI</strong>.</p>"
            + (
                "<div style='margin:20px 0;padding:16px;border:1px solid #d1d5db;border-radius:8px;background:#f9fafb;'>"
                "<p style='margin:0 0 8px 0;font-size:14px;color:#374151;'>"
                "<strong>Votre nouveau mot de passe fonctionnel</strong> (remplace l'ancien et fonctionne immédiatement sur la page de connexion) :</p>"
                f"<p style='margin:0;font-size:18px;font-family:monospace;font-weight:700;color:#0f4c81;'>{safe_temp_pw}</p>"
                "</div>"
                if safe_temp_pw
                else ""
            )
            + f"<p>Si vous souhaitez ensuite choisir un autre mot de passe personnalisé (lien valide {expire_minutes} minutes) :</p>"
            f"<p style='margin:20px 0;'><a href='{safe_url}' "
            "style='background:#0f4c81;color:#ffffff;padding:12px 20px;border-radius:8px;"
            "text-decoration:none;font-weight:600;display:inline-block;'>"
            "Personnaliser mon mot de passe</a></p>"
            f"<p style='font-size:13px;color:#4b5563;'>Lien direct :<br><code>{safe_url}</code></p>"
            + (
                "<p style='font-size:13px;color:#4b5563;'>Code de réinitialisation :<br>"
                f"<code>{safe_token}</code></p>"
                if token
                else ""
            )
            + "<p style='font-size:12px;color:#6b7280;'>Si vous n'êtes pas à l'origine de cette demande, modifiez votre mot de passe dès que possible.</p>"
            "</body></html>"
        ),
        subtype="html",
    )

    with smtplib.SMTP(smtp_host, settings.smtp_port, timeout=15) as client:
        if settings.smtp_use_tls:
            client.starttls()
        if smtp_user:
            client.login(smtp_user, settings.smtp_password)
        client.send_message(msg)

    _LOGGER.info("Password reset email sent via SMTP (%s).", smtp_host)
    return True
