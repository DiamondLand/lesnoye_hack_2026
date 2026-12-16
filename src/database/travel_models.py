from datetime import date

from tortoise import fields

from src.core.abstract import BaseORM


class TripORM(BaseORM):
    """Поездка объединяет посещения и запланированные места маршрута."""

    user = fields.ForeignKeyField("models.UserORM", related_name="trips")
    title: str = fields.CharField(max_length=150)
    description: str | None = fields.TextField(null=True)
    transport_modes: dict = fields.JSONField(default=dict)

    class Meta:
        table = "trip"


class VisitORM(BaseORM):
    """Запись дневника или запланированная остановка маршрута."""

    user = fields.ForeignKeyField("models.UserORM", related_name="visits")
    trip = fields.ForeignKeyField("models.TripORM", related_name="visits", null=True)
    place_id: str | None = fields.CharField(max_length=64, null=True)
    region_code: str = fields.CharField(max_length=8)
    city_id: str | None = fields.CharField(max_length=64, null=True)
    kind: str = fields.CharField(max_length=16)
    name: str = fields.CharField(max_length=200)
    latitude: float = fields.FloatField()
    longitude: float = fields.FloatField()
    visited_on: date = fields.DateField()
    # Запланированная остановка маршрута не считается посещением и не влияет на карту и прогресс.
    planned: bool = fields.BooleanField(default=False)
    # Порядок остановок, если за один день было несколько посещений.
    position: int = fields.IntField(default=0)
    memory: str | None = fields.TextField(null=True)
    emotions: list[str] = fields.JSONField(default=list)
    rating: int | None = fields.SmallIntField(null=True)

    class Meta:
        table = "visit"
        ordering = ("visited_on", "position", "id")
        indexes = (("user", "visited_on"), ("trip", "visited_on"))


class PhotoORM(BaseORM):
    """Снимок остаётся черновиком, пока пользователь не выберет посещение."""

    user = fields.ForeignKeyField("models.UserORM", related_name="photos")
    visit = fields.ForeignKeyField("models.VisitORM", related_name="photos", null=True)
    latitude: float | None = fields.FloatField(null=True)
    longitude: float | None = fields.FloatField(null=True)
    # EXIF обычно хранит местное время без часового пояса.
    taken_at: str | None = fields.CharField(max_length=32, null=True)
    image: bytes = fields.BinaryField()

    class Meta:
        table = "photo"
        indexes = (("user", "visit"),)
