"""Account emails (plain text). Delivered to Mailpit in development; links use URL
fragments (#/...) so tokens are never sent to servers or written to access logs."""

from __future__ import annotations

from app.core.config import Settings
from app.core.mail import send_mail

FOOTER = "\n\n-- \nEthicLens development environment. Synthetic data only."


def _link(s: Settings, route: str, token: str) -> str:
    return f"{s.public_base_url}/#/{route}?token={token}"


def send_activation(s: Settings, to: str, name: str, token: str, institution: str | None) -> None:
    where = f" for {institution}" if institution else ""
    send_mail(
        to,
        "Activate your EthicLens account",
        f"Hello {name},\n\nAn EthicLens account was created for you{where}.\n"
        f"Set your password within {s.activation_token_ttl_hours} hours:\n\n{_link(s, 'activate', token)}\n\n"
        "If you did not expect this, ignore this message." + FOOTER,
        settings=s,
    )


def send_added_to_institution(s: Settings, to: str, name: str, institution: str) -> None:
    send_mail(to, "You were added to an institution in EthicLens",
              f"Hello {name},\n\nYour EthicLens account was added to {institution}." + FOOTER, settings=s)


def send_verification(s: Settings, to: str, name: str, token: str) -> None:
    send_mail(
        to,
        "Verify your EthicLens email address",
        f"Hello {name},\n\nConfirm your email address within {s.email_verification_ttl_hours} hours:\n\n"
        f"{_link(s, 'verify-email', token)}" + FOOTER,
        settings=s,
    )


def send_already_registered(s: Settings, to: str) -> None:
    send_mail(to, "EthicLens registration attempt",
              "Someone tried to register an EthicLens account with this address, which already has an account.\n"
              "If this was you, sign in or use 'Forgot password'. Otherwise ignore this message." + FOOTER, settings=s)


def send_password_reset(s: Settings, to: str, name: str, token: str) -> None:
    send_mail(
        to,
        "Reset your EthicLens password",
        f"Hello {name},\n\nUse this single-use link within {s.password_reset_ttl_minutes} minutes:\n\n"
        f"{_link(s, 'reset-password', token)}\n\nIf you did not request this, ignore this message." + FOOTER,
        settings=s,
    )


def send_security_notice(s: Settings, to: str, name: str, what: str) -> None:
    send_mail(to, f"EthicLens security notice: {what}",
              f"Hello {name},\n\nThis is a confirmation that the following happened on your account: {what}.\n"
              "If this was not you, contact your institution administrator immediately." + FOOTER, settings=s)
