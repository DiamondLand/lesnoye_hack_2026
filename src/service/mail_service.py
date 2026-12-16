import smtplib
import ssl
from email.message import EmailMessage
from html import escape
from uuid import uuid4

from fastapi import HTTPException

from src.core import config


class MailService:
    BRAND = "Пунктир"

    @staticmethod
    def _render_html(title: str, text: str, code: str | None = None) -> str:
        # Вся информация доступна и при отключённой загрузке картинок.
        description = escape(text).replace("\n", "<br>")
        code_block = ""
        if code is not None:
            code_block = f"""
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                     style="margin-top:24px;background-color:#eef2ff;border-radius:14px;">
                <tr>
                  <td align="center" style="padding:20px 4px;">
                    <div class="code" dir="ltr" style="font-family:Consolas,'Courier New',monospace;
                         font-size:40px;line-height:50px;font-weight:bold;letter-spacing:6px;
                         padding-left:6px;color:#2745c4;white-space:nowrap;">{escape(code)}</div>
                    <p style="margin:6px 0 0;font-size:14px;line-height:20px;color:#455375;">
                      Код действует <strong>10 минут</strong>
                    </p>
                  </td>
                </tr>
              </table>
              <p style="margin:24px 0 0;font-size:14px;line-height:22px;color:#57607a;">
                Никому не сообщайте код. Если вы его не запрашивали,
                просто проигнорируйте письмо.
              </p>"""

        return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>
    @media only screen and (max-width:480px) {{
      .wrapper {{ padding:16px 10px !important; }}
      .header {{ padding:20px !important; }}
      .body {{ padding:24px 20px !important; }}
      .heading {{ font-size:25px !important; line-height:31px !important; }}
      .code {{ font-size:34px !important; letter-spacing:4px !important; }}
    }}
  </style>
</head>
<body style="margin:0;padding:0;background-color:#f3f5f9;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="background-color:#f3f5f9;font-family:'Segoe UI',Arial,sans-serif;">
    <tr>
      <td class="wrapper" align="center" style="padding:40px 12px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
               style="max-width:540px;border-spacing:0;">
          <tr>
            <td class="header" bgcolor="#111a3a" style="padding:25px 36px;border-radius:20px 20px 0 0;
                background-color:#111a3a;background-image:linear-gradient(115deg,#20316a,#0a0d17);">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td style="font-family:Georgia,'Times New Roman',serif;color:#eef1f8;
                      font-size:32px;line-height:40px;">{MailService.BRAND}<span
                      style="color:#e6c384;">·</span></td>
                  <td width="38%" aria-hidden="true">
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
                           style="font-size:0;line-height:0;">
                      <tr>
                        <td width="10"><div style="width:6px;height:6px;border:2px solid #e6c384;
                            border-radius:50%;"></div></td>
                        <td><div style="border-top:2px dotted #e6c384;"></div></td>
                        <td width="10"><div style="width:6px;height:6px;border:2px solid #e6c384;
                            border-radius:50%;"></div></td>
                        <td><div style="border-top:2px dotted #e6c384;"></div></td>
                        <td width="10"><div style="width:10px;height:10px;background-color:#e6c384;
                            border-radius:50%;"></div></td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td class="body" align="left" bgcolor="#ffffff"
                style="background-color:#ffffff;padding:32px 36px;border-radius:0 0 20px 20px;
                       font-family:'Segoe UI',Arial,sans-serif;overflow-wrap:anywhere;">
              <h1 class="heading" style="font-family:Georgia,'Times New Roman',serif;
                  margin:0 0 12px;font-size:30px;font-weight:normal;line-height:38px;
                  color:#141a2e;">{escape(title)}</h1>
              <p style="margin:0;font-size:16px;line-height:24px;color:#384361;">{description}</p>
              {code_block}
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:20px 8px;font-size:13px;line-height:20px;
                color:#57607a;">Пунктир — ваша история путешествий</td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    @staticmethod
    def _message(email: str, title: str, text: str, code: str | None = None) -> EmailMessage:
        message = EmailMessage()
        message["Subject"] = f"{title} — {MailService.BRAND}"
        message["To"] = email
        plain = text
        if code is not None:
            plain += (
                f"\n\nКод подтверждения: {code}\nКод действует 10 минут.\n\n"
                "Никому не сообщайте код. Если вы его не запрашивали, "
                "просто проигнорируйте письмо."
            )
        message.set_content(plain)
        message.add_alternative(MailService._render_html(title, text, code), subtype="html")
        return message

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
                "Введите этот код в Пунктире, чтобы создать аккаунт.",
            ),
            "password": (
                "Восстановление пароля",
                "Введите этот код в Пунктире, чтобы задать новый пароль.",
            ),
            "password_change": (
                "Подтвердите смену пароля",
                "Введите этот код в настройках профиля, чтобы сменить пароль.",
            ),
            "email_change": (
                "Подтвердите новую почту",
                "Введите этот код в настройках профиля, чтобы привязать новый адрес.",
            ),
            "delete_account": (
                "Подтвердите удаление аккаунта",
                (
                    "Введите код, только если хотите навсегда удалить аккаунт, "
                    "все поездки и фотографии."
                ),
            ),
        }
        title, description = templates.get(
            purpose, ("Код подтверждения", "Введите этот код в Пунктире.")
        )
        message = MailService._message(email, title, description, code)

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

        MailService._deliver(MailService._message(email, subject, text))
