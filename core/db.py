"""SQLite storage (via SQLModel) plus simple CRUD helpers.

MVP is single-user: no accounts. If you add users later, add a user_id column
to every table below.

The *DB classes are table definitions; the rest of the app only sees the
Pydantic models from core/models.py.
"""
import json
import os
from datetime import date, datetime, timezone

from sqlmodel import Field, Session, SQLModel, create_engine, select

from .models import (
    FAVORITE_THRESHOLD,
    Ingredient,
    PantryItem,
    RatedRecipe,
    Recipe,
    Restriction,
    ShoppingItem,
    UserProfile,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------- tables
# Streamlit re-imports changed project modules inside the running app. Without
# this, re-running these class definitions raises "Table ... is already defined".
_REDEFINE_OK = {"extend_existing": True}


class RestrictionDB(SQLModel, table=True):
    __table_args__ = _REDEFINE_OK
    id: int | None = Field(default=None, primary_key=True)
    type: str
    value: str


class PreferenceDB(SQLModel, table=True):
    __table_args__ = _REDEFINE_OK
    id: int | None = Field(default=None, primary_key=True)
    kind: str  # "like" or "dislike"
    item: str


class PantryItemDB(SQLModel, table=True):
    __table_args__ = _REDEFINE_OK
    id: int | None = Field(default=None, primary_key=True)
    name: str
    quantity: float | None = None
    unit: str | None = None
    expires_on: date | None = None


class RecipeDB(SQLModel, table=True):
    __table_args__ = _REDEFINE_OK
    id: int | None = Field(default=None, primary_key=True)
    url: str = Field(index=True, unique=True)
    title: str
    image_url: str | None = None
    total_minutes: int | None = None
    source_site: str | None = None
    ingredients_json: str = "[]"
    created_at: datetime = Field(default_factory=_now)


class SavedRecipeDB(SQLModel, table=True):
    """A recipe saved to Favorites without (or before) rating it."""
    __table_args__ = _REDEFINE_OK
    recipe_id: int = Field(foreign_key="recipedb.id", primary_key=True)
    notes: str | None = None  # e.g. an AI-adapted recipe's swaps and cooking notes
    saved_at: datetime = Field(default_factory=_now)


class RatingDB(SQLModel, table=True):
    __table_args__ = _REDEFINE_OK
    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(foreign_key="recipedb.id", index=True)
    rating: int
    notes: str | None = None
    rated_at: datetime = Field(default_factory=_now)


class RecipeCategoryDB(SQLModel, table=True):
    """Only the categories the USER chose. Everything else is auto-guessed on the fly
    (core/categorize.py), so improving the rules improves old recipes too."""
    __table_args__ = _REDEFINE_OK
    recipe_id: int = Field(foreign_key="recipedb.id", primary_key=True)
    category: str


class ShoppingItemDB(SQLModel, table=True):
    __table_args__ = _REDEFINE_OK
    id: int | None = Field(default=None, primary_key=True)
    name: str
    quantity: float | None = None
    unit: str | None = None
    recipe_url: str | None = None
    checked: bool = False


# ----------------------------------------------------------------- engine
_engine = None


def get_engine():
    global _engine
    if _engine is None:
        url = os.getenv("DATABASE_URL", "sqlite:///recipe_agent.db")
        args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=args)
    return _engine


def reset_engine() -> None:
    """Forget the cached engine (used by tests to point at a temp database)."""
    global _engine
    _engine = None


def init_db() -> None:
    SQLModel.metadata.create_all(get_engine())


# ---------------------------------------------------------------- profile
def get_profile() -> UserProfile:
    with Session(get_engine()) as s:
        restrictions = [
            Restriction(id=r.id, type=r.type, value=r.value)
            for r in s.exec(select(RestrictionDB)).all()
        ]
        prefs = s.exec(select(PreferenceDB)).all()
    return UserProfile(
        restrictions=restrictions,
        likes=[p.item for p in prefs if p.kind == "like"],
        dislikes=[p.item for p in prefs if p.kind == "dislike"],
    )


def add_restriction(type: str, value: str) -> None:
    value = value.strip()
    if not value:
        return
    with Session(get_engine()) as s:
        existing = s.exec(select(RestrictionDB).where(RestrictionDB.type == type)).all()
        if any(r.value.lower() == value.lower() for r in existing):
            return
        s.add(RestrictionDB(type=type, value=value))
        s.commit()


def remove_restriction(restriction_id: int) -> None:
    with Session(get_engine()) as s:
        row = s.get(RestrictionDB, restriction_id)
        if row:
            s.delete(row)
            s.commit()


def add_preference(kind: str, item: str) -> None:
    item = item.strip()
    if kind not in ("like", "dislike") or not item:
        return
    with Session(get_engine()) as s:
        existing = s.exec(select(PreferenceDB).where(PreferenceDB.kind == kind)).all()
        if any(p.item.lower() == item.lower() for p in existing):
            return
        s.add(PreferenceDB(kind=kind, item=item))
        s.commit()


def remove_preference(kind: str, item: str) -> None:
    with Session(get_engine()) as s:
        rows = s.exec(select(PreferenceDB).where(PreferenceDB.kind == kind)).all()
        for p in rows:
            if p.item.lower() == item.lower():
                s.delete(p)
        s.commit()


# ----------------------------------------------------------------- pantry
def list_pantry() -> list[PantryItem]:
    with Session(get_engine()) as s:
        rows = s.exec(select(PantryItemDB).order_by(PantryItemDB.name)).all()
        return [PantryItem(**r.model_dump()) for r in rows]


def add_pantry_item(
    name: str,
    quantity: float | None = None,
    unit: str | None = None,
    expires_on: date | None = None,
) -> None:
    name = name.strip()
    if not name:
        return
    with Session(get_engine()) as s:
        rows = s.exec(select(PantryItemDB)).all()
        match = next((r for r in rows if r.name.lower() == name.lower()), None)
        if match:  # same ingredient again: update instead of duplicating
            match.quantity, match.unit, match.expires_on = quantity, unit, expires_on
            s.add(match)
        else:
            s.add(PantryItemDB(name=name, quantity=quantity, unit=unit, expires_on=expires_on))
        s.commit()


def remove_pantry_item(item_id: int) -> None:
    with Session(get_engine()) as s:
        row = s.get(PantryItemDB, item_id)
        if row:
            s.delete(row)
            s.commit()


# ---------------------------------------------------------------- recipes
def _row_to_recipe(row: RecipeDB) -> Recipe:
    return Recipe(
        id=row.id,
        url=row.url,
        title=row.title,
        image_url=row.image_url,
        total_minutes=row.total_minutes,
        source_site=row.source_site,
        ingredients=[Ingredient(**d) for d in json.loads(row.ingredients_json)],
    )


def save_recipe(recipe: Recipe) -> Recipe:
    """Insert the recipe, or update it if its URL is already stored."""
    payload = json.dumps([i.model_dump() for i in recipe.ingredients])
    with Session(get_engine()) as s:
        row = s.exec(select(RecipeDB).where(RecipeDB.url == recipe.url)).first()
        if row is None:
            row = RecipeDB(url=recipe.url, title=recipe.title)
        row.title = recipe.title
        row.image_url = recipe.image_url
        row.total_minutes = recipe.total_minutes
        row.source_site = recipe.source_site
        row.ingredients_json = payload
        s.add(row)
        s.commit()
        s.refresh(row)
        return _row_to_recipe(row)


def get_recipe_by_url(url: str) -> Recipe | None:
    with Session(get_engine()) as s:
        row = s.exec(select(RecipeDB).where(RecipeDB.url == url)).first()
        return _row_to_recipe(row) if row else None


# ---------------------------------------------------------------- ratings
def add_rating(recipe: Recipe, rating: int, notes: str | None = None) -> None:
    """Save/update the recipe and its 1-5 rating. Ratings >= FAVORITE_THRESHOLD
    make it show up in list_favorites()."""
    if not 1 <= rating <= 5:
        raise ValueError("rating must be between 1 and 5")
    saved = save_recipe(recipe)
    with Session(get_engine()) as s:
        row = s.exec(select(RatingDB).where(RatingDB.recipe_id == saved.id)).first()
        if row is None:
            row = RatingDB(recipe_id=saved.id, rating=rating)
        row.rating, row.notes, row.rated_at = rating, notes, _now()
        s.add(row)
        s.commit()


def remove_rating(url: str) -> None:
    """Remove a recipe from Favorites: its rating and its "saved" mark. The recipe row
    is kept (shopping items and category picks may point at it)."""
    with Session(get_engine()) as s:
        rec = s.exec(select(RecipeDB).where(RecipeDB.url == url)).first()
        if rec is None:
            return
        row = s.exec(select(RatingDB).where(RatingDB.recipe_id == rec.id)).first()
        if row:
            s.delete(row)
        saved = s.get(SavedRecipeDB, rec.id)
        if saved:
            s.delete(saved)
        s.commit()


def save_recipe_to_favorites(recipe: Recipe, notes: str | None = None) -> None:
    """Keep a recipe in Favorites without rating it (the user can rate it later)."""
    stored = save_recipe(recipe)
    with Session(get_engine()) as s:
        row = s.get(SavedRecipeDB, stored.id)
        if row is None:
            row = SavedRecipeDB(recipe_id=stored.id)
        if notes:
            row.notes = notes
        s.add(row)
        s.commit()


def list_saved_unrated() -> list[RatedRecipe]:
    """Saved recipes that have no rating yet (shown with rating 0: "not rated yet")."""
    with Session(get_engine()) as s:
        rated_ids = set(s.exec(select(RatingDB.recipe_id)).all())
        pairs = s.exec(
            select(SavedRecipeDB, RecipeDB)
            .where(SavedRecipeDB.recipe_id == RecipeDB.id)
            .order_by(SavedRecipeDB.saved_at.desc())
        ).all()
        return [
            RatedRecipe(**_row_to_recipe(rec).model_dump(), rating=0, notes=sv.notes, rated_at=sv.saved_at)
            for sv, rec in pairs
            if rec.id not in rated_ids
        ]


def list_rated_recipes(min_rating: int = 1) -> list[RatedRecipe]:
    """All rated recipes (newest first). Use this for taste learning: low
    ratings are information too."""
    with Session(get_engine()) as s:
        pairs = s.exec(
            select(RatingDB, RecipeDB)
            .where(RatingDB.recipe_id == RecipeDB.id)
            .where(RatingDB.rating >= min_rating)
            .order_by(RatingDB.rated_at.desc())
        ).all()
        return [
            RatedRecipe(
                **_row_to_recipe(rec).model_dump(),
                rating=rt.rating,
                notes=rt.notes,
                rated_at=rt.rated_at,
            )
            for rt, rec in pairs
        ]


def list_favorites() -> list[RatedRecipe]:
    return list_rated_recipes(min_rating=FAVORITE_THRESHOLD)


# ------------------------------------------------------------- categories
def get_category_overrides() -> dict[str, str]:
    """recipe url -> category the user picked (recipes left on automatic are absent)."""
    with Session(get_engine()) as s:
        pairs = s.exec(
            select(RecipeDB.url, RecipeCategoryDB.category).where(
                RecipeCategoryDB.recipe_id == RecipeDB.id
            )
        ).all()
        return {url: cat for url, cat in pairs}


def set_category(url: str, category: str | None) -> None:
    """Pin a recipe to a category. None = go back to the automatic guess."""
    with Session(get_engine()) as s:
        rec = s.exec(select(RecipeDB).where(RecipeDB.url == url)).first()
        if rec is None:
            raise ValueError("Unknown recipe")
        row = s.get(RecipeCategoryDB, rec.id)
        if category is None:
            if row:
                s.delete(row)
        elif row:
            row.category = category
            s.add(row)
        else:
            s.add(RecipeCategoryDB(recipe_id=rec.id, category=category))
        s.commit()


# --------------------------------------------------------- shopping list
def add_shopping_item(
    name: str,
    quantity: float | None = None,
    unit: str | None = None,
    recipe_url: str | None = None,
) -> None:
    if not name.strip():
        return
    with Session(get_engine()) as s:
        s.add(ShoppingItemDB(name=name.strip(), quantity=quantity, unit=unit, recipe_url=recipe_url))
        s.commit()


def list_shopping_items() -> list[ShoppingItem]:
    with Session(get_engine()) as s:
        rows = s.exec(select(ShoppingItemDB).order_by(ShoppingItemDB.checked, ShoppingItemDB.name)).all()
        return [ShoppingItem(**r.model_dump()) for r in rows]


def set_item_checked(item_id: int, checked: bool) -> None:
    with Session(get_engine()) as s:
        row = s.get(ShoppingItemDB, item_id)
        if row:
            row.checked = checked
            s.add(row)
            s.commit()


def clear_checked_items() -> None:
    with Session(get_engine()) as s:
        for row in s.exec(select(ShoppingItemDB).where(ShoppingItemDB.checked == True)).all():  # noqa: E712
            s.delete(row)
        s.commit()


def clear_shopping_list() -> None:
    with Session(get_engine()) as s:
        for row in s.exec(select(ShoppingItemDB)).all():
            s.delete(row)
        s.commit()
