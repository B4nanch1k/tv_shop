from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any


def init_orders_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            delivery_address TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'created',
            total_price INTEGER NOT NULL,
            items_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
    )


def create_order_from_cart(
    conn: sqlite3.Connection,
    user_id: int,
    customer_name: str,
    delivery_address: str,
) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT c.tv_id, c.quantity, t.title, t.price
        FROM cart_items c
        JOIN tvs t ON t.id = c.tv_id
        WHERE c.user_id = ?
        """,
        (user_id,),
    ).fetchall()

    if not rows:
        raise ValueError("Корзина пуста")

    items = [
        {
            "tv_id": r["tv_id"],
            "title": r["title"],
            "price": r["price"],
            "qty": r["quantity"],
            "line_total": r["price"] * r["quantity"],
        }
        for r in rows
    ]
    total_price = sum(item["line_total"] for item in items)
    created_at = datetime.now(timezone.utc).isoformat()

    cursor = conn.execute(
        """
        INSERT INTO orders (user_id, customer_name, delivery_address, status, total_price, items_json, created_at)
        VALUES (?, ?, ?, 'created', ?, ?, ?)
        """,
        (
            user_id,
            customer_name.strip(),
            delivery_address.strip(),
            total_price,
            json.dumps(items, ensure_ascii=False),
            created_at,
        ),
    )
    conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))

    order_id = cursor.lastrowid
    return {
        "id": order_id,
        "status": "created",
        "total_price": total_price,
        "items": items,
        "created_at": created_at,
    }


def list_user_orders(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, customer_name, delivery_address, status, total_price, items_json, created_at
        FROM orders
        WHERE user_id = ?
        ORDER BY id DESC
        """,
        (user_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "customer_name": r["customer_name"],
            "delivery_address": r["delivery_address"],
            "status": r["status"],
            "total_price": r["total_price"],
            "items": json.loads(r["items_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]