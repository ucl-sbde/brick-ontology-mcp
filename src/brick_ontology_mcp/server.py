"""MCP server for Brick Schema ontology."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Optional

from mcp.server.fastmcp import Context, FastMCP
from pydantic import BaseModel, ConfigDict, Field, field_validator

from brick_ontology_mcp.engine import BrickEngine

# ------------------------------------------------------------------
# Lifespan — load the Brick graph once at startup
# ------------------------------------------------------------------


@dataclass
class AppContext:
    engine: BrickEngine


@asynccontextmanager
async def app_lifespan(server: FastMCP) -> AsyncIterator[AppContext]:
    print("brick-ontology-mcp: Loading Brick ontology...", file=sys.stderr)
    engine = BrickEngine()
    print(
        f"brick-ontology-mcp: Ready — {len(engine._class_names)} classes indexed.",
        file=sys.stderr,
    )
    yield AppContext(engine=engine)


mcp = FastMCP("brick_ontology_mcp", lifespan=app_lifespan)


# ------------------------------------------------------------------
# Pydantic input models
# ------------------------------------------------------------------

VALID_DIRECTIONS = {"ancestors", "descendants", "both"}

VALID_CATEGORY_FILTERS = {
    "Equipment",
    "Point",
    "Location",
    "Collection",
    "Sensor",
    "Setpoint",
    "Command",
    "Status",
    "Alarm",
    "Parameter",
    "HVAC_Equipment",
    "Lighting_Equipment",
    "Electrical_Equipment",
    "System",
    "Loop",
}


class ValidateClassInput(BaseModel):
    """Input for validating a Brick class name."""

    model_config = ConfigDict(str_strip_whitespace=True)

    class_name: str = Field(
        ...,
        min_length=1,
        description=(
            "Brick class name to validate. Accepts various formats: "
            "'Chilled_Water_Valve', 'chilledWaterValve', 'brick:AHU', "
            "or a full URI."
        ),
    )


class SearchClassesInput(BaseModel):
    """Input for searching Brick classes by keyword."""

    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(
        ...,
        min_length=1,
        description=(
            "Keyword(s) to search for in Brick class names. "
            "Examples: 'temperature sensor', 'valve', 'chilled water'."
        ),
    )
    category: Optional[str] = Field(
        default=None,
        description=(
            "Filter by category: Equipment, Point, Sensor, Setpoint, "
            "Command, Status, Alarm, Parameter, Location, Collection, "
            "HVAC_Equipment, Lighting_Equipment, Electrical_Equipment."
        ),
    )

    @field_validator("category")
    @classmethod
    def check_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        # Case-insensitive match
        for valid in VALID_CATEGORY_FILTERS:
            if v.lower() == valid.lower():
                return valid
        raise ValueError(
            f"Invalid category '{v}'. "
            f"Valid categories: {', '.join(sorted(VALID_CATEGORY_FILTERS))}"
        )


class GetHierarchyInput(BaseModel):
    """Input for getting the hierarchy of a Brick class."""

    model_config = ConfigDict(str_strip_whitespace=True)

    class_name: str = Field(
        ...,
        min_length=1,
        description="Brick class name to get the hierarchy for.",
    )
    direction: str = Field(
        default="both",
        description="Direction to traverse: 'ancestors', 'descendants', or 'both'.",
    )
    max_depth: Optional[int] = Field(
        default=None,
        ge=1,
        le=10,
        description="Maximum depth to traverse (1-10). Defaults to full depth (capped at 10).",
    )

    @field_validator("direction")
    @classmethod
    def check_direction(cls, v: str) -> str:
        v_lower = v.lower().strip()
        if v_lower not in VALID_DIRECTIONS:
            raise ValueError(
                f"Invalid direction '{v}'. Must be one of: {', '.join(sorted(VALID_DIRECTIONS))}"
            )
        return v_lower


class ListClassesInput(BaseModel):
    """Input for listing classes under a category."""

    model_config = ConfigDict(str_strip_whitespace=True)

    category: str = Field(
        ...,
        min_length=1,
        description=(
            "Root category to list: Equipment, Sensor, Setpoint, Command, "
            "Status, Alarm, Parameter, Location, Collection, HVAC_Equipment."
        ),
    )
    max_depth: Optional[int] = Field(
        default=2,
        ge=1,
        le=6,
        description="Maximum depth of the tree (1-6). Default is 2.",
    )


# ------------------------------------------------------------------
# Tool definitions
# ------------------------------------------------------------------


@mcp.tool(
    name="brick_validate_class",
    annotations={
        "title": "Validate Brick Class",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def validate_class(params: ValidateClassInput, ctx: Context) -> dict:
    """Check whether a Brick Schema class exists in the ontology.

    Returns the class URI and category if it exists, or fuzzy-matched
    suggestions if not. Handles common mistakes: wrong casing, camelCase,
    spaces, missing underscores, and brick: prefix.

    Use this before assigning a Brick class to equipment or data points
    to ensure the class actually exists.
    """
    engine: BrickEngine = ctx.request_context.lifespan_context.engine
    return engine.validate_class(params.class_name)


@mcp.tool(
    name="brick_search_classes",
    annotations={
        "title": "Search Brick Classes",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def search_classes(params: SearchClassesInput, ctx: Context) -> dict:
    """Search for Brick Schema classes by keyword.

    All keywords must appear in the class name. Optionally filter by
    category (Equipment, Sensor, Setpoint, etc.).

    Use this to discover what Brick classes exist before creating custom
    subclasses — the class you need may already be defined.
    """
    engine: BrickEngine = ctx.request_context.lifespan_context.engine
    return engine.search_classes(params.query, params.category)


@mcp.tool(
    name="brick_get_hierarchy",
    annotations={
        "title": "Get Brick Class Hierarchy",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def get_hierarchy(params: GetHierarchyInput, ctx: Context) -> dict:
    """Get the ancestor and/or descendant hierarchy of a Brick class.

    Returns parent classes (ancestors) going up to the root, and/or
    child classes (descendants) as a tree. Useful for understanding
    where a class sits in the ontology and finding more specific or
    more generic alternatives.
    """
    engine: BrickEngine = ctx.request_context.lifespan_context.engine
    return engine.get_hierarchy(params.class_name, params.direction, params.max_depth)


@mcp.tool(
    name="brick_list_classes",
    annotations={
        "title": "List Brick Classes by Category",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def list_classes(params: ListClassesInput, ctx: Context) -> dict:
    """List all Brick classes under a root category as a tree.

    Categories include: Equipment, Sensor, Setpoint, Command, Status,
    Alarm, Parameter, Location, Collection, HVAC_Equipment, and more.

    Use this to explore what classes are available in a particular
    area of the Brick ontology.
    """
    engine: BrickEngine = ctx.request_context.lifespan_context.engine
    return engine.list_classes(params.category, params.max_depth or 2)


# ------------------------------------------------------------------
# Entry point
# ------------------------------------------------------------------


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
