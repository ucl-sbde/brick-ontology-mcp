"""BrickEngine — standalone Brick Schema class lookup, validation, and hierarchy navigation.

This module has no MCP dependency and can be imported by any Python code.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from difflib import SequenceMatcher, get_close_matches

import brickschema
from rdflib import OWL, RDF, RDFS, Namespace, URIRef

BRICK = Namespace("https://brickschema.org/schema/Brick#")

# Abstract scaffolding classes to exclude from ancestor output
_EXCLUDED_ANCESTORS = {"Class", "Entity"}

# Root categories in the Brick hierarchy
ROOT_CATEGORIES = {"Equipment", "Point", "Location", "Collection"}

# Point subtypes that serve as useful category labels
POINT_SUBTYPES = {"Sensor", "Setpoint", "Command", "Status", "Alarm", "Parameter"}

# All valid category filter values
VALID_CATEGORIES = (
    ROOT_CATEGORIES
    | POINT_SUBTYPES
    | {
        "HVAC_Equipment",
        "Lighting_Equipment",
        "Electrical_Equipment",
        "System",
        "Loop",
    }
)


class BrickEngine:
    """Loads the Brick ontology once and provides fast class lookup operations."""

    def __init__(self) -> None:
        print("Loading Brick ontology graph...", file=sys.stderr)
        self.graph = brickschema.Graph(load_brick=True)
        self._class_names: set[str] = set()
        self._class_names_lower: dict[str, str] = {}
        self._class_parents: dict[str, list[str]] = defaultdict(list)
        self._class_children: dict[str, list[str]] = defaultdict(list)
        self._class_to_category: dict[str, str] = {}
        self._build_index()
        print(f"Indexed {len(self._class_names)} Brick classes.", file=sys.stderr)

    # ------------------------------------------------------------------
    # Index building
    # ------------------------------------------------------------------

    def _build_index(self) -> None:
        """Pre-compute class names, parent/child maps, and category assignments."""
        # Get all Brick classes and their direct Brick parents
        results = self.graph.query("""
            PREFIX brick: <https://brickschema.org/schema/Brick#>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX owl: <http://www.w3.org/2002/07/owl#>
            SELECT DISTINCT ?cls ?parent WHERE {
                ?cls a owl:Class .
                FILTER(STRSTARTS(STR(?cls), STR(brick:)))
                OPTIONAL {
                    ?cls rdfs:subClassOf ?parent .
                    FILTER(STRSTARTS(STR(?parent), STR(brick:)))
                    ?parent a owl:Class .
                }
            }
            """)

        for row in results:
            cls_name = self._uri_to_name(row[0])
            self._class_names.add(cls_name)
            if row[1] is not None:
                parent_name = self._uri_to_name(row[1])
                if parent_name != cls_name:
                    if parent_name not in self._class_parents[cls_name]:
                        self._class_parents[cls_name].append(parent_name)
                    if cls_name not in self._class_children[parent_name]:
                        self._class_children[parent_name].append(cls_name)

        # Build case-insensitive lookup
        for name in self._class_names:
            self._class_names_lower[name.lower()] = name

        # Sort children for consistent output
        for key in self._class_children:
            self._class_children[key].sort()

        # Assign categories via BFS from roots
        self._assign_categories()

    def _assign_categories(self) -> None:
        """Walk parent chains to assign each class to its root category."""
        for cls_name in self._class_names:
            if cls_name in self._class_to_category:
                continue
            category = self._find_category(cls_name)
            if category:
                self._class_to_category[cls_name] = category

    def _find_category(self, cls_name: str) -> str | None:
        """BFS up parent chain to find the root category for a class."""
        # Direct root check
        if cls_name in ROOT_CATEGORIES:
            return cls_name
        if cls_name in POINT_SUBTYPES:
            return cls_name

        visited: set[str] = set()
        queue = [cls_name]
        point_subtype: str | None = None

        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            if current in ROOT_CATEGORIES:
                # If we passed through a Point subtype, use that instead
                if current == "Point" and point_subtype:
                    return point_subtype
                return current

            if current in POINT_SUBTYPES:
                point_subtype = current

            for parent in self._class_parents.get(current, []):
                if parent not in visited:
                    queue.append(parent)

        return None

    # ------------------------------------------------------------------
    # Name normalization
    # ------------------------------------------------------------------

    @staticmethod
    def _uri_to_name(uri: URIRef | str) -> str:
        """Extract local name from a Brick URI."""
        s = str(uri)
        if "#" in s:
            return s.split("#")[-1]
        return s.rsplit("/", 1)[-1]

    @staticmethod
    def _normalize_name(raw: str) -> str:
        """Normalize user input to Brick's Title_Case_With_Underscores convention.

        Handles: camelCase, spaces, lowercase, UPPERCASE, brick: prefix, full URIs.
        """
        s = raw.strip()

        # Strip full URI
        if "brickschema.org" in s and "#" in s:
            s = s.split("#")[-1]

        # Strip brick: prefix
        if s.startswith("brick:"):
            s = s[len("brick:") :]

        # Replace spaces and hyphens with underscores
        s = s.replace(" ", "_").replace("-", "_")

        # Split camelCase: insert underscore before uppercase letters preceded by lowercase
        s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", s)

        # Title-case each segment
        parts = [p for p in s.split("_") if p]
        s = "_".join(p[0].upper() + p[1:] if p else p for p in parts)

        return s

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def validate_class(self, class_name: str) -> dict:
        """Check if a Brick class exists. Returns suggestions if not found."""
        if not class_name or not class_name.strip():
            return {
                "exists": False,
                "error": "class_name is empty",
                "suggestions": [],
            }

        normalized = self._normalize_name(class_name)

        # Exact match
        if normalized in self._class_names:
            return {
                "exists": True,
                "class_name": normalized,
                "uri": str(BRICK[normalized]),
                "category": self._class_to_category.get(normalized),
            }

        # Case-insensitive match
        lower = normalized.lower()
        if lower in self._class_names_lower:
            match = self._class_names_lower[lower]
            return {
                "exists": True,
                "class_name": match,
                "uri": str(BRICK[match]),
                "category": self._class_to_category.get(match),
                "note": f"Matched case-insensitively (input was normalized to '{normalized}')",
            }

        # Fuzzy suggestions
        candidates = get_close_matches(
            normalized, list(self._class_names), n=10, cutoff=0.4
        )

        # Also try matching against the original input (un-normalized)
        raw_stripped = class_name.strip()
        if raw_stripped != normalized:
            raw_candidates = get_close_matches(
                raw_stripped, list(self._class_names), n=5, cutoff=0.4
            )
            for c in raw_candidates:
                if c not in candidates:
                    candidates.append(c)

        # Sort by similarity score (best first) and limit to 5
        candidates.sort(
            key=lambda c: SequenceMatcher(None, normalized.lower(), c.lower()).ratio(),
            reverse=True,
        )
        candidates = candidates[:5]

        suggestions = [
            {
                "class_name": c,
                "uri": str(BRICK[c]),
                "category": self._class_to_category.get(c),
                "similarity": round(
                    SequenceMatcher(None, normalized.lower(), c.lower()).ratio(), 3
                ),
            }
            for c in candidates
        ]

        return {
            "exists": False,
            "input": class_name,
            "normalized_to": normalized,
            "suggestions": suggestions,
        }

    def search_classes(self, query: str, category: str | None = None) -> dict:
        """Search Brick classes by keyword. All keywords must appear in the class name."""
        if not query or not query.strip():
            return {"matches": [], "total": 0, "error": "query is empty"}

        keywords = query.lower().replace("_", " ").split()
        matches: list[dict] = []

        for name in sorted(self._class_names):
            name_lower = name.lower().replace("_", " ")

            # All keywords must appear
            if not all(kw in name_lower for kw in keywords):
                continue

            # Category filter
            cls_category = self._class_to_category.get(name)
            if category and cls_category:
                if (
                    cls_category.lower() != category.lower()
                    and name.lower() != category.lower()
                ):
                    # Also check if category is a parent in the hierarchy
                    if not self._is_descendant_of(name, category):
                        continue

            parents = self._class_parents.get(name, [])
            matches.append(
                {
                    "class_name": name,
                    "uri": str(BRICK[name]),
                    "category": cls_category,
                    "parents": parents,
                }
            )

        # Sort: exact substring matches first, then alphabetical
        query_underscore = "_".join(keywords)
        matches.sort(
            key=lambda m: (
                (
                    0
                    if query_underscore.lower() == m["class_name"].lower()
                    else 1 if query_underscore.lower() in m["class_name"].lower() else 2
                ),
                m["class_name"],
            )
        )

        # Limit results
        total = len(matches)
        matches = matches[:50]

        return {
            "matches": matches,
            "total": total,
            "showing": len(matches),
            "query": query,
            "category_filter": category,
        }

    def get_hierarchy(
        self,
        class_name: str,
        direction: str = "both",
        max_depth: int | None = None,
    ) -> dict:
        """Get the class hierarchy (ancestors and/or descendants) for a Brick class."""
        # Validate the class exists
        validation = self.validate_class(class_name)
        if not validation["exists"]:
            return {
                "error": f"Class '{class_name}' not found in Brick ontology",
                "suggestions": validation.get("suggestions", []),
            }

        resolved_name = validation["class_name"]
        effective_depth = max_depth if max_depth is not None else 10
        result: dict = {
            "class_name": resolved_name,
            "uri": str(BRICK[resolved_name]),
            "category": self._class_to_category.get(resolved_name),
        }

        if direction in ("ancestors", "both"):
            result["ancestors"] = self._get_ancestors(resolved_name, effective_depth)

        if direction in ("descendants", "both"):
            result["descendants"] = self._get_descendants(
                resolved_name, effective_depth
            )
            result["descendant_count"] = self._count_descendants(resolved_name)

        return result

    def list_classes(self, category: str, max_depth: int = 2) -> dict:
        """List all classes under a root category as a tree."""
        # Normalize the category name
        normalized = self._normalize_name(category)

        # Check if it's a valid class to use as root
        if normalized not in self._class_names:
            # Try common aliases
            aliases = {
                "sensor": "Sensor",
                "setpoint": "Setpoint",
                "command": "Command",
                "status": "Status",
                "alarm": "Alarm",
                "parameter": "Parameter",
                "equipment": "Equipment",
                "location": "Location",
                "collection": "Collection",
                "point": "Point",
                "hvac": "HVAC_Equipment",
                "hvac_equipment": "HVAC_Equipment",
            }
            normalized = aliases.get(category.lower().strip(), normalized)

        if normalized not in self._class_names:
            return {
                "error": f"Category '{category}' not found",
                "valid_categories": sorted(
                    c
                    for c in self._class_names
                    if c in ROOT_CATEGORIES
                    or c in POINT_SUBTYPES
                    or c
                    in {
                        "HVAC_Equipment",
                        "Lighting_Equipment",
                        "Electrical_Equipment",
                        "System",
                        "Loop",
                    }
                ),
            }

        tree = self._build_tree(normalized, max_depth)
        total = self._count_descendants(normalized)

        return {
            "category": normalized,
            "uri": str(BRICK[normalized]),
            "total_descendants": total,
            "max_depth": max_depth,
            "tree": tree,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_descendant_of(self, cls_name: str, ancestor: str) -> bool:
        """Check if cls_name is a descendant of ancestor."""
        normalized_ancestor = self._normalize_name(ancestor)
        visited: set[str] = set()
        queue = list(self._class_parents.get(cls_name, []))
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            if current == normalized_ancestor:
                return True
            queue.extend(self._class_parents.get(current, []))
        return False

    def _get_ancestors(self, cls_name: str, max_depth: int) -> list[dict]:
        """Walk parents upward, returning a deduplicated flat list of ancestors."""
        ancestors: list[dict] = []
        visited: set[str] = set()

        def _walk(name: str, depth: int) -> None:
            if depth > max_depth:
                return
            for parent in self._class_parents.get(name, []):
                if parent in visited or parent in _EXCLUDED_ANCESTORS:
                    continue
                visited.add(parent)
                ancestors.append(
                    {
                        "class_name": parent,
                        "category": self._class_to_category.get(parent),
                        "depth": depth,
                    }
                )
                _walk(parent, depth + 1)

        _walk(cls_name, 1)
        ancestors.sort(key=lambda a: (a["depth"], a["class_name"]))
        return ancestors

    def _get_descendants(self, cls_name: str, max_depth: int) -> list[dict]:
        """Walk children downward as a nested tree."""
        return self._build_tree_list(cls_name, max_depth, current_depth=0)

    def _build_tree_list(
        self, cls_name: str, max_depth: int, current_depth: int
    ) -> list[dict]:
        """Build a list of direct children, each with their own children recursively."""
        if current_depth >= max_depth:
            return []

        children = self._class_children.get(cls_name, [])
        result: list[dict] = []
        for child in children:
            node: dict = {
                "class_name": child,
                "category": self._class_to_category.get(child),
            }
            grandchildren = self._build_tree_list(child, max_depth, current_depth + 1)
            if grandchildren:
                node["children"] = grandchildren
            child_count = self._count_descendants(child)
            if child_count > 0 and not grandchildren:
                node["has_more"] = True
                node["descendant_count"] = child_count
            result.append(node)
        return result

    def _build_tree(self, root: str, max_depth: int) -> dict:
        """Build a tree dict rooted at the given class."""
        node: dict = {
            "class_name": root,
            "category": self._class_to_category.get(root),
        }
        children = self._build_tree_list(root, max_depth, current_depth=0)
        if children:
            node["children"] = children
        return node

    def _count_descendants(self, cls_name: str) -> int:
        """Count total descendants of a class."""
        count = 0
        visited: set[str] = set()
        queue = list(self._class_children.get(cls_name, []))
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            count += 1
            queue.extend(self._class_children.get(current, []))
        return count
