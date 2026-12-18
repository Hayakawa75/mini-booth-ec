import os
import uuid
from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from db import BASE_DIR, get_connection, init_db

UPLOAD_DIR = BASE_DIR / "static" / "uploads"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-change-in-prod")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5MB


def allowed_file(filename: str) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def save_upload_image(file_storage) -> str | None:
    if not file_storage or not file_storage.filename:
        return None
    safe_name = secure_filename(file_storage.filename)
    if not allowed_file(safe_name):
        raise ValueError("対応していない画像形式です（png / jpg / jpeg / webp / gif）。")
    ext = safe_name.rsplit(".", 1)[1].lower()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(UPLOAD_DIR / stored_name)
    return stored_name


def parse_tags(raw_tags: str) -> list[str]:
    parts = [t.strip().lstrip("#") for t in raw_tags.replace("、", ",").split(",")]
    seen: list[str] = []
    for p in parts:
        if p and p not in seen:
            seen.append(p[:30])
    return seen


def sync_product_tags(conn, product_id: int, raw_tags: str) -> None:
    tag_names = parse_tags(raw_tags)
    conn.execute("DELETE FROM work_tags WHERE product_id = ?", (product_id,))
    for name in tag_names:
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
        conn.execute(
            "INSERT OR IGNORE INTO work_tags (product_id, tag_id) VALUES (?, ?)",
            (product_id, tag_id),
        )


def fetch_tags_map(conn, product_ids: list[int]) -> dict[int, list[str]]:
    if not product_ids:
        return {}
    placeholders = ",".join("?" for _ in product_ids)
    rows = conn.execute(
        f"""
        SELECT wt.product_id, t.name
        FROM work_tags wt
        JOIN tags t ON t.id = wt.tag_id
        WHERE wt.product_id IN ({placeholders})
        ORDER BY t.name ASC
        """,
        product_ids,
    ).fetchall()
    result: dict[int, list[str]] = {}
    for r in rows:
        result.setdefault(r["product_id"], []).append(r["name"])
    return result


def get_cart() -> dict[str, int]:
    cart = session.get("cart", {})
    if not isinstance(cart, dict):
        return {}
    cleaned: dict[str, int] = {}
    for k, v in cart.items():
        try:
            qty = int(v)
        except (TypeError, ValueError):
            continue
        if qty > 0:
            cleaned[str(k)] = qty
    return cleaned


def save_cart(cart: dict[str, int]) -> None:
    session["cart"] = {str(k): int(v) for k, v in cart.items() if int(v) > 0}
    session.modified = True


def load_cart_details(conn) -> tuple[list[dict], int]:
    cart = get_cart()
    if not cart:
        return [], 0

    product_ids = [int(pid) for pid in cart.keys()]
    placeholders = ",".join("?" for _ in product_ids)
    rows = conn.execute(
        f"SELECT id, name, price, stock, image_path FROM products WHERE id IN ({placeholders})",
        product_ids,
    ).fetchall()
    product_map = {row["id"]: row for row in rows}

    items = []
    total = 0
    cleaned_cart: dict[str, int] = {}

    for pid_str, qty in cart.items():
        pid = int(pid_str)
        row = product_map.get(pid)
        if row is None or row["stock"] <= 0:
            continue
        actual_qty = min(qty, row["stock"])
        subtotal = row["price"] * actual_qty
        total += subtotal
        cleaned_cart[pid_str] = actual_qty
        items.append(
            {
                "id": row["id"],
                "name": row["name"],
                "price": row["price"],
                "stock": row["stock"],
                "image_path": row["image_path"],
                "quantity": actual_qty,
                "subtotal": subtotal,
            }
        )

    if cleaned_cart != cart:
        save_cart(cleaned_cart)

    return items, total


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@app.route("/")
def index():
    tag = request.args.get("tag", "").strip()
    q = request.args.get("q", "").strip()
    sort = request.args.get("sort", "new")
    show_sensitive = request.args.get("sensitive", "0") == "1"

    order_by = "p.likes_count DESC, p.id DESC" if sort == "popular" else "p.id DESC"

    joins = []
    wheres = []
    params: list = []

    if tag:
        joins.append("JOIN work_tags wt_filter ON wt_filter.product_id = p.id")
        joins.append("JOIN tags t_filter ON t_filter.id = wt_filter.tag_id")
        wheres.append("t_filter.name = ?")
        params.append(tag)

    if q:
        like = f"%{escape_like(q)}%"
        wheres.append(
            """
            (
                p.name LIKE ? ESCAPE '\\'
                OR p.description LIKE ? ESCAPE '\\'
                OR EXISTS (
                    SELECT 1
                    FROM work_tags wt_q
                    JOIN tags t_q ON t_q.id = wt_q.tag_id
                    WHERE wt_q.product_id = p.id AND t_q.name LIKE ? ESCAPE '\\'
                )
            )
            """
        )
        params.extend([like, like, like])

    join_sql = "\n".join(joins)
    where_sql = ("WHERE " + " AND ".join(wheres)) if wheres else ""

    with get_connection() as conn:
        products = conn.execute(
            f"""
            SELECT DISTINCT p.id, p.name, p.price, p.stock, p.description,
                   p.image_path, p.is_sensitive, p.likes_count
            FROM products p
            {join_sql}
            {where_sql}
            ORDER BY {order_by}
            """,
            params,
        ).fetchall()

        tags_map = fetch_tags_map(conn, [p["id"] for p in products])
        all_tags = conn.execute("SELECT name FROM tags ORDER BY name ASC").fetchall()
        cart_count = sum(get_cart().values())

    return render_template(
        "index.html",
        products=products,
        tags_map=tags_map,
        all_tags=[t["name"] for t in all_tags],
        active_tag=tag,
        q=q,
        sort=sort,
        show_sensitive=show_sensitive,
        cart_count=cart_count,
    )


@app.route("/works/new", methods=["GET", "POST"])
def work_new():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        raw_tags = request.form.get("tags", "")
        is_sensitive = 1 if request.form.get("is_sensitive") == "on" else 0

        try:
            price = int(request.form.get("price", "0"))
            stock = int(request.form.get("stock", "1"))
            if not name or price < 0 or stock < 0:
                raise ValueError("タイトル・価格・在庫を正しく入力してください。")
            image_path = save_upload_image(request.files.get("image"))
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("work_new"))

        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO products (name, price, stock, description, image_path, is_sensitive)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, price, stock, description, image_path, is_sensitive),
            )
            product_id = cur.lastrowid
            sync_product_tags(conn, product_id, raw_tags)
            conn.commit()

        flash("作品を投稿しました。", "success")
        return redirect(url_for("work_detail", product_id=product_id))

    with get_connection() as conn:
        cart_count = sum(get_cart().values())
    return render_template("upload.html", cart_count=cart_count)


@app.route("/works/<int:product_id>")
def work_detail(product_id: int):
    with get_connection() as conn:
        product = conn.execute(
            """
            SELECT id, name, price, stock, description, image_path,
                   is_sensitive, likes_count, created_at
            FROM products WHERE id = ?
            """,
            (product_id,),
        ).fetchone()
        if product is None:
            flash("作品が見つかりませんでした。", "error")
            return redirect(url_for("index"))
        tags = fetch_tags_map(conn, [product_id]).get(product_id, [])
        cart_count = sum(get_cart().values())
    return render_template("detail.html", product=product, tags=tags, cart_count=cart_count)


@app.route("/works/<int:product_id>/edit", methods=["GET", "POST"])
def work_edit(product_id: int):
    with get_connection() as conn:
        product = conn.execute(
            """
            SELECT id, name, price, stock, description, image_path, is_sensitive
            FROM products WHERE id = ?
            """,
            (product_id,),
        ).fetchone()
        if product is None:
            flash("作品が見つかりませんでした。", "error")
            return redirect(url_for("index"))

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            raw_tags = request.form.get("tags", "")
            is_sensitive = 1 if request.form.get("is_sensitive") == "on" else 0

            try:
                price = int(request.form.get("price", "0"))
                stock = int(request.form.get("stock", "0"))
                if not name or price < 0 or stock < 0:
                    raise ValueError("タイトル・価格・在庫を正しく入力してください。")
                new_image = save_upload_image(request.files.get("image"))
            except ValueError as exc:
                flash(str(exc), "error")
                return redirect(url_for("work_edit", product_id=product_id))

            image_path = new_image or product["image_path"]
            conn.execute(
                """
                UPDATE products
                SET name = ?, price = ?, stock = ?, description = ?, image_path = ?, is_sensitive = ?
                WHERE id = ?
                """,
                (name, price, stock, description, image_path, is_sensitive, product_id),
            )
            sync_product_tags(conn, product_id, raw_tags)
            conn.commit()
            flash("作品情報と在庫を更新しました。", "success")
            return redirect(url_for("work_detail", product_id=product_id))

        tags = fetch_tags_map(conn, [product_id]).get(product_id, [])
        cart_count = sum(get_cart().values())

    return render_template(
        "edit.html",
        product=product,
        tags_text=", ".join(tags),
        cart_count=cart_count,
    )


@app.route("/works/<int:product_id>/like", methods=["POST"])
def work_like(product_id: int):
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE products SET likes_count = likes_count + 1 WHERE id = ?",
            (product_id,),
        )
        conn.commit()
        if cur.rowcount == 0:
            flash("作品が見つかりませんでした。", "error")
            return redirect(url_for("index"))
    flash("いいねしました。", "success")
    return redirect(request.referrer or url_for("work_detail", product_id=product_id))


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id: int):
    try:
        qty = max(1, int(request.form.get("quantity", 1)))
    except (TypeError, ValueError):
        qty = 1

    with get_connection() as conn:
        product = conn.execute(
            "SELECT id, name, stock FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if product is None:
            flash("作品が見つかりませんでした。", "error")
            return redirect(url_for("index"))

        cart = get_cart()
        key = str(product_id)
        next_qty = cart.get(key, 0) + qty
        if next_qty > product["stock"]:
            flash(f"「{product['name']}」は在庫（{product['stock']}点）を超えて追加できません。", "error")
            return redirect(request.referrer or url_for("index"))

        cart[key] = next_qty
        save_cart(cart)
        flash(f"「{product['name']}」をカートに追加しました。", "success")

    return redirect(request.referrer or url_for("index"))


@app.route("/cart")
def cart_view():
    with get_connection() as conn:
        items, total = load_cart_details(conn)
        cart_count = sum(item["quantity"] for item in items)
    return render_template("cart.html", items=items, total=total, cart_count=cart_count)


@app.route("/cart/update/<int:product_id>", methods=["POST"])
def update_cart_quantity(product_id: int):
    try:
        qty = int(request.form.get("quantity", "1"))
    except (TypeError, ValueError):
        flash("数量は整数で入力してください。", "error")
        return redirect(url_for("cart_view"))

    cart = get_cart()
    key = str(product_id)

    if qty <= 0:
        cart.pop(key, None)
        save_cart(cart)
        flash("カートから削除しました。", "info")
        return redirect(url_for("cart_view"))

    with get_connection() as conn:
        product = conn.execute(
            "SELECT id, name, stock FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if product is None:
            cart.pop(key, None)
            save_cart(cart)
            flash("作品が見つかりませんでした。", "error")
            return redirect(url_for("cart_view"))

        actual_qty = min(qty, product["stock"])
        if actual_qty <= 0:
            cart.pop(key, None)
            save_cart(cart)
            flash(f"「{product['name']}」は在庫切れのためカートから外しました。", "info")
            return redirect(url_for("cart_view"))

        cart[key] = actual_qty
        save_cart(cart)
        if actual_qty < qty:
            flash(f"在庫上限（{product['stock']}点）に合わせて数量を更新しました。", "info")
        else:
            flash("カート数量を更新しました。", "success")

    return redirect(url_for("cart_view"))


@app.route("/cart/remove/<int:product_id>", methods=["POST"])
def remove_from_cart(product_id: int):
    cart = get_cart()
    cart.pop(str(product_id), None)
    save_cart(cart)
    flash("カートから削除しました。", "info")
    return redirect(url_for("cart_view"))


@app.route("/checkout", methods=["POST"])
def checkout():
    customer_name = request.form.get("customer_name", "").strip()
    if not customer_name:
        flash("お名前（注文者名）を入力してください。", "error")
        return redirect(url_for("cart_view"))

    with get_connection() as conn:
        items, _ = load_cart_details(conn)
        if not items:
            flash("カートが空です。", "error")
            return redirect(url_for("cart_view"))

        try:
            conn.execute("BEGIN IMMEDIATE")
            total_price = 0
            verified_items = []

            for item in items:
                row = conn.execute(
                    "SELECT id, name, price, stock FROM products WHERE id = ?",
                    (item["id"],),
                ).fetchone()
                if row is None or row["stock"] < item["quantity"]:
                    raise ValueError(f"「{item['name']}」の在庫が不足しています。")
                unit_price = row["price"]
                total_price += unit_price * item["quantity"]
                verified_items.append((row["id"], item["quantity"], unit_price))

            order_id = conn.execute(
                "INSERT INTO orders (customer_name, total_price) VALUES (?, ?)",
                (customer_name, total_price),
            ).lastrowid

            for product_id, quantity, unit_price in verified_items:
                conn.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                    VALUES (?, ?, ?, ?)
                    """,
                    (order_id, product_id, quantity, unit_price),
                )
                conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (quantity, product_id),
                )

            conn.commit()
        except Exception as exc:
            conn.rollback()
            flash(f"注文を確定できませんでした: {exc}", "error")
            return redirect(url_for("cart_view"))

    session.pop("cart", None)
    flash(f"注文 #{order_id} が確定しました！", "success")
    return redirect(url_for("orders_view"))


@app.route("/orders")
def orders_view():
    with get_connection() as conn:
        orders = conn.execute(
            "SELECT id, customer_name, total_price, created_at FROM orders ORDER BY id DESC"
        ).fetchall()
        order_rows = conn.execute(
            """
            SELECT oi.order_id, oi.quantity, oi.unit_price, p.name AS product_name
            FROM order_items oi
            JOIN products p ON p.id = oi.product_id
            ORDER BY oi.id ASC
            """
        ).fetchall()
        cart_count = sum(get_cart().values())

    items_by_order: dict[int, list] = {}
    for r in order_rows:
        items_by_order.setdefault(r["order_id"], []).append(r)

    return render_template(
        "orders.html",
        orders=orders,
        items_by_order=items_by_order,
        cart_count=cart_count,
    )


@app.errorhandler(413)
def file_too_large(_err):
    flash("画像サイズが上限（5MB）を超えています。", "error")
    return redirect(url_for("work_new"))


if __name__ == "__main__":
    init_db(seed=True)
    app.run(debug=True)