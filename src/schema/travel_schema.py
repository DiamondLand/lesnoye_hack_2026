from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Kind = Literal["region", "city", "landmark", "custom"]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Emotion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class InputSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class PlaceSchema(BaseModel):
    """Единый формат метки каталога и записи на карте."""

    place_id: str | None
    kind: Kind
    name: str
    latitude: Latitude
    longitude: Longitude
    region_code: str
    city_id: str | None = None


class PointSchema(InputSchema):
    """Собственная точка пользователя или достопримечательность вне каталога."""

    kind: Literal["custom", "landmark"] = "custom"
    name: Name
    latitude: Latitude
    longitude: Longitude
    region_code: str | None = Field(default=None, max_length=8)
    city_id: str | None = Field(default=None, max_length=64)


class LocationSchema(InputSchema):
    place_id: str | None = Field(default=None, min_length=1, max_length=64)
    point: PointSchema | None = None

    @model_validator(mode="after")
    def check_place(self):
        if bool(self.place_id) == bool(self.point):
            raise ValueError("Укажите place_id из каталога или свою точку point")
        return self


class VisitUpdateSchema(InputSchema):
    location: LocationSchema | None = None
    visited_on: date | None = None
    trip_id: int | None = Field(default=None, ge=1)
    position: int | None = Field(default=None, ge=0, le=100000)
    memory: str | None = Field(default=None, max_length=10000)
    emotions: list[Emotion] | None = Field(default=None, max_length=12)
    rating: int | None = Field(default=None, ge=1, le=5)
    photo_ids: list[Annotated[int, Field(ge=1)]] | None = Field(default=None, max_length=30)

    @field_validator("location", "visited_on", "position", "emotions", "photo_ids")
    @classmethod
    def check_required(cls, value):
        if value is None:
            raise ValueError("Поле нельзя обнулить")
        return value

    @field_validator("visited_on")
    @classmethod
    def check_date(cls, value: date):
        if value > date.today():
            raise ValueError("Дата посещения ещё не наступила")
        return value


class VisitCreateSchema(VisitUpdateSchema):
    location: LocationSchema
    visited_on: date | None = None
    planned: bool = False
    position: int = Field(default=0, ge=0, le=100000)
    emotions: list[Emotion] = Field(default_factory=list, max_length=12)
    photo_ids: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def check_planned(self):
        if self.planned:
            if self.trip_id is None:
                raise ValueError("Укажите поездку для места маршрута")
        elif self.visited_on is None:
            raise ValueError("Укажите дату посещения")
        return self


class VisitSchema(PlaceSchema):
    id: int
    visited_on: date
    planned: bool = False
    position: int
    trip_id: int | None
    memory: str | None
    emotions: list[str]
    rating: int | None
    photo_ids: list[int]
    created_at: datetime
    updated_at: datetime
    version: int


class TripUpdateSchema(InputSchema):
    title: Title | None = None
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("title")
    @classmethod
    def check_title(cls, value):
        if value is None:
            raise ValueError("Укажите название поездки")
        return value


class TripCreateSchema(TripUpdateSchema):
    title: Title


class TripReorderSchema(InputSchema):
    visit_ids: list[Annotated[int, Field(ge=1)]] = Field(min_length=1, max_length=500)


TransportMode = Literal["auto", "car", "plane", "boat"]


class TripTransportSchema(InputSchema):
    from_visit_id: int = Field(ge=1)
    to_visit_id: int = Field(ge=1)
    mode: TransportMode


class RouteSectionSchema(BaseModel):
    mode: Literal["car", "plane", "boat"]
    coordinates: list[tuple[Longitude, Latitude]]


class RouteLegSchema(BaseModel):
    from_visit_id: int
    to_visit_id: int
    requested_mode: TransportMode
    mode: Literal["car", "plane", "boat"]
    status: Literal["routed", "planned", "suggested", "unavailable"]
    message: str
    distance_m: float | None = None
    duration_s: float | None = None
    sections: list[RouteSectionSchema] = Field(default_factory=list)


class TripSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    transport_modes: dict[str, TransportMode] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class RouteSchema(TripSchema):
    visits: list[VisitSchema]


class SuggestionSchema(BaseModel):
    region: PlaceSchema | None
    city: PlaceSchema | None
    landmark: PlaceSchema | None


class PhotoSchema(BaseModel):
    id: int
    visit_id: int | None
    latitude: Latitude | None
    longitude: Longitude | None
    taken_at: datetime | None
    suggestion: SuggestionSchema | None
    created_at: datetime


class PhotoImportSchema(InputSchema):
    """Если место или дата не указаны, используем подсказку и дату из EXIF."""

    location: LocationSchema | None = None
    visited_on: date | None = None
    trip_id: int | None = Field(default=None, ge=1)
    position: int = Field(default=0, ge=0, le=100000)
