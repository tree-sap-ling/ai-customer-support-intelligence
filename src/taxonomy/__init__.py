"""Reusable taxonomy loading and validation.

`configs/taxonomy.json` is the single authoritative source of classification
rules and values. This module reads that file, validates its structure and
offers small query helpers for the rest of the application.

The component is deliberately independent of Streamlit, Pandas and the LLM
provider, and uses only the Python standard library.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple


class TaxonomyError(Exception):
    """Raised when the taxonomy file is missing or structurally invalid.

    The message describes the problem and, where possible, the offending
    category or subcategory. It never contains ticket or customer text.
    """


# --- Application compatibility contract ------------------------------------
# These constants are NOT a second taxonomy definition. They describe the
# version, approval status and label sets the runtime application is built
# to consume. The business definitions (categories, subcategories and the
# classification guidance itself) remain authoritative in
# `configs/taxonomy.json`.
SUPPORTED_TAXONOMY_VERSION = "1.0.0"
REQUIRED_STATUS = "approved-product-owner-mvp"
REQUIRED_SENTIMENT_LABELS: Tuple[str, ...] = ("Positive", "Neutral", "Negative")
REQUIRED_URGENCY_LABELS: Tuple[str, ...] = ("Low", "Medium", "High", "Critical")
GUIDANCE_RULES_KEY = "rules"

REQUIRED_TOP_LEVEL = [
    "version",
    "status",
    "description",
    "sentiment_labels",
    "urgency_labels",
    "categories",
    "classification_rules",
    "sentiment_guidance",
    "urgency_guidance",
    "category_boundaries",
]
DEFAULT_TAXONOMY_PATH = "configs/taxonomy.json"


@dataclass(frozen=True)
class Subcategory:
    code: str
    name: str
    description: str


@dataclass(frozen=True)
class Category:
    name: str
    description: str
    subcategories: Tuple[Subcategory, ...]

    def codes(self) -> List[str]:
        return [sub.code for sub in self.subcategories]


@dataclass(frozen=True)
class LabelGuidance:
    """Approved definition and rules for one sentiment or urgency label.

    The description and every rule string are preserved verbatim from the
    taxonomy file; they are never summarised or rewritten.
    """

    label: str
    description: str
    rules: Tuple[str, ...]


@dataclass(frozen=True)
class Taxonomy:
    version: str
    status: str
    description: str
    sentiment_labels: Tuple[str, ...]
    urgency_labels: Tuple[str, ...]
    categories: Tuple[Category, ...]
    classification_rules: Tuple[str, ...]
    sentiment_guidance: Tuple[LabelGuidance, ...]
    urgency_guidance: Tuple[LabelGuidance, ...]
    category_boundaries: Tuple[str, ...]

    # --- queries -----------------------------------------------------------
    def list_categories(self) -> List[str]:
        """Return category names in file order as an independent list."""
        return [category.name for category in self.categories]

    def list_subcategories(self, category: str) -> List[str]:
        """Return subcategory codes for a category as an independent list.

        Raises TaxonomyError when the category does not exist.
        """
        found = self._category(category)
        return found.codes()

    def is_valid_pair(self, category: str, subcategory: str) -> bool:
        """Return True when the subcategory belongs to the category."""
        try:
            found = self._category(category)
        except TaxonomyError:
            return False
        return subcategory in found.codes()

    def is_valid_sentiment(self, value: str) -> bool:
        return value in self.sentiment_labels

    def is_valid_urgency(self, value: str) -> bool:
        return value in self.urgency_labels

    # --- internals ---------------------------------------------------------
    def _category(self, name: str) -> Category:
        for category in self.categories:
            if category.name == name:
                return category
        raise TaxonomyError(f"unknown category: {name!r}")


def _require_nonempty_string(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TaxonomyError(f"{label} must be a nonempty string")
    return value.strip()


def _require_string_tuple(value, label: str, allow_empty: bool = False) -> Tuple[str, ...]:
    if not isinstance(value, list):
        raise TaxonomyError(f"{label} must be a list of strings")
    items: List[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise TaxonomyError(f"{label}[{index}] must be a nonempty string")
        items.append(item.strip())
    if not allow_empty and not items:
        raise TaxonomyError(f"{label} must not be empty")
    return tuple(items)


def _duplicates(values: Sequence[str]) -> List[str]:
    seen = set()
    duplicates: List[str] = []
    for value in values:
        if value in seen and value not in duplicates:
            duplicates.append(value)
        seen.add(value)
    return duplicates


def _require_exact_label_set(value, required: Tuple[str, ...], label: str) -> Tuple[str, ...]:
    """Validate that `value` contains exactly the required labels, no more, no less."""
    labels = _require_string_tuple(value, label)
    duplicates = _duplicates(labels)
    if duplicates:
        raise TaxonomyError(f"duplicate {label}: {', '.join(duplicates)}")

    missing = [item for item in required if item not in labels]
    additional = [item for item in labels if item not in required]
    if missing or additional:
        raise TaxonomyError(
            f"unsupported {label}: expected exactly [{', '.join(required)}]; "
            f"missing: [{', '.join(missing) if missing else 'none'}]; "
            f"additional: [{', '.join(additional) if additional else 'none'}]"
        )
    return tuple(required)


def _parse_label_guidance(raw, label: str, required_labels: Tuple[str, ...]) -> Tuple[LabelGuidance, ...]:
    """Validate a guidance object and return LabelGuidance entries.

    The object must map every required label to a nonempty definition and
    contain a nonempty ``rules`` list. Definitions and rules are preserved
    verbatim.
    """
    if not isinstance(raw, dict):
        raise TaxonomyError(
            f"{label} must be an object mapping labels to definitions and rules"
        )

    allowed_keys = set(required_labels) | {GUIDANCE_RULES_KEY}
    unexpected = [key for key in raw if key not in allowed_keys]
    if unexpected:
        raise TaxonomyError(
            f"{label} contains unsupported keys: {', '.join(sorted(unexpected))}"
        )

    missing = [item for item in required_labels if item not in raw]
    if missing:
        raise TaxonomyError(
            f"{label} is missing label definitions: {', '.join(missing)}"
        )

    rules = _require_string_tuple(raw.get(GUIDANCE_RULES_KEY), f"{label}.{GUIDANCE_RULES_KEY}")

    guidance: List[LabelGuidance] = []
    for item in required_labels:
        description = _require_nonempty_string(raw[item], f"{label}.{item}")
        guidance.append(LabelGuidance(label=item, description=description, rules=rules))
    return tuple(guidance)


def parse_taxonomy(data: dict) -> Taxonomy:
    """Validate a decoded taxonomy dictionary and return a Taxonomy.

    Raises TaxonomyError for missing metadata, duplicate or invalid names and
    codes, empty definitions, unsupported version/status, unsupported label
    values, missing guidance definitions, empty rules or missing boundaries.
    """
    if not isinstance(data, dict):
        raise TaxonomyError("taxonomy must be a JSON object")

    for key in REQUIRED_TOP_LEVEL:
        if key not in data:
            raise TaxonomyError(f"missing required taxonomy field: {key!r}")

    version = _require_nonempty_string(data.get("version"), "version")
    if version != SUPPORTED_TAXONOMY_VERSION:
        raise TaxonomyError(
            f"unsupported taxonomy version: {version!r}; "
            f"expected {SUPPORTED_TAXONOMY_VERSION!r}"
        )

    status = _require_nonempty_string(data.get("status"), "status")
    if status != REQUIRED_STATUS:
        raise TaxonomyError(
            f"unsupported taxonomy status: {status!r}; "
            f"expected {REQUIRED_STATUS!r}"
        )

    description = _require_nonempty_string(
        data.get("description"), "description"
    )

    sentiment_labels = _require_exact_label_set(
        data.get("sentiment_labels"), REQUIRED_SENTIMENT_LABELS, "sentiment_labels"
    )
    urgency_labels = _require_exact_label_set(
        data.get("urgency_labels"), REQUIRED_URGENCY_LABELS, "urgency_labels"
    )
    classification_rules = _require_string_tuple(
        data.get("classification_rules"), "classification_rules"
    )

    raw_categories = data.get("categories")
    if not isinstance(raw_categories, list) or not raw_categories:
        raise TaxonomyError("categories must be a nonempty list")

    categories: List[Category] = []
    seen_category_names: set = set()
    seen_codes: set = set()
    for cat_index, raw_category in enumerate(raw_categories):
        label = f"categories[{cat_index}]"
        if not isinstance(raw_category, dict):
            raise TaxonomyError(f"{label} must be an object")

        name = _require_nonempty_string(
            raw_category.get("name"), f"{label}.name"
        )
        if name in seen_category_names:
            raise TaxonomyError(f"duplicate category name: {name!r}")
        seen_category_names.add(name)

        cat_description = _require_nonempty_string(
            raw_category.get("description"), f"{label}.description"
        )

        raw_subcategories = raw_category.get("subcategories")
        if not isinstance(raw_subcategories, list) or not raw_subcategories:
            raise TaxonomyError(f"{label}.subcategories must be a nonempty list")

        subcategories: List[Subcategory] = []
        for sub_index, raw_sub in enumerate(raw_subcategories):
            sub_label = f"{label}.subcategories[{sub_index}]"
            if not isinstance(raw_sub, dict):
                raise TaxonomyError(f"{sub_label} must be an object")

            code = _require_nonempty_string(
                raw_sub.get("code"), f"{sub_label}.code"
            )
            if code in seen_codes:
                raise TaxonomyError(f"duplicate subcategory code: {code!r}")
            seen_codes.add(code)

            sub_name = _require_nonempty_string(
                raw_sub.get("name"), f"{sub_label}.name"
            )
            sub_description = _require_nonempty_string(
                raw_sub.get("description"), f"{sub_label}.description"
            )
            subcategories.append(
                Subcategory(
                    code=code,
                    name=sub_name,
                    description=sub_description,
                )
            )

        categories.append(
            Category(
                name=name,
                description=cat_description,
                subcategories=tuple(subcategories),
            )
        )

    sentiment_guidance = _parse_label_guidance(
        data.get("sentiment_guidance"), "sentiment_guidance", REQUIRED_SENTIMENT_LABELS
    )
    urgency_guidance = _parse_label_guidance(
        data.get("urgency_guidance"), "urgency_guidance", REQUIRED_URGENCY_LABELS
    )
    category_boundaries = _require_string_tuple(
        data.get("category_boundaries"), "category_boundaries"
    )

    return Taxonomy(
        version=version,
        status=status,
        description=description,
        sentiment_labels=sentiment_labels,
        urgency_labels=urgency_labels,
        categories=tuple(categories),
        classification_rules=classification_rules,
        sentiment_guidance=sentiment_guidance,
        urgency_guidance=urgency_guidance,
        category_boundaries=category_boundaries,
    )


def load_taxonomy(path: str = DEFAULT_TAXONOMY_PATH) -> Taxonomy:
    """Load and validate the taxonomy from `path`.

    Raises TaxonomyError for a missing file, invalid JSON or an invalid
    structure.
    """
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise TaxonomyError(f"taxonomy file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise TaxonomyError(f"taxonomy file is not valid JSON: {path}") from exc
    except UnicodeDecodeError as exc:
        raise TaxonomyError(f"taxonomy file is not valid UTF-8: {path}") from exc

    return parse_taxonomy(data)


# Convenience wrappers for callers that keep a module-level taxonomy.
_DEFAULT: Optional[Taxonomy] = None


def load_default_taxonomy() -> Taxonomy:
    """Load and cache the taxonomy at DEFAULT_TAXONOMY_PATH."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = load_taxonomy()
    return _DEFAULT
