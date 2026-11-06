"""Shared data models: THE CONTRACT between the agent core and the app.

Change these only with a PR that both teammates approve.
"""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

# A rating at or above this value saves the recipe to Favorites.
FAVORITE_THRESHOLD = 4

RestrictionType = Literal["allergy", "diet", "avoid"]


class Ingredient(BaseModel):
    raw: str  # exactly as the recipe site wrote it, e.g. "2 cloves garlic, minced"
    name: str = ""  # parsed, e.g. "garlic" (empty until parsed)
    quantity: float | None = None
    unit: str | None = None

    @property
    def text(self) -> str:
        """Lowercased text used for matching (raw + parsed name)."""
        return f"{self.raw} {self.name}".strip().lower()


class Restriction(BaseModel):
    id: int | None = None
    type: RestrictionType  # allergy = must never appear; diet = e.g. vegetarian; avoid = personal exclusion
    value: str


class UserProfile(BaseModel):
    restrictions: list[Restriction] = Field(default_factory=list)
    likes: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)


class PantryItem(BaseModel):
    id: int | None = None
    name: str
    quantity: float | None = None
    unit: str | None = None
    expires_on: date | None = None


class Recipe(BaseModel):
    id: int | None = None  # set once saved in the database
    url: str
    title: str
    image_url: str | None = None
    total_minutes: int | None = None
    source_site: str | None = None
    ingredients: list[Ingredient] = Field(default_factory=list)
    why_it_fits: str | None = None  # LLM-written blurb; not stored in the DB
    # NOTE: we deliberately do NOT store the recipe's instructions text.
    # We store facts (title, times, ingredients) and link out to the source.


class RatedRecipe(Recipe):
    rating: int
    notes: str | None = None
    rated_at: datetime | None = None


class ShoppingItem(BaseModel):
    id: int | None = None
    name: str
    quantity: float | None = None
    unit: str | None = None
    recipe_url: str | None = None
    checked: bool = False
