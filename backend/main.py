import json
from pathlib import Path
from typing import Optional

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

from backend.auth import generate_session_token, hash_password, verify_password
from backend.database import get_connection, init_db
from backend.orders import create_order_from_cart, init_orders_tables, list_user_orders
from backend.seed import seed_tvs_if_empty

BASE_DIR = Path(__file__).resolve().parent.parent
SESSION_COOKIE = "tvshop_session"

app = FastAPI(title="ТВ-Подбор API", version="4.0.0")

app.mount("/assets", StaticFiles(directory=BASE_DIR / "assets"), name="assets")
app.mount("/css", StaticFiles(directory=BASE_DIR / "css"), name="css")
app.mount("/js", StaticFiles(directory=BASE_DIR / "js"), name="js")
app.mount("/data", StaticFiles(directory=BASE_DIR / "data"), name="data")


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    seed_tvs_if_empty()
    with get_connection() as conn:
        init_orders_tables(conn)


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class CartAddRequest(BaseModel):
    tv_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class CartUpdateRequest(BaseModel):
    quantity: int = Field(ge=0, le=20)


class FeedbackRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    message: str = Field(min_length=5, max_length=1000)


class CheckoutRequest(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    delivery_address: str = Field(min_length=5, max_length=300)


def get_current_user(session_token: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE)) -> dict:
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Требуется вход в аккаунт")

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.email, u.name
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (session_token,),
        ).fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Сессия недействительна")
    return dict(row)


# --- Служебные проверки ---
@app.get("/api/health")
def healthcheck() -> dict:
    with get_connection() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ok", "service": "tvshop"}


# --- Страницы фронтенда ---
@app.get("/", include_in_schema=False)
def root_page() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


@app.get("/{page_name}.html", include_in_schema=False)
def html_page(page_name: str) -> FileResponse:
    allowed = {"index", "catalog", "product", "cart", "contacts", "admin"}
    if page_name not in allowed:
        raise HTTPException(status_code=404, detail="Страница не найдена")
    return FileResponse(BASE_DIR / f"{page_name}.html")


# --- Авторизация ---
@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response) -> dict:
    email = payload.email.strip().lower()
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Пользователь с таким email уже зарегистрирован")

        cursor = conn.execute(
            "INSERT INTO users (email, name, password_hash) VALUES (?, ?, ?)",
            (email, payload.name.strip(), hash_password(payload.password)),
        )
        user_id = cursor.lastrowid
        token = generate_session_token()
        conn.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, user_id))

    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return {"id": user_id, "email": email, "name": payload.name.strip()}


@app.post("/api/auth/login")
def login(payload: LoginRequest, response: Response) -> dict:
    email = payload.email.strip().lower()
    with get_connection() as conn:
        user = conn.execute(
            "SELECT id, email, name, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if not user or not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Неверный email или пароль")

        token = generate_session_token()
        conn.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, user["id"]))

    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return {"id": user["id"], "email": user["email"], "name": user["name"]}


@app.post("/api/auth/logout")
def logout(response: Response, session_token: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE)) -> dict:
    if session_token:
        with get_connection() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (session_token,))
    response.delete_cookie(key=SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return user


# --- Каталог телевизоров из SQLite ---
@app.get("/api/tvs")
def list_tvs(
    diagonal: Optional[int] = Query(default=None),
    room_area: Optional[str] = Query(default=None),
    sort: Optional[str] = Query(default=None),
) -> list[dict]:
    query = "SELECT * FROM tvs WHERE 1=1"
    params: list = []

    if diagonal is not None:
        query += " AND diagonal = ?"
        params.append(diagonal)

    if room_area:
        area_key = room_area.strip().lower()
        if area_key == "small":
            query += " AND room_max <= 14"
        elif area_key == "medium":
            query += " AND room_min <= 24 AND room_max >= 15"
        elif area_key == "large":
            query += " AND room_max >= 25"
        else:
            try:
                area_num = int(area_key)
                query += " AND room_min <= ? AND room_max >= ?"
                params.extend([area_num, area_num])
            except ValueError:
                raise HTTPException(status_code=400, detail="Некорректное значение room_area")

    if sort in ("price_asc", "price-asc"):
        query += " ORDER BY price ASC"
    elif sort in ("price_desc", "price-desc"):
        query += " ORDER BY price DESC"
    else:
        query += " ORDER BY diagonal ASC, title ASC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    result = []
    for r in rows:
        item = dict(r)
        item["specs"] = json.loads(item.pop("specs_json") or "{}")
        result.append(item)
    return result


@app.get("/api/tvs/{tv_id}")
def get_tv(tv_id: str) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM tvs WHERE id = ?", (tv_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Модель не найдена")
    item = dict(row)
    item["specs"] = json.loads(item.pop("specs_json") or "{}")
    return item


# --- Корзина текущего пользователя в SQLite ---
@app.get("/api/cart")
def get_cart(user: dict = Depends(get_current_user)) -> dict:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.tv_id, c.quantity, t.title, t.diagonal, t.room_min, t.room_max, t.price, t.image
            FROM cart_items c
            JOIN tvs t ON t.id = c.tv_id
            WHERE c.user_id = ?
            ORDER BY c.id ASC
            """,
            (user["id"],),
        ).fetchall()

    items = []
    total_price = 0
    total_count = 0
    for r in rows:
        subtotal = r["price"] * r["quantity"]
        total_price += subtotal
        total_count += r["quantity"]
        items.append({**dict(r), "subtotal": subtotal})

    return {"items": items, "total_count": total_count, "total_price": total_price}


@app.post("/api/cart/items", status_code=status.HTTP_201_CREATED)
def add_to_cart(payload: CartAddRequest, user: dict = Depends(get_current_user)) -> dict:
    with get_connection() as conn:
        tv = conn.execute("SELECT id FROM tvs WHERE id = ?", (payload.tv_id,)).fetchone()
        if not tv:
            raise HTTPException(status_code=404, detail="Модель не найдена")

        conn.execute(
            """
            INSERT INTO cart_items (user_id, tv_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, tv_id)
            DO UPDATE SET quantity = MIN(quantity + excluded.quantity, 20)
            """,
            (user["id"], payload.tv_id, payload.quantity),
        )
    return get_cart(user)


@app.patch("/api/cart/items/{tv_id}")
def update_cart_item(tv_id: str, payload: CartUpdateRequest, user: dict = Depends(get_current_user)) -> dict:
    with get_connection() as conn:
        if payload.quantity == 0:
            conn.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND tv_id = ?",
                (user["id"], tv_id),
            )
        else:
            cur = conn.execute(
                "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND tv_id = ?",
                (payload.quantity, user["id"], tv_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Позиция не найдена в корзине")
    return get_cart(user)


@app.delete("/api/cart/items/{tv_id}")
def remove_cart_item(tv_id: str, user: dict = Depends(get_current_user)) -> dict:
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM cart_items WHERE user_id = ? AND tv_id = ?",
            (user["id"], tv_id),
        )
    return get_cart(user)


# --- Заказы текущего пользователя ---
@app.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_order(payload: CheckoutRequest, user: dict = Depends(get_current_user)) -> dict:
    with get_connection() as conn:
        init_orders_tables(conn)
        try:
            return create_order_from_cart(
                conn,
                user_id=user["id"],
                customer_name=payload.customer_name,
                delivery_address=payload.delivery_address,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/orders")
def get_orders(user: dict = Depends(get_current_user)) -> list[dict]:
    with get_connection() as conn:
        init_orders_tables(conn)
        return list_user_orders(conn, user_id=user["id"])


# --- Обратная связь в SQLite ---
@app.post("/api/feedback", status_code=status.HTTP_201_CREATED)
def create_feedback(payload: FeedbackRequest) -> dict:
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO feedback_messages (name, email, message) VALUES (?, ?, ?)",
            (payload.name.strip(), payload.email.strip().lower(), payload.message.strip()),
        )
        msg_id = cursor.lastrowid
    return {"id": msg_id, "status": "saved"}