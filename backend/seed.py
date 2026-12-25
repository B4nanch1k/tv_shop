import json
from pathlib import Path
from backend.database import get_connection

TVS_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "tvs.json"


def seed_tvs_if_empty(force_update: bool = False) -> None:
    if not TVS_JSON_PATH.exists():
        return

    raw_data = json.loads(TVS_JSON_PATH.read_text(encoding="utf-8"))
    items = raw_data if isinstance(raw_data, list) else raw_data.get("items", [])

    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) AS cnt FROM tvs").fetchone()["cnt"]
        if count > 0 and not force_update:
            # Проверяем, не застряли ли все записи на дефолте 10..20
            distinct_ranges = conn.execute(
                "SELECT COUNT(DISTINCT room_min || '-' || room_max) AS c FROM tvs"
            ).fetchone()["c"]
            if distinct_ranges > 1:
                return

        for item in items:
            tv_id = item.get("id") or item.get("slug")
            if not tv_id:
                continue

            room_min = item.get("room_min", item.get("roomMin", 10))
            room_max = item.get("room_max", item.get("roomMax", 20))
            description = item.get("description", item.get("desc", ""))
            image = item.get("image", "assets/tv-placeholder.svg")

            specs = dict(item.get("specs") or {})
            if "hz" in item and "refresh_rate" not in specs:
                specs["refresh_rate"] = f"{item['hz']} Гц"
            if "ports" in item and "ports" not in specs:
                specs["ports"] = item["ports"]
            if "roomLabel" in item and "room_label" not in specs:
                specs["room_label"] = item["roomLabel"]

            conn.execute(
                """
                INSERT INTO tvs (
                    id, title, brand, diagonal, room_min, room_max,
                    resolution, price, image, description, specs_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    brand = excluded.brand,
                    diagonal = excluded.diagonal,
                    room_min = excluded.room_min,
                    room_max = excluded.room_max,
                    resolution = excluded.resolution,
                    price = excluded.price,
                    image = excluded.image,
                    description = excluded.description,
                    specs_json = excluded.specs_json
                """,
                (
                    tv_id,
                    item.get("title", "Телевизор"),
                    item.get("brand", "TVShop"),
                    int(item.get("diagonal", 43)),
                    int(room_min),
                    int(room_max),
                    item.get("resolution", "4K UHD"),
                    int(item.get("price", 0)),
                    image,
                    description,
                    json.dumps(specs, ensure_ascii=False),
                ),
            )