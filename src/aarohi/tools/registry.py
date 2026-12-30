"""Validated registry for explicitly implemented, bounded tools."""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from aarohi.security.policy import Risk


class ToolValidationError(ValueError):
    """Raised when a tool contract or invocation is invalid."""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    risk: Risk
    handler: Callable[..., Any]
    argument_types: Mapping[str, type] = field(default_factory=dict)
    required_arguments: frozenset[str] = frozenset()
    argument_descriptions: Mapping[str, str] = field(default_factory=dict)
    argument_defaults: Mapping[str, object] = field(default_factory=dict)
    argument_validators: Mapping[str, Callable[[object], bool]] = field(default_factory=dict)
    capabilities: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,127}", self.name):
            raise ToolValidationError("Tool name must be a bounded lowercase identifier")
        if not isinstance(self.description, str) or not self.description.strip() or len(self.description) > 500:
            raise ToolValidationError("Tool description must contain 1 to 500 characters")
        if not isinstance(self.risk, Risk):
            raise ToolValidationError("Tool risk must be a Risk value")
        if not callable(self.handler):
            raise ToolValidationError("Tool handler must be callable")
        if not isinstance(self.argument_types, Mapping):
            raise ToolValidationError("Tool argument_types must be a mapping")
        if any(
            not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key)
            or value not in (str, int, float, bool, dict, list)
            for key, value in self.argument_types.items()
        ):
            raise ToolValidationError("Tool argument schema contains an unsupported field or type")
        if not isinstance(self.required_arguments, frozenset):
            raise ToolValidationError("required_arguments must be a frozenset")
        if not isinstance(self.capabilities, frozenset) or any(
            not isinstance(item, str) or not item.strip() or len(item) > 80
            for item in self.capabilities
        ):
            raise ToolValidationError("capabilities must be a frozenset of bounded text labels")
        object.__setattr__(self, "capabilities", frozenset(item.strip().lower() for item in self.capabilities))
        if any(not isinstance(value, Mapping) for value in (
            self.argument_descriptions, self.argument_defaults, self.argument_validators
        )):
            raise ToolValidationError("Argument metadata fields must be mappings")
        if not self.required_arguments.issubset(self.argument_types):
            raise ToolValidationError("Required arguments must exist in the argument schema")
        for field_name, description in self.argument_descriptions.items():
            if field_name not in self.argument_types or not isinstance(description, str) or not description.strip() or len(description) > 300:
                raise ToolValidationError("Argument descriptions must reference known fields and contain bounded text")
        if not set(self.argument_defaults).issubset(self.argument_types) or set(self.argument_defaults) & self.required_arguments:
            raise ToolValidationError("Defaults must reference optional arguments only")
        for field_name, value in self.argument_defaults.items():
            expected = self.argument_types[field_name]
            if not isinstance(value, expected) or (expected in (int, float) and isinstance(value, bool)):
                raise ToolValidationError(f"Default for {field_name!r} has the wrong type")
        try:
            json.dumps(dict(self.argument_defaults), allow_nan=False, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise ToolValidationError("Argument defaults must be finite JSON-compatible values") from exc
        if not set(self.argument_validators).issubset(self.argument_types) or any(
            not callable(validator) for validator in self.argument_validators.values()
        ):
            raise ToolValidationError("Argument validators must be callable and reference known fields")
        object.__setattr__(self, "argument_types", MappingProxyType(dict(self.argument_types)))
        object.__setattr__(self, "argument_descriptions", MappingProxyType(dict(self.argument_descriptions)))
        object.__setattr__(self, "argument_defaults", MappingProxyType(dict(self.argument_defaults)))
        object.__setattr__(self, "argument_validators", MappingProxyType(dict(self.argument_validators)))

    def validate_arguments(self, arguments: Mapping[str, object]) -> dict[str, object]:
        """Validate a call against the exact allow-listed argument contract."""
        if not isinstance(arguments, Mapping) or any(not isinstance(k, str) for k in arguments):
            raise ToolValidationError("Tool arguments must be an object with string keys")
        supplied = set(arguments)
        unknown = supplied - set(self.argument_types)
        missing = self.required_arguments - supplied
        if unknown:
            raise ToolValidationError(f"Unknown tool argument(s): {', '.join(sorted(unknown))}")
        if missing:
            raise ToolValidationError(f"Missing required tool argument(s): {', '.join(sorted(missing))}")
        validated: dict[str, object] = {}
        supplied_values = {**self.argument_defaults, **dict(arguments)}
        for key, value in supplied_values.items():
            expected = self.argument_types[key]
            if expected is int and isinstance(value, bool):
                raise ToolValidationError(f"Argument {key!r} must be int")
            if expected is float and isinstance(value, bool):
                raise ToolValidationError(f"Argument {key!r} must be float")
            if not isinstance(value, expected):
                raise ToolValidationError(f"Argument {key!r} must be {expected.__name__}")
            validator = self.argument_validators.get(key)
            if validator is not None:
                try:
                    valid = validator(value)
                except Exception as exc:
                    raise ToolValidationError(f"Argument {key!r} failed semantic validation") from exc
                if valid is not True:
                    raise ToolValidationError(f"Argument {key!r} failed semantic validation")
            validated[key] = value
        try:
            encoded = json.dumps(validated, allow_nan=False, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise ToolValidationError("Tool arguments must contain finite JSON-compatible values") from exc
        if len(encoded.encode("utf-8")) > 65_536:
            raise ToolValidationError("Tool arguments exceed the 64 KiB limit")
        return validated


class ToolRegistry:
    """Immutable-by-name allow-list of trusted application handlers."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, tool: ToolSpec) -> None:
        if not isinstance(tool, ToolSpec):
            raise ToolValidationError("Only ToolSpec instances may be registered")
        if tool.name in self._tools:
            raise ToolValidationError(f"Duplicate tool: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"Unknown tool: {name}") from exc

    def validate_call(self, name: str, arguments: Mapping[str, object]) -> tuple[ToolSpec, dict[str, object]]:
        spec = self.get(name)
        return spec, spec.validate_arguments(arguments)

    def list_tools(self) -> list[ToolSpec]:
        return sorted(self._tools.values(), key=lambda item: item.name)

    def discover(self, query: str, *, limit: int = 5) -> list[dict[str, object]]:
        """Rank registered non-destructive tools against explicit capability metadata."""
        if not isinstance(query, str) or not query.strip() or len(query) > 4000:
            raise ValueError("Discovery query must contain 1 to 4000 characters")
        if not 1 <= limit <= 20:
            raise ValueError("Discovery limit must be between 1 and 20")
        stopwords = {
            "a", "an", "and", "do", "for", "from", "in", "is", "it", "me", "my", "of", "on",
            "please", "the", "to", "with", "ka", "ki", "ko", "ke", "karo", "kijiye", "mere",
            "meri", "mein", "par", "batao", "mujhe", "aap", "aapko", "saari", "sab",
            "ye", "yeh", "woh", "wo", "kar",
        }
        query_terms = set(re.findall(r"[a-z0-9]{2,}", query.casefold())) - stopwords
        if not query_terms:
            return []
        matches: list[tuple[int, str, dict[str, object]]] = []
        for tool in self.list_tools():
            if tool.risk is Risk.DESTRUCTIVE or not tool.capabilities:
                continue
            searchable = " ".join(tool.capabilities).casefold()
            tool_terms = set(re.findall(r"[a-z0-9]{2,}", searchable)) - stopwords
            matched = sorted(
                capability for capability in tool.capabilities
                if capability in query.casefold()
                or bool(query_terms & set(re.findall(r"[a-z0-9]{2,}", capability)))
            )
            score = len(query_terms & tool_terms) + 2 * sum(
                1 for capability in tool.capabilities if capability in query.casefold()
            )
            if score:
                matches.append((score, tool.name, {
                    "name": tool.name,
                    "description": tool.description,
                    "risk": tool.risk.value,
                    "capabilities": sorted(tool.capabilities),
                    "matched_capabilities": matched,
                    "score": score,
                }))
        matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in matches[:limit]]
