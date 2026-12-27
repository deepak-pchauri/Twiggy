import os, time, uuid, json
from pathlib import Path
import jwt
from dotenv import load_dotenv
from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    Integer,
    BigInteger,
    create_engine,
    select,
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.dialects.postgresql import JSONB, insert

load_dotenv()
engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def uid():
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=uid)
    email = Column(String, unique=True)
    password = Column(String)
    profile = Column(JSONB, nullable=False)
    cart = Column(JSONB, default=dict, nullable=False)
    revision = Column(Integer, default=0, nullable=False)
    pending = Column(JSONB)
    memory = Column(JSONB, default=dict)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String, primary_key=True)
    city = Column(String, index=True)
    data = Column(JSONB, nullable=False)


class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String, primary_key=True)
    restaurant_id = Column(ForeignKey("restaurants.id"), index=True)
    data = Column(JSONB, nullable=False)


class Order(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True, default=uid)
    user_id = Column(ForeignKey("users.id"), index=True, nullable=False)
    confirmation = Column(String, unique=True, nullable=False)
    created = Column(BigInteger, nullable=False)
    snapshot = Column(JSONB, nullable=False)
    status = Column(String, default="PLACED")


def token(user):
    return jwt.encode(
        {"sub": user.id, "exp": int(time.time()) + 86400},
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )


def identify(header):
    if not header.startswith("Bearer "):
        raise ValueError("Bearer token required")
    try:
        return jwt.decode(
            header[7:],
            os.environ["JWT_SECRET"],
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )["sub"]
    except jwt.InvalidTokenError:
        raise ValueError("Invalid or expired token")


def owner(db, id):
    u = db.scalar(select(User).where(User.id == id).with_for_update())
    if not u:
        raise ValueError("Unknown account")
    return u


def seed():
    with Session.begin() as db:
        for table, key, count in [
            (Restaurant, "city", 120),
            (Dish, "restaurant_id", 3000),
        ]:
            rows = json.loads(Path(f"data/{table.__tablename__}.json").read_text())
            assert len(set(r["id"] for r in rows)) == len(rows) == count
            stmt = insert(table)
            db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={key: getattr(stmt.excluded, key), "data": stmt.excluded.data},
                ),
                [{"id": r["id"], key: r[key], "data": r} for r in rows],
            )
            print(table.__tablename__, len(rows))


if __name__ == "__main__":
    seed()
