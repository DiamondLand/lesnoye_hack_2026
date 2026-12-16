import smtplib
import ssl
from email.message import EmailMessage
from uuid import uuid4

from fastapi import HTTPException

from src.core import config


class MailService:
    @staticmethod
    def _deliver(message: EmailMessage) -> None:
        if not config.SMTP_HOST or not config.SMTP_FROM:
            raise HTTPException(503, "Не настроена отправка почты")
        message["From"] = config.SMTP_FROM
        context = ssl.create_default_context()
        if config.SMTP_SECURITY == "ssl":
            client = smtplib.SMTP_SSL(
                config.SMTP_HOST, config.SMTP_PORT, timeout=10, context=context
            )
        else:
            client = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10)
        with client:
            if config.SMTP_SECURITY == "starttls":
                client.starttls(context=context)
            if config.SMTP_USER:
                client.login(config.SMTP_USER, config.SMTP_PASSWORD)
            client.send_message(message)

    @staticmethod
    def send_code(email: str, purpose: str, code: str) -> None:
        """В DEV без SMTP сохраняем письмо отдельно от журналов приложения."""
        actions = {
            "register": "регистрации",
            "password": "смены пароля",
            "password_change": "смены пароля",
            "email_change": "смены почты",
            "delete_account": "удаления аккаунта",
        }
        action = actions.get(purpose, "подтверждения")
        message = EmailMessage()
        message["Subject"] = f"Подтверждение {action}"
        message["To"] = email
        message.set_content(
            f"Код для {action} в {config.APP_TITLE}: {code}. Срок действия — 10 минут. Никому не сообщайте код.",
            cte="8bit",
        )
        if config.MAIL_CODE_TO_CONSOLE:
            print(f"[MAIL CODE] {email} ({purpose}): {code}", flush=True)

        if config.MODE == "DEV" and not config.SMTP_HOST:
            config.MAIL_OUTBOX.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = config.MAIL_OUTBOX / f"{uuid4().hex}.eml"
            path.write_bytes(message.as_bytes())
            return
        MailService._deliver(message)

    @staticmethod
    def send_notice(email: str, subject: str, text: str) -> None:
        """Отправить информационное письмо о важном изменении в аккаунте."""
        if config.MODE == "DEV" and not config.SMTP_HOST:
            return
        message = EmailMessage()
        message["Subject"] = subject
        message["To"] = email
        message.set_content(text, cte="8bit")
        MailService._deliver(message)
