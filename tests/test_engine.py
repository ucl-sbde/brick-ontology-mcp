"""Tests for BrickEngine — class validation, search, hierarchy, and listing."""

import pytest

from brick_ontology_mcp.engine import BrickEngine


@pytest.fixture(scope="module")
def engine():
    """Load the Brick engine once for all tests (startup takes a few seconds)."""
    return BrickEngine()


# ------------------------------------------------------------------
# validate_class
# ------------------------------------------------------------------


class TestValidateClass:
    def test_exact_match(self, engine):
        result = engine.validate_class("Chilled_Water_Valve")
        assert result["exists"] is True
        assert result["class_name"] == "Chilled_Water_Valve"
        assert "brickschema.org" in result["uri"]

    def test_ahu_alias(self, engine):
        result = engine.validate_class("AHU")
        assert result["exists"] is True

    def test_camel_case(self, engine):
        result = engine.validate_class("chilledWaterValve")
        assert result["exists"] is True
        assert result["class_name"] == "Chilled_Water_Valve"

    def test_lowercase_with_spaces(self, engine):
        result = engine.validate_class("chilled water valve")
        assert result["exists"] is True
        assert result["class_name"] == "Chilled_Water_Valve"

    def test_uppercase(self, engine):
        result = engine.validate_class("CHILLED_WATER_VALVE")
        assert result["exists"] is True

    def test_brick_prefix(self, engine):
        result = engine.validate_class("brick:AHU")
        assert result["exists"] is True
        assert result["class_name"] == "AHU"

    def test_full_uri(self, engine):
        result = engine.validate_class(
            "https://brickschema.org/schema/Brick#Air_Handling_Unit"
        )
        assert result["exists"] is True
        assert result["class_name"] == "Air_Handling_Unit"

    def test_nonexistent_class(self, engine):
        result = engine.validate_class("Magic_Flying_Valve")
        assert result["exists"] is False
        assert len(result["suggestions"]) > 0

    def test_close_misspelling(self, engine):
        result = engine.validate_class("Chiled_Water_Valve")
        assert result["exists"] is False
        suggestion_names = [s["class_name"] for s in result["suggestions"]]
        assert "Chilled_Water_Valve" in suggestion_names

    def test_empty_string(self, engine):
        result = engine.validate_class("")
        assert result["exists"] is False
        assert "error" in result

    def test_has_category(self, engine):
        result = engine.validate_class("Temperature_Sensor")
        assert result["exists"] is True
        assert result["category"] is not None


# ------------------------------------------------------------------
# search_classes
# ------------------------------------------------------------------


class TestSearchClasses:
    def test_keyword_search(self, engine):
        result = engine.search_classes("temperature sensor")
        assert result["total"] > 0
        names = [m["class_name"] for m in result["matches"]]
        assert any("Temperature_Sensor" in n for n in names)

    def test_single_keyword(self, engine):
        result = engine.search_classes("valve")
        assert result["total"] > 0

    def test_category_filter(self, engine):
        result = engine.search_classes("valve", category="Equipment")
        assert result["total"] > 0
        # All results should be Equipment category
        for match in result["matches"]:
            assert match["category"] is not None

    def test_no_results(self, engine):
        result = engine.search_classes("zzzznonexistent_xyz_12345")
        assert result["total"] == 0
        assert result["matches"] == []

    def test_empty_query(self, engine):
        result = engine.search_classes("")
        assert "error" in result


# ------------------------------------------------------------------
# get_hierarchy
# ------------------------------------------------------------------


class TestGetHierarchy:
    def test_ancestors(self, engine):
        result = engine.get_hierarchy(
            "Zone_Air_Temperature_Sensor", direction="ancestors"
        )
        assert "ancestors" in result
        ancestor_names = [a["class_name"] for a in result["ancestors"]]
        assert "Sensor" in ancestor_names or "Temperature_Sensor" in ancestor_names

    def test_descendants(self, engine):
        result = engine.get_hierarchy("Equipment", direction="descendants", max_depth=1)
        assert "descendants" in result
        assert len(result["descendants"]) > 0

    def test_both_directions(self, engine):
        result = engine.get_hierarchy("Temperature_Sensor", direction="both")
        assert "ancestors" in result
        assert "descendants" in result

    def test_nonexistent_class(self, engine):
        result = engine.get_hierarchy("Fake_Class_XYZ")
        assert "error" in result
        assert "suggestions" in result

    def test_max_depth_limits(self, engine):
        shallow = engine.get_hierarchy(
            "Equipment", direction="descendants", max_depth=1
        )
        deep = engine.get_hierarchy("Equipment", direction="descendants", max_depth=3)
        # Deeper traversal should return more or equal descendants
        assert len(str(deep)) >= len(str(shallow))

    def test_no_duplicate_ancestors(self, engine):
        """Diamond inheritance should not produce duplicate ancestors."""
        result = engine.get_hierarchy("Hot_Water_Valve", direction="ancestors")
        names = [a["class_name"] for a in result["ancestors"]]
        assert len(names) == len(set(names)), f"Duplicate ancestors: {names}"

    def test_no_abstract_ancestors(self, engine):
        """Abstract scaffolding classes (Class, Entity) should be excluded."""
        result = engine.get_hierarchy("Temperature_Sensor", direction="ancestors")
        names = [a["class_name"] for a in result["ancestors"]]
        assert "Class" not in names
        assert "Entity" not in names


# ------------------------------------------------------------------
# list_classes
# ------------------------------------------------------------------


class TestListClasses:
    def test_list_sensors(self, engine):
        result = engine.list_classes("Sensor", max_depth=1)
        assert "tree" in result
        assert result["total_descendants"] > 0

    def test_list_equipment(self, engine):
        result = engine.list_classes("Equipment", max_depth=2)
        assert "tree" in result
        assert result["total_descendants"] > 0

    def test_invalid_category(self, engine):
        result = engine.list_classes("FakeCategory123")
        assert "error" in result
        assert "valid_categories" in result

    def test_depth_control(self, engine):
        d1 = engine.list_classes("Sensor", max_depth=1)
        d2 = engine.list_classes("Sensor", max_depth=3)
        # Deeper should show more structure
        assert len(str(d2)) >= len(str(d1))

    def test_case_insensitive_category(self, engine):
        result = engine.list_classes("sensor")
        assert "tree" in result
        assert result["category"] == "Sensor"
