"""Database: items (one generated post or reel, with its progress and Instagram state) and settings (key/value)."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, create_engine, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DB_URL

engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})
Session = sessionmaker(engine, expire_on_commit=False)


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)   # stored as naive UTC


class Base(DeclarativeBase):
    pass


class Item(Base):
    __tablename__ = "items"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))                       # post | reel
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | running | ready | failed
    step: Mapped[str] = mapped_column(String(300), default="")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    products: Mapped[list] = mapped_column(JSON, default=list)
    candidates: Mapped[list] = mapped_column(JSON, default=list)       # posts: one finished post per seed
    plan: Mapped[dict] = mapped_column(JSON, default=dict)             # the AI's scene / shot plan and prompts
    media: Mapped[str] = mapped_column(String(300), default="")        # path under data/media
    thumb: Mapped[str] = mapped_column(String(300), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    ig_status: Mapped[str] = mapped_column(String(12), default="")     # "" | scheduled | publishing | posted | failed
    ig_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ig_media_id: Mapped[str] = mapped_column(String(64), default="")
    ig_permalink: Mapped[str] = mapped_column(String(300), default="")
    ig_error: Mapped[str] = mapped_column(Text, default="")


class Product(Base):
    """A product read from a shop page (link or browser bookmark) or added by hand; images saved under data/media."""
    __tablename__ = "products"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    url: Mapped[str] = mapped_column(String(1000), default="")
    name: Mapped[str] = mapped_column(String(500), default="")
    short_name: Mapped[str] = mapped_column(String(80), default="")
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    site: Mapped[str] = mapped_column(String(100), default="")
    image_urls: Mapped[list] = mapped_column(JSON, default=list)
    images: Mapped[list] = mapped_column(JSON, default=list)          # local PNG paths under data/media
    hero: Mapped[int] = mapped_column(Integer, default=0)             # which image to use
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)        # what the AI brain sees (category, usage, ...)
    analysis_status: Mapped[str] = mapped_column(String(300), default="")   # "" | running | done | edited | error: ...
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


Base.metadata.create_all(engine)


def _add_missing_columns() -> None:
    """create_all doesn't alter existing tables: add columns introduced after a database was created."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    kind = col.type.compile(dialect=engine.dialect)
                    default = "''" if isinstance(col.type, (String, Text)) else "'{}'" if isinstance(col.type, JSON) else "NULL"
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {kind} DEFAULT {default}'))


_add_missing_columns()


def new_item(kind: str, title: str, request: dict) -> Item:
    item = Item(id=uuid.uuid4().hex[:12], kind=kind, title=title, request=request, step="Waiting to start")
    with Session() as s:
        s.add(item)
        s.commit()
    return item


def get_item(item_id: str) -> Item | None:
    with Session() as s:
        return s.get(Item, item_id)


def list_items(kind: str | None = None) -> list[Item]:
    with Session() as s:
        q = select(Item).order_by(Item.created_at.desc())
        if kind:
            q = q.where(Item.kind == kind)
        return list(s.scalars(q))


def update_item(item_id: str, **fields) -> None:
    with Session() as s:
        item = s.get(Item, item_id)
        if item is None:
            return
        for k, v in fields.items():
            setattr(item, k, v)
        item.updated_at = now()
        s.commit()


def log(item_id: str, msg: str, progress: int | None = None) -> None:
    """Sets the current step (shown in the UI) and appends it to the item's log."""
    with Session() as s:
        item = s.get(Item, item_id)
        if item is None:
            return
        item.step = msg
        item.log = (item.log + f"[{now():%H:%M:%S}] {msg}\n")[-20000:]
        if progress is not None:
            item.progress = progress
        item.updated_at = now()
        s.commit()


def add_cost(item_id: str, usd: float) -> None:
    with Session() as s:
        item = s.get(Item, item_id)
        if item:
            item.cost_usd = (item.cost_usd or 0) + usd
            s.commit()


def delete_item(item_id: str) -> None:
    with Session() as s:
        item = s.get(Item, item_id)
        if item:
            s.delete(item)
            s.commit()


def save_product(**fields) -> Product:
    """Adds a product, or updates the one with the same URL."""
    with Session() as s:
        p = s.scalars(select(Product).where(Product.url == fields.get("url"))).first() if fields.get("url") else None
        if p is None:
            p = Product(id=uuid.uuid4().hex[:12])
            s.add(p)
        for k, v in fields.items():
            setattr(p, k, v)
        s.commit()
        return p


def get_product(pid: str) -> Product | None:
    with Session() as s:
        return s.get(Product, pid)


def list_products() -> list[Product]:
    with Session() as s:
        return list(s.scalars(select(Product).order_by(Product.created_at.desc())))


def update_product(pid: str, **fields) -> None:
    with Session() as s:
        p = s.get(Product, pid)
        if p:
            for k, v in fields.items():
                setattr(p, k, v)
            s.commit()


def delete_product(pid: str) -> None:
    with Session() as s:
        p = s.get(Product, pid)
        if p:
            s.delete(p)
            s.commit()


def product_dict(p: Product) -> dict:
    return {"id": p.id, "url": p.url, "name": p.name, "short_name": p.short_name, "price": p.price, "site": p.site,
            "images": p.images, "image_urls": p.image_urls, "hero": p.hero,
            "analysis": p.analysis or {}, "analysis_status": p.analysis_status or "",
            "created_at": p.created_at.isoformat() + "Z" if p.created_at else None}


def get_setting(key: str, default: str = "") -> str:
    with Session() as s:
        row = s.get(Setting, key)
        return row.value if row and row.value is not None else default


def set_settings(values: dict) -> None:
    with Session() as s:
        for k, v in values.items():
            row = s.get(Setting, k)
            if row is None:
                s.add(Setting(key=k, value="" if v is None else str(v)))
            else:
                row.value = "" if v is None else str(v)
        s.commit()


def item_dict(item: Item, full: bool = False) -> dict:
    d = {c: getattr(item, c) for c in ("id", "kind", "status", "step", "progress", "error", "title", "media", "thumb",
                                      "caption", "cost_usd", "ig_status", "ig_media_id", "ig_permalink", "ig_error",
                                      "products", "candidates", "request", "plan")}
    for c in ("created_at", "updated_at", "ig_scheduled_at"):
        v = getattr(item, c)
        d[c] = v.isoformat() + "Z" if v else None
    if full:
        d["log"] = item.log
    return d
