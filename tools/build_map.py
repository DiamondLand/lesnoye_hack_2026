"""Собрать локальный справочник карты из Natural Earth и HFLabs."""

import csv
import json
from argparse import ArgumentParser
from pathlib import Path

from shapely import set_precision
from shapely.geometry import mapping, shape

TARGET = Path(__file__).resolve().parents[1] / "src" / "data"
# Первые две цифры КЛАДР соответствуют региону.
CODES = [
    "AD",
    "BA",
    "BU",
    "AL",
    "DA",
    "IN",
    "KB",
    "KL",
    "KC",
    "KR",
    "KO",
    "ME",
    "MO",
    "SA",
    "SE",
    "TA",
    "TY",
    "UD",
    "KK",
    "CE",
    "CU",
    "ALT",
    "KDA",
    "KYA",
    "PRI",
    "STA",
    "KHA",
    "AMU",
    "ARK",
    "AST",
    "BEL",
    "BRY",
    "VLA",
    "VGG",
    "VLG",
    "VOR",
    "IVA",
    "IRK",
    "KGD",
    "KLU",
    "KAM",
    "KEM",
    "KIR",
    "KOS",
    "KGN",
    "KRS",
    "LEN",
    "LIP",
    "MAG",
    "MOS",
    "MUR",
    "NIZ",
    "NGR",
    "NVS",
    "OMS",
    "ORE",
    "ORL",
    "PNZ",
    "PER",
    "PSK",
    "ROS",
    "RYA",
    "SAM",
    "SAR",
    "SAK",
    "SVE",
    "SMO",
    "TAM",
    "TVE",
    "TOM",
    "TUL",
    "TYU",
    "ULY",
    "CHE",
    "ZAB",
    "YAR",
    "MOW",
    "SPE",
    "YEV",
]
REGIONS = {index: f"RU-{code}" for index, code in enumerate(CODES, start=1)}
REGIONS.update({
    83: "RU-NEN",
    86: "RU-KHM",
    87: "RU-CHU",
    89: "RU-YAN",
    91: "RU-CR",
    92: "RU-SV",
    93: "RU-DON",
    94: "RU-LUG",
    95: "RU-ZAP",
    96: "RU-KHE",
})
EXTRA_REGION_FILE = TARGET / "extra_regions.geojson"
EXTRA_REGION_CODES = {"RU-CR", "RU-SV", "RU-DON", "RU-LUG", "RU-ZAP", "RU-KHE"}


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("cities", type=Path, help="Справочник HFLabs city.csv")
    parser.add_argument("regions", type=Path, help="Natural Earth Admin 1 в формате GeoJSON")
    args = parser.parse_args()
    TARGET.mkdir(parents=True, exist_ok=True)
    districts = {}
    cities = []
    with args.cities.open(encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            code = REGIONS[int(row["kladr_id"][:2])]
            name = row["city"] or row["address"].split("г ")[-1]
            districts[code] = row["federal_district"]
            if code in ("RU-BU", "RU-ZAB"):
                districts[code] = "Дальневосточный"
            capital = row["capital_marker"] == "2" or name in {
                "Санкт-Петербург",
                "Москва",
                "Симферополь",
                "Севастополь",
                "Гатчина",
                "Красногорск",
            }
            cities.append(
                [row["kladr_id"], name, code, row["geo_lat"], row["geo_lon"], int(capital)]
            )
    # Natural Earth omits the six Russian subjects added to the local catalogue.
    districts.update({code: "Южный" for code in EXTRA_REGION_CODES})
    with (TARGET / "cities.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["id", "name", "region", "latitude", "longitude", "capital"])
        writer.writerows(cities)

    regions = []
    source = json.loads(args.regions.read_text(encoding="utf-8"))
    for feature in source["features"]:
        values = feature["properties"]
        if values["adm0_a3"] != "RUS":
            continue
        code = values["iso_3166_2"]
        # В исходной выгрузке коды Москвы и области переставлены.
        if values["name_ru"] == "Москва":
            code = "RU-MOW"
        if values["name_ru"] == "Московская область":
            code = "RU-MOS"
        if code in EXTRA_REGION_CODES:
            continue
        if code not in districts:
            continue
        name = "Алтайский край" if code == "RU-ALT" else values["name_ru"]
        polygon = set_precision(shape(feature["geometry"]), 0.0001)
        regions.append(
            {
                "type": "Feature",
                "id": code,
                "properties": {"name": name, "district": districts[code]},
                "geometry": mapping(polygon),
            }
        )
    if EXTRA_REGION_FILE.exists():
        extra = json.loads(EXTRA_REGION_FILE.read_text(encoding="utf-8"))
        regions.extend(extra["features"])
    assert {item["id"] for item in regions} == set(REGIONS.values())
    data = {"type": "FeatureCollection", "features": sorted(regions, key=lambda x: x["id"])}
    (TARGET / "regions.geojson").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
