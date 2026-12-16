import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from src.core import config


class MailService:
    BRAND = "Пунктир"
    LOGO_PATH = Path(__file__).parent / "assets" / "punktir-logo.png"

    @staticmethod
    def _render_html(
        title: str,
        content: str,
        logo_cid: str | None = None,
    ) -> str:
        logo = (
            f'''
            <img src="cid:{logo_cid}"
                 width="64" height="64"
                 alt="Пунктир"
                 style="border-radius:16px; display:block; margin:0 auto 16px;">
            '''
            if logo_cid else '''
            <div style="
                width:64px;
                height:64px;
                line-height:64px;
                margin:0 auto 16px;
                border-radius:16px;
                background-color:#d9bd80;
                color:#103f30;
                font-size:42px;
                font-weight:700;
                text-align:center;
            ">П</div>
            '''
        )

        return f"""
        <!DOCTYPE html>
        <html lang="ru">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport"
                  content="width=device-width, initial-scale=1.0">
            <title>{escape(title)}</title>
        </head>
        <body style="
            margin:0;
            padding:0;
            background-color:#edf2ee;
            font-family:Arial, Helvetica, sans-serif;
            color:#243b30;
        ">
            <table role="presentation" width="100%"
                   cellspacing="0" cellpadding="0"
                   style="background-color:#edf2ee;">
                <tr>
                    <td align="center" style="padding:32px 12px;">

                        <table role="presentation" width="100%"
                               cellspacing="0" cellpadding="0"
                               style="
                                   max-width:540px;
                                   background-color:#ffffff;
                                   border-radius:20px;
                                   overflow:hidden;
                               ">

                            <tr>
                                <td align="center" style="
                                    background-color:#103f30;
                                    padding:32px 24px;
                                ">
                                    {logo}

                                    <div style="
                                        font-size:32px;
                                        font-weight:700;
                                        color:#ffffff;
                                    ">
                                        Пунктир
                                    </div>

                                    <div style="
                                        margin-top:8px;
                                        font-size:14px;
                                        color:#c9dbca;
                                    ">
                                        Вся страна. Твоя история.
                                    </div>
                                </td>
                            </tr>

                            <tr>
                                <td style="padding:32px 28px;">
                                    <h1 style="
                                        font-size:24px;
                                        line-height:1.3;
                                        color:#103f30;
                                        margin:0 0 20px;
                                    ">
                                        {escape(title)}
                                    </h1>

                                    {content}

                                    <div style="
                                        margin-top:28px;
                                        padding-top:24px;
                                        border-top:1px solid #e4e9e5;
                                        font-size:13px;
                                        line-height:1.6;
                                        color:#718078;
                                        text-align:center;
                                    ">
                                        С заботой о ваших путешествиях,<br>
                                        <strong>команда «Пунктир»</strong>
                                    </div>
                                </td>
                            </tr>
                        </table>

                        <div style="
                            margin-top:24px;
                            font-size:12px;
                            line-height:1.6;
                            color:#829087;
                            text-align:center;
                        ">
                            Это автоматическое сообщение.<br>
                            Пожалуйста, не отвечайте на него.
                        </div>

                    </td>
                </tr>
            </table>
        </body>
        </html>
        """

    @staticmethod
    def _set_body(
        message: EmailMessage,
        title: str,
        plain_text: str,
        content: str,
    ) -> None:
        logo_exists = MailService.LOGO_PATH.is_file()
        logo_cid = make_msgid() if logo_exists else None

        html = MailService._render_html(
            title=title,
            content=content,
            logo_cid=logo_cid[1:-1] if logo_cid else None,
        )

        # Текстовая версия для клиентов без поддержки HTML.
        message.set_content(plain_text)

        # Основная HTML-версия письма.
        message.add_alternative(html, subtype="html")

        # Встраиваем логотип непосредственно в письмо.
        if logo_cid:
            html_part = message.get_payload()[-1]

            html_part.add_related(
                MailService.LOGO_PATH.read_bytes(),
                maintype="image",
                subtype="png",
                cid=logo_cid,
                disposition="inline",
                filename="punktir-logo.png",
            )

    @staticmethod
    def _deliver(message: EmailMessage) -> None:
        if not config.SMTP_HOST or not config.SMTP_FROM:
            raise HTTPException(503, "Не настроена отправка почты")

        message["From"] = config.SMTP_FROM
        context = ssl.create_default_context()

        if config.SMTP_SECURITY == "ssl":
            client = smtplib.SMTP_SSL(
                config.SMTP_HOST,
                config.SMTP_PORT,
                timeout=10,
                context=context,
            )
        else:
            client = smtplib.SMTP(
                config.SMTP_HOST,
                config.SMTP_PORT,
                timeout=10,
            )

        with client:
            if config.SMTP_SECURITY == "starttls":
                client.starttls(context=context)

            if config.SMTP_USER:
                client.login(
                    config.SMTP_USER,
                    config.SMTP_PASSWORD,
                )

            client.send_message(message)

    @staticmethod
    def send_code(email: str, purpose: str, code: str) -> None:
        templates = {
            "register": (
                "Подтвердите регистрацию",
                ("Ещё один шаг — и можно отправляться в путешествие! "
                 "Введите код подтверждения, чтобы создать аккаунт."),
            ),
            "password": (
                "Восстановление пароля",
                ("Поможем вернуться к вашей истории путешествий. "
                 "Введите код подтверждения, чтобы установить новый пароль."),
            ),
            "password_change": (
                "Подтвердите смену пароля",
                "Используйте код ниже, чтобы установить новый пароль.",
            ),
            "email_change": (
                "Подтвердите электронную почту",
                ("Введите код, чтобы подтвердить новый адрес "
                 "электронной почты."),
            ),
            "delete_account": (
                "Подтвердите удаление аккаунта",
                ("Вы запросили удаление своего аккаунта. "
                 "Введите код, если действительно хотите продолжить."),
            ),
        }

        title, description = templates.get(
            purpose,
            (
                "Код подтверждения",
                "Введите код ниже, чтобы подтвердить действие.",
            ),
        )

        content = f"""
            <p style="
                margin:0 0 24px;
                font-size:15px;
                line-height:1.7;
                color:#47584d;
            ">
                {escape(description)}
            </p>

            <table role="presentation" width="100%"
                   cellspacing="0" cellpadding="0"
                   style="
                       background-color:#edf4e0;
                       border:1px solid #dfe9ce;
                       border-radius:16px;
                   ">
                <tr>
                    <td align="center" style="padding:26px 12px;">

                        <div style="
                            font-size:13px;
                            color:#61745b;
                        ">
                            Ваш код подтверждения
                        </div>

                        <div style="
                            margin:16px 0;
                            font-size:36px;
                            font-weight:700;
                            letter-spacing:7px;
                            color:#103f30;
                        ">
                            {escape(code)}
                        </div>

                        <div style="
                            font-size:13px;
                            color:#61745b;
                        ">
                            Действителен 10 минут
                        </div>

                    </td>
                </tr>
            </table>

            <p style="
                margin:24px 0 0;
                font-size:13px;
                line-height:1.7;
                color:#718078;
            ">
                Никому не сообщайте этот код.
                Если вы не запрашивали его,
                просто проигнорируйте письмо.
            </p>
        """

        message = EmailMessage()
        message["Subject"] = f"{title} — Пунктир"
        message["To"] = email

        MailService._set_body(
            message=message,
            title=title,
            plain_text=(
                f"{description}\n\n"
                f"Код подтверждения: {code}\n"
                "Срок действия — 10 минут.\n\n"
                "Никому не сообщайте этот код.\n\n"
                "Команда «Пунктир»"
            ),
            content=content,
        )

        if config.MODE == "DEV" and config.MAIL_CODE_TO_CONSOLE:
            print(
                f"[MAIL CODE] {email} ({purpose}): {code}",
                flush=True,
            )

        if config.MODE == "DEV" and not config.SMTP_HOST:
            config.MAIL_OUTBOX.mkdir(
                mode=0o700,
                parents=True,
                exist_ok=True,
            )

            path = config.MAIL_OUTBOX / f"{uuid4().hex}.eml"
            path.write_bytes(message.as_bytes())
            return

        MailService._deliver(message)

    @staticmethod
    def send_notice(email: str, subject: str, text: str) -> None:
        if config.MODE == "DEV" and not config.SMTP_HOST:
            return

        message = EmailMessage()
        message["Subject"] = f"{subject} — Пунктир"
        message["To"] = email

        formatted_text = escape(text).replace("\n", "<br>")

        MailService._set_body(
            message=message,
            title=subject,
            plain_text=text,
            content=f"""
                <p style="
                    margin:0;
                    font-size:15px;
                    line-height:1.7;
                    color:#47584d;
                ">
                    {formatted_text}
                </p>
            """,
        )

        MailService._deliver(message)
