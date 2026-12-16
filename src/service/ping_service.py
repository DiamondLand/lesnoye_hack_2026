class PingService:
    """Сервис с минимальной проверкой доступности приложения."""

    @staticmethod
    async def ping() -> dict[str, str]:
        return {"message": "pong"}
