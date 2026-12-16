from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from src.schema.travel_schema import InputSchema, PlaceSchema


class RegionSchema(BaseModel):
    region_code: str
    name: str
    district: str
    visited: bool
    first_visit: date | None
    color: str


class MarkerSchema(PlaceSchema):
    id: int
    visited_on: date
    position: int
    trip_id: int | None


class MapSchema(BaseModel):
    regions: list[RegionSchema]
    timeline: list[MarkerSchema]


class DistrictSchema(BaseModel):
    name: str
    visited: int
    total: int
    percent: float


class YearSchema(BaseModel):
    year: int
    visits: int
    new_regions: int


class StatisticsSchema(BaseModel):
    visits: int
    cities: int
    regions: int
    total_regions: int
    landmarks: int
    custom_places: int
    country_percent: float
    districts: list[DistrictSchema]
    years: list[YearSchema]
    level: str
    next_level_regions: int | None


class AchievementSchema(BaseModel):
    key: str
    name: str
    description: str
    current: int
    target: int
    unlocked: bool
    unlocked_at: datetime | None = None
    seen: bool = False


class AchievementSeenSchema(InputSchema):
    keys: list[str] | None = Field(default=None, max_length=100)


class AchievementSummarySchema(BaseModel):
    unlocked: int
    total: int
    unseen: int


class StampSchema(BaseModel):
    place: PlaceSchema
    opened_on: date


class CollectionSchema(BaseModel):
    key: str
    name: str
    visited: int
    total: int
    completed: bool
    items: list[PlaceSchema]
    visited_ids: list[str]


class ComparisonSideSchema(BaseModel):
    user_id: int
    display_name: str | None
    city_count: int
    cities: list[PlaceSchema]
    visited_region_codes: list[str]


class ComparisonSchema(BaseModel):
    me: ComparisonSideSchema
    friend: ComparisonSideSchema
    common_cities: list[PlaceSchema]
    only_me: list[PlaceSchema]
    only_friend: list[PlaceSchema]
    winner: Literal["me", "friend", "tie"]
    difference: int
