"""SQLite data cleaning, indexing, search, valuation, and analytics service."""

from __future__ import annotations

import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "houses.db"

KNOWN_HOUSE_TYPES = {"電梯大樓", "透天厝", "華廈", "別墅", "公寓", "農舍", "車位", "其他"}

SORT_COLUMN_MAP = {
    "price_wan": "price_wan",
    "unit_price_wan": "unit_price_wan",
    "gross_ping": "gross_ping",
    "age_years": "age_years",
    "rooms": "rooms",
    "region": "region",
}


def parse_price_wan(text: Any) -> float | None:
    """Parse price strings like '1,158萬' or '1.2億' into 萬 (10k NTD)."""
    if text is None:
        return None
    s = str(text).strip().replace(",", "")
    yi_match = re.search(r"([\d.]+)\s*億", s)
    wan_match = re.search(r"([\d.]+)\s*萬", s)
    total = 0.0
    matched = False
    if yi_match:
        total += float(yi_match.group(1)) * 10000.0
        matched = True
    if wan_match:
        total += float(wan_match.group(1))
        matched = True
    if matched:
        return round(total, 2)
    plain = re.search(r"^[\d.]+$", s)
    return round(float(s), 2) if plain else None


def parse_ping(text: Any) -> float | None:
    """Parse area strings like '權狀41.5坪' or '主建21.3坪' into float."""
    if text is None:
        return None
    m = re.search(r"([\d,.]+)\s*坪", str(text))
    if not m:
        return None
    val = float(m.group(1).replace(",", ""))
    return round(val, 2) if val > 0 else None


def parse_age_years(text: Any) -> float | None:
    """Parse age strings like '12年', '6個月', '1個月內' into years."""
    if text is None:
        return None
    s = str(text).strip()
    if not s or s == "-":
        return None
    year_m = re.search(r"([\d.]+)\s*年", s)
    if year_m:
        return round(float(year_m.group(1)), 2)
    month_m = re.search(r"([\d.]+)\s*個月", s)
    if month_m:
        return round(float(month_m.group(1)) / 12.0, 2)
    return None


def parse_layout(text: Any) -> tuple[int | None, int | None, int | None]:
    """Parse layout strings like '3房2廳1衛' into (rooms, halls, baths)."""
    if text is None:
        return None, None, None
    s = str(text).strip()
    r = re.search(r"(\d+)\s*房", s)
    h = re.search(r"(\d+)\s*廳", s)
    b = re.search(r"(\d+)\s*衛", s)
    return (
        int(r.group(1)) if r else None,
        int(h.group(1)) if h else None,
        int(b.group(1)) if b else None,
    )


def parse_floor(text: Any) -> tuple[int | None, int | None]:
    """Parse floor strings like '3F/15F' or 'B1/12F' into (floor_num, total_floors)."""
    if text is None:
        return None, None
    s = str(text).strip()
    m = re.search(r"(B?\d+)F\s*/\s*(\d+)F", s, re.IGNORECASE)
    if not m:
        return None, None
    raw_floor, raw_total = m.group(1).upper(), int(m.group(2))
    floor_num = -int(raw_floor[1:]) if raw_floor.startswith("B") else int(raw_floor)
    return floor_num, raw_total


def extract_house_id(link: Any, fallback_idx: int) -> str:
    """Extract stable 591 house ID from URL, falling back to row index."""
    if link:
        m = re.search(r"/(\d+)\.html", str(link))
        if m:
            return f"591_{m.group(1)}"
        return f"url_{hash(str(link))}"
    return f"row_{fallback_idx}"


def _normalize_raw_row(row: tuple[Any, ...], idx: int) -> dict[str, Any]:
    """Normalize one raw row from `taoyuan`, repairing shifted attribute columns."""
    (
        region,
        title,
        address,
        price_text,
        link,
        image_url,
        raw_type,
        raw_layout,
        raw_gross,
        raw_main,
        raw_age,
        raw_floor,
    ) = row

    attrs = [raw_type, raw_layout, raw_gross, raw_main, raw_age, raw_floor]
    house_type = None
    layout = None
    gross_text = None
    main_text = None
    age_text = None
    floor_text = None

    for val in attrs:
        if val is None:
            continue
        s = str(val).strip()
        if not s or s == "-":
            continue
        if s in KNOWN_HOUSE_TYPES and house_type is None:
            house_type = s
        elif ("房" in s or "廳" in s or "開放式" in s) and layout is None:
            layout = s
        elif "權狀" in s and gross_text is None:
            gross_text = s
        elif "主建" in s and main_text is None:
            main_text = s
        elif ("年" in s or "個月" in s) and "/" not in s and age_text is None:
            age_text = s
        elif ("F" in s.upper() or "樓" in s) and floor_text is None:
            floor_text = s

    if house_type is None:
        title_str = str(title or "")
        house_type = "車位" if "車位" in title_str else "其他"

    price_wan = parse_price_wan(price_text)
    gross_ping = parse_ping(gross_text)
    main_ping = parse_ping(main_text)
    unit_price_wan = (
        round(price_wan / gross_ping, 2)
        if price_wan is not None and gross_ping is not None and gross_ping > 0
        else None
    )
    rooms, halls, baths = parse_layout(layout)
    age_years = parse_age_years(age_text)
    floor_num, total_floors = parse_floor(floor_text)

    return {
        "source": "591",
        "house_id": extract_house_id(link, idx),
        "region": (str(region).strip() if region else "未分類"),
        "title": str(title or "").strip(),
        "address": str(address or "").strip(),
        "price_text": str(price_text or "").strip(),
        "price_wan": price_wan,
        "link": str(link or "").strip(),
        "image_url": str(image_url or "").strip(),
        "house_type": house_type,
        "layout": layout or "-",
        "rooms": rooms,
        "halls": halls,
        "baths": baths,
        "gross_ping": gross_ping,
        "main_ping": main_ping,
        "unit_price_wan": unit_price_wan,
        "age_text": age_text or "-",
        "age_years": age_years,
        "floor_text": floor_text or "-",
        "floor_num": floor_num,
        "total_floors": total_floors,
        "created_at": "",
    }


class HouseDatabaseService:
    """Service layer managing cleaned house data, queries, valuation, and analytics."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.ensure_initialized()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def ensure_initialized(self) -> None:
        """Create supporting tables and build `houses_clean` if missing."""
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS favorites (
                    house_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_listings (
                    house_id TEXT PRIMARY KEY,
                    region TEXT NOT NULL,
                    title TEXT NOT NULL,
                    address TEXT NOT NULL,
                    price_text TEXT NOT NULL,
                    price_wan REAL NOT NULL,
                    link TEXT DEFAULT '',
                    image_url TEXT DEFAULT '',
                    house_type TEXT NOT NULL,
                    layout TEXT NOT NULL,
                    rooms INTEGER,
                    halls INTEGER,
                    baths INTEGER,
                    gross_ping REAL NOT NULL,
                    main_ping REAL,
                    unit_price_wan REAL,
                    age_text TEXT NOT NULL,
                    age_years REAL,
                    floor_text TEXT NOT NULL,
                    floor_num INTEGER,
                    total_floors INTEGER,
                    created_at TEXT NOT NULL
                )
                """
            )
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='houses_clean'"
            ).fetchone()
        if not exists:
            self.rebuild_clean_table()

    def rebuild_clean_table(self) -> dict[str, int]:
        """Rebuild `houses_clean` from raw `taoyuan` + `user_listings`, deduplicated."""
        with self.connect() as conn:
            has_raw = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='taoyuan'"
            ).fetchone()
            raw_rows = (
                conn.execute(
                    'SELECT "區域", "標題", "地址", "金額", "連結", "圖片", '
                    '"房型", "格局", "權狀", "主建", "屋齡", "樓層" FROM "taoyuan"'
                ).fetchall()
                if has_raw
                else []
            )

            deduped: dict[str, dict[str, Any]] = {}
            for idx, r in enumerate(raw_rows):
                item = _normalize_raw_row(tuple(r), idx)
                deduped[item["house_id"]] = item

            user_rows = conn.execute("SELECT * FROM user_listings").fetchall()
            for r in user_rows:
                item = dict(r)
                item["source"] = "user"
                deduped[item["house_id"]] = item

            conn.execute("DROP TABLE IF EXISTS houses_clean")
            conn.execute(
                """
                CREATE TABLE houses_clean (
                    house_id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    region TEXT NOT NULL,
                    title TEXT NOT NULL,
                    address TEXT NOT NULL,
                    price_text TEXT NOT NULL,
                    price_wan REAL,
                    link TEXT,
                    image_url TEXT,
                    house_type TEXT NOT NULL,
                    layout TEXT,
                    rooms INTEGER,
                    halls INTEGER,
                    baths INTEGER,
                    gross_ping REAL,
                    main_ping REAL,
                    unit_price_wan REAL,
                    age_text TEXT,
                    age_years REAL,
                    floor_text TEXT,
                    floor_num INTEGER,
                    total_floors INTEGER,
                    created_at TEXT
                )
                """
            )
            records = list(deduped.values())
            conn.executemany(
                """
                INSERT INTO houses_clean (
                    house_id, source, region, title, address, price_text, price_wan,
                    link, image_url, house_type, layout, rooms, halls, baths,
                    gross_ping, main_ping, unit_price_wan, age_text, age_years,
                    floor_text, floor_num, total_floors, created_at
                ) VALUES (
                    :house_id, :source, :region, :title, :address, :price_text, :price_wan,
                    :link, :image_url, :house_type, :layout, :rooms, :halls, :baths,
                    :gross_ping, :main_ping, :unit_price_wan, :age_text, :age_years,
                    :floor_text, :floor_num, :total_floors, :created_at
                )
                """,
                records,
            )
            for col in ("region", "house_type", "price_wan", "gross_ping", "unit_price_wan", "age_years", "rooms", "source"):
                conn.execute(f"CREATE INDEX idx_hc_{col} ON houses_clean({col})")

            return {
                "raw_count": len(raw_rows),
                "clean_count": len(records),
                "user_count": len(user_rows),
            }

    def get_filter_options(self) -> dict[str, list[str]]:
        """Return distinct regions and house types ordered by listing count."""
        with self.connect() as conn:
            regions = [
                r[0]
                for r in conn.execute(
                    "SELECT region FROM houses_clean GROUP BY region ORDER BY COUNT(*) DESC"
                ).fetchall()
            ]
            house_types = [
                r[0]
                for r in conn.execute(
                    "SELECT house_type FROM houses_clean GROUP BY house_type ORDER BY COUNT(*) DESC"
                ).fetchall()
            ]
        return {"regions": regions, "house_types": house_types}

    def get_overview_stats(self) -> dict[str, Any]:
        """Return overall dataset counts for the header badge."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_count,
                    SUM(CASE WHEN source = 'user' THEN 1 ELSE 0 END) AS user_count,
                    (SELECT COUNT(*) FROM favorites) AS fav_count
                FROM houses_clean
                """
            ).fetchone()
        return dict(row)

    @staticmethod
    def _build_where_clause(filters: dict[str, Any]) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        keyword = (filters.get("keyword") or "").strip()
        if keyword:
            clauses.append("(h.title LIKE ? OR h.address LIKE ? OR h.region LIKE ?)")
            like = f"%{keyword}%"
            params.extend([like, like, like])

        region = filters.get("region")
        if region and region != "全部":
            clauses.append("h.region = ?")
            params.append(region)

        house_type = filters.get("house_type")
        if house_type and house_type != "全部":
            clauses.append("h.house_type = ?")
            params.append(house_type)

        source = filters.get("source")
        if source == "僅591":
            clauses.append("h.source = '591'")
        elif source == "自建刊登":
            clauses.append("h.source = 'user'")

        rooms_filter = filters.get("rooms")
        if rooms_filter and rooms_filter != "不限":
            if rooms_filter == "4房以上":
                clauses.append("h.rooms >= 4")
            else:
                m = re.match(r"(\d+)", str(rooms_filter))
                if m:
                    clauses.append("h.rooms = ?")
                    params.append(int(m.group(1)))

        numeric_bounds = [
            ("min_price", "h.price_wan >= ?"),
            ("max_price", "h.price_wan <= ?"),
            ("min_unit_price", "h.unit_price_wan >= ?"),
            ("max_unit_price", "h.unit_price_wan <= ?"),
            ("min_ping", "h.gross_ping >= ?"),
            ("max_ping", "h.gross_ping <= ?"),
            ("max_age", "h.age_years <= ?"),
        ]
        for key, expr in numeric_bounds:
            val = filters.get(key)
            if val is not None and val != "":
                clauses.append(expr)
                params.append(float(val))

        if filters.get("favorites_only"):
            clauses.append("f.house_id IS NOT NULL")

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def search_houses(
        self,
        filters: dict[str, Any],
        sort_by: str = "price_wan",
        sort_dir: str = "ASC",
        page: int = 1,
        page_size: int = 100,
    ) -> dict[str, Any]:
        """Search listings with pagination and summary KPIs."""
        where_sql, params = self._build_where_clause(filters)
        sort_col = SORT_COLUMN_MAP.get(sort_by, "price_wan")
        direction = "DESC" if str(sort_dir).upper() == "DESC" else "ASC"
        order_sql = f"ORDER BY CASE WHEN h.{sort_col} IS NULL THEN 1 ELSE 0 END, h.{sort_col} {direction}, h.house_id ASC"
        offset = max(0, (page - 1) * page_size)

        base_from = "FROM houses_clean h LEFT JOIN favorites f ON h.house_id = f.house_id"
        with self.connect() as conn:
            summary = dict(
                conn.execute(
                    f"""
                    SELECT
                        COUNT(*) AS total_matches,
                        AVG(h.price_wan) AS avg_price,
                        AVG(h.unit_price_wan) AS avg_unit_price,
                        AVG(h.gross_ping) AS avg_ping
                    {base_from}
                    {where_sql}
                    """,
                    params,
                ).fetchone()
            )
            rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT h.*, CASE WHEN f.house_id IS NOT NULL THEN 1 ELSE 0 END AS is_favorite
                    {base_from}
                    {where_sql}
                    {order_sql}
                    LIMIT ? OFFSET ?
                    """,
                    params + [page_size, offset],
                ).fetchall()
            ]

            unit_prices = [
                r[0]
                for r in conn.execute(
                    f"""
                    SELECT h.unit_price_wan
                    {base_from}
                    {where_sql} {"AND" if where_sql else "WHERE"} h.unit_price_wan IS NOT NULL
                    ORDER BY h.unit_price_wan
                    """,
                    params,
                ).fetchall()
            ]
        median_unit = None
        if unit_prices:
            mid = len(unit_prices) // 2
            median_unit = (
                unit_prices[mid]
                if len(unit_prices) % 2 == 1
                else round((unit_prices[mid - 1] + unit_prices[mid]) / 2.0, 2)
            )
        summary["median_unit_price"] = median_unit
        return {"summary": summary, "rows": rows}

    def export_filtered_df(self, filters: dict[str, Any], limit: int = 50000) -> pd.DataFrame:
        """Return matching rows as a DataFrame for CSV export."""
        where_sql, params = self._build_where_clause(filters)
        with self.connect() as conn:
            df = pd.read_sql_query(
                f"""
                SELECT h.house_id AS 物件編號, h.source AS 來源, h.region AS 區域,
                       h.title AS 標題, h.address AS 地址, h.price_wan AS 總價_萬,
                       h.unit_price_wan AS 單價_萬每坪, h.house_type AS 房型,
                       h.layout AS 格局, h.gross_ping AS 權狀坪數,
                       h.main_ping AS 主建坪數, h.age_years AS 屋齡_年,
                       h.floor_text AS 樓層, h.link AS 連結
                FROM houses_clean h
                LEFT JOIN favorites f ON h.house_id = f.house_id
                {where_sql}
                LIMIT ?
                """,
                conn,
                params=params + [limit],
            )
        return df

    def toggle_favorite(self, house_id: str) -> bool:
        """Toggle favorite status for a house_id; returns new state (True=favorited)."""
        with self.connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM favorites WHERE house_id = ?", (house_id,)
            ).fetchone()
            if exists:
                conn.execute("DELETE FROM favorites WHERE house_id = ?", (house_id,))
                return False
            conn.execute(
                "INSERT INTO favorites (house_id, created_at) VALUES (?, ?)",
                (house_id, datetime.now().isoformat(timespec="seconds")),
            )
            return True

    def get_favorites(self) -> list[dict[str, Any]]:
        """Return all favorited listings ordered by most recently saved."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT h.*, 1 AS is_favorite, f.created_at AS fav_at
                FROM favorites f
                JOIN houses_clean h ON f.house_id = h.house_id
                ORDER BY f.created_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_user_listings(self) -> list[dict[str, Any]]:
        """Return all user-published listings."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM user_listings ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_user_listing(self, payload: dict[str, Any]) -> str:
        """Insert or update a seller's property listing and sync to `houses_clean`."""
        house_id = payload.get("house_id") or f"user_{uuid.uuid4().hex[:10]}"
        price_wan = float(payload["price_wan"])
        gross_ping = float(payload["gross_ping"])
        main_ping = float(payload["main_ping"]) if payload.get("main_ping") not in (None, "") else None
        age_years = float(payload["age_years"]) if payload.get("age_years") not in (None, "") else None
        unit_price_wan = round(price_wan / gross_ping, 2) if gross_ping > 0 else None

        rooms = int(payload["rooms"]) if payload.get("rooms") not in (None, "") else None
        halls = int(payload["halls"]) if payload.get("halls") not in (None, "") else None
        baths = int(payload["baths"]) if payload.get("baths") not in (None, "") else None
        layout = payload.get("layout") or (
            f"{rooms or 0}房{halls or 0}廳{baths or 0}衛" if rooms is not None else "-"
        )
        now = datetime.now().isoformat(timespec="seconds")
        record = {
            "house_id": house_id,
            "source": "user",
            "region": payload["region"].strip(),
            "title": payload["title"].strip(),
            "address": payload["address"].strip(),
            "price_text": f"{price_wan:g}萬",
            "price_wan": round(price_wan, 2),
            "link": payload.get("link", "").strip(),
            "image_url": payload.get("image_url", "").strip(),
            "house_type": payload["house_type"].strip(),
            "layout": layout,
            "rooms": rooms,
            "halls": halls,
            "baths": baths,
            "gross_ping": round(gross_ping, 2),
            "main_ping": round(main_ping, 2) if main_ping is not None else None,
            "unit_price_wan": unit_price_wan,
            "age_text": f"{age_years:g}年" if age_years is not None else "-",
            "age_years": age_years,
            "floor_text": (payload.get("floor_text") or "-").strip(),
            "floor_num": parse_floor(payload.get("floor_text"))[0],
            "total_floors": parse_floor(payload.get("floor_text"))[1],
            "created_at": now,
        }

        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO user_listings (
                    house_id, region, title, address, price_text, price_wan,
                    link, image_url, house_type, layout, rooms, halls, baths,
                    gross_ping, main_ping, unit_price_wan, age_text, age_years,
                    floor_text, floor_num, total_floors, created_at
                ) VALUES (
                    :house_id, :region, :title, :address, :price_text, :price_wan,
                    :link, :image_url, :house_type, :layout, :rooms, :halls, :baths,
                    :gross_ping, :main_ping, :unit_price_wan, :age_text, :age_years,
                    :floor_text, :floor_num, :total_floors, :created_at
                )
                """,
                record,
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO houses_clean (
                    house_id, source, region, title, address, price_text, price_wan,
                    link, image_url, house_type, layout, rooms, halls, baths,
                    gross_ping, main_ping, unit_price_wan, age_text, age_years,
                    floor_text, floor_num, total_floors, created_at
                ) VALUES (
                    :house_id, :source, :region, :title, :address, :price_text, :price_wan,
                    :link, :image_url, :house_type, :layout, :rooms, :halls, :baths,
                    :gross_ping, :main_ping, :unit_price_wan, :age_text, :age_years,
                    :floor_text, :floor_num, :total_floors, :created_at
                )
                """,
                record,
            )
        return house_id

    def delete_user_listing(self, house_id: str) -> None:
        """Delete a user-published listing from both `user_listings` and `houses_clean`."""
        with self.connect() as conn:
            conn.execute("DELETE FROM user_listings WHERE house_id = ?", (house_id,))
            conn.execute("DELETE FROM houses_clean WHERE house_id = ? AND source = 'user'", (house_id,))
            conn.execute("DELETE FROM favorites WHERE house_id = ?", (house_id,))

    def estimate_valuation(
        self,
        region: str,
        house_type: str,
        gross_ping: float,
        age_years: float | None = None,
        rooms: int | None = None,
    ) -> dict[str, Any]:
        """Estimate reasonable unit and total price from comparable properties."""
        with self.connect() as conn:
            df = pd.read_sql_query(
                """
                SELECT house_id, title, address, region, house_type, layout, rooms,
                       gross_ping, price_wan, unit_price_wan, age_years, floor_text, link
                FROM houses_clean
                WHERE region = ? AND unit_price_wan IS NOT NULL AND gross_ping > 0
                """,
                conn,
                params=[region],
            )

        if df.empty:
            return {"count": 0, "tier": "無同區資料", "comparables": [], "unit_prices": []}

        # Clip extreme 1%-99% unit price outliers within region before matching
        q01, q99 = df["unit_price_wan"].quantile([0.01, 0.99])
        df = df[(df["unit_price_wan"] >= q01) & (df["unit_price_wan"] <= q99)].copy()

        # Tiered matching from strict to broad so we always surface meaningful comparables
        tiers: list[tuple[str, pd.DataFrame]] = []
        sub_type = df[df["house_type"] == house_type] if house_type != "全部" else df
        if age_years is not None and not sub_type.empty:
            sub_strict = sub_type[
                (sub_type["gross_ping"].between(gross_ping * 0.75, gross_ping * 1.25))
                & (sub_type["age_years"].notna())
                & ((sub_type["age_years"] - age_years).abs() <= 6)
            ]
            if rooms is not None:
                sub_strict_r = sub_strict[sub_strict["rooms"] == rooms]
                tiers.append(("同區 + 同房型 + 相近坪數/屋齡/房數", sub_strict_r))
            tiers.append(("同區 + 同房型 + 相近坪數/屋齡", sub_strict))

        tiers.append(
            ("同區 + 同房型 + 相近坪數 (±30%)", sub_type[sub_type["gross_ping"].between(gross_ping * 0.7, gross_ping * 1.3)])
        )
        tiers.append(("同區 + 同房型", sub_type))
        tiers.append(("同區全部房型", df))

        chosen_label = tiers[-1][0]
        chosen_df = tiers[-1][1]
        for label, candidate in tiers:
            if len(candidate) >= 15:
                chosen_label = label
                chosen_df = candidate
                break

        if chosen_df.empty:
            return {"count": 0, "tier": "無符合條件案例", "comparables": [], "unit_prices": []}

        # Rank comparables by closeness to target ping & age
        scored = chosen_df.copy()
        scored["_dist"] = ((scored["gross_ping"] - gross_ping).abs() / max(gross_ping, 1.0))
        if age_years is not None:
            scored["_dist"] += scored["age_years"].fillna(age_years).sub(age_years).abs() / 30.0
        scored = scored.sort_values("_dist")

        u = chosen_df["unit_price_wan"]
        med_u = float(u.median())
        mean_u = float(u.mean())
        q25_u = float(u.quantile(0.25))
        q75_u = float(u.quantile(0.75))

        return {
            "count": int(len(chosen_df)),
            "tier": chosen_label,
            "median_unit": round(med_u, 2),
            "mean_unit": round(mean_u, 2),
            "q25_unit": round(q25_u, 2),
            "q75_unit": round(q75_u, 2),
            "est_low_total": round(q25_u * gross_ping, 1),
            "est_mid_total": round(med_u * gross_ping, 1),
            "est_high_total": round(q75_u * gross_ping, 1),
            "unit_prices": u.tolist(),
            "comparables": scored.head(25).drop(columns=["_dist"]).to_dict("records"),
        }

    def get_analytics_df(
        self,
        region: str = "全部",
        house_type: str = "全部",
        clip_outliers: bool = True,
    ) -> pd.DataFrame:
        """Load filtered cleaned data for Matplotlib visualizations."""
        clauses = ["price_wan IS NOT NULL", "gross_ping IS NOT NULL", "gross_ping > 0", "unit_price_wan IS NOT NULL"]
        params: list[Any] = []
        if region and region != "全部":
            clauses.append("region = ?")
            params.append(region)
        if house_type and house_type != "全部":
            clauses.append("house_type = ?")
            params.append(house_type)

        with self.connect() as conn:
            df = pd.read_sql_query(
                f"""
                SELECT region, house_type, price_wan, gross_ping, unit_price_wan, age_years, rooms
                FROM houses_clean
                WHERE {" AND ".join(clauses)}
                """,
                conn,
                params=params,
            )

        if clip_outliers and len(df) >= 50:
            p_lo, p_hi = df["price_wan"].quantile([0.01, 0.99])
            u_lo, u_hi = df["unit_price_wan"].quantile([0.01, 0.99])
            a_lo, a_hi = df["gross_ping"].quantile([0.01, 0.99])
            df = df[
                df["price_wan"].between(p_lo, p_hi)
                & df["unit_price_wan"].between(u_lo, u_hi)
                & df["gross_ping"].between(a_lo, a_hi)
            ].copy()
        return df
