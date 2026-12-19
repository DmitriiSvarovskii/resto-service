from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import Settings
from app.modules.auth.service import issue_token
from app.modules.cart import repository
from app.modules.cart.models import Cart
from app.modules.catalog.models import (
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
)
from app.modules.catalog.service import menu
from app.modules.orders.models import Order, OrderItem, OrderItemModifier, OrderStatusHistory
from app.modules.restaurants.models import Restaurant, RestaurantSettings
from app.modules.users.models import User
from scripts.seed_catalog import seed


@pytest.fixture
def settings() -> Settings:
    config = Settings(
        app_env="test",
        telegram_bot_token="synthetic-bot",
        jwt_secret_key="x" * 64,
        jwt_algorithm="HS256",
        telegram_init_data_max_age_seconds=300,
        jwt_access_token_expire_minutes=60,
    )
    config.connection_url()
    return config


@dataclass
class Store:
    session: AsyncSession
    rid: UUID
    other: UUID
    first: dict[str, str]
    second: dict[str, str]
    pizza: str
    dessert: str
    small: str
    large: str
    cheese: str
    root: UUID
    group: UUID

    async def configure(self, **values: object) -> None:
        query = update(RestaurantSettings).where(RestaurantSettings.restaurant_id == self.rid)
        await self.session.execute(query.values(**values))
        await self.session.commit()


@pytest.fixture
async def store(
    application: FastAPI,
    client: AsyncClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Store]:
    async with application.state.sessions() as db:
        assert await db.scalar(text("SELECT current_database()")) == "resto_service_test_db"
        ids = [uuid4(), uuid4()]
        users = [uuid4(), uuid4()]
        for rid, uid in zip(ids, users, strict=True):
            db.add(Restaurant(id=rid, name="Test", settings=RestaurantSettings()))
            db.add(User(id=uid, first_name="Test", telegram_id=2**52 + uuid4().int % 2**50))
        await db.flush()
        await seed(db, ids[0])
        roots = (await menu(db, ids[0])).categories
        pizza = roots[0].children[0].products[0]
        size, extras = pizza.modifier_groups
        headers = [
            {"Authorization": "Bearer " + issue_token(uid, settings).access_token} for uid in users
        ]
        data = Store(
            db,
            *ids,
            *headers,
            str(pizza.id),
            str(roots[-1].products[0].id),
            str(size.modifiers[0].id),
            str(size.modifiers[1].id),
            str(extras.modifiers[0].id),
            roots[0].id,
            extras.id,
        )

        async def restaurant(session: AsyncSession) -> Restaurant:
            query = select(Restaurant).options(joinedload(Restaurant.settings))
            return (await session.scalars(query.where(Restaurant.id == data.rid))).one()

        monkeypatch.setattr(repository, "get_restaurant", restaurant)
        client.headers.update(data.first)
        await db.commit()
        try:
            yield data
        finally:
            await db.rollback()
            for model in (
                OrderStatusHistory,
                OrderItemModifier,
                OrderItem,
                Order,
                Cart,
                ProductModifierGroup,
                Modifier,
                ModifierGroup,
                Product,
                Category,
                RestaurantSettings,
            ):
                await db.execute(delete(model).where(model.restaurant_id.in_(ids)))
            await db.execute(delete(Restaurant).where(Restaurant.id.in_(ids)))
            await db.execute(delete(User).where(User.id.in_(users)))
            await db.commit()
