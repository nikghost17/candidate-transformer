"""
Projector — Configurable Output Layer
--------------------------------------
Transforms the internal canonical Candidate record into the shape
requested by a runtime JSON configuration.

Capabilities:
  - Select a subset of fields
  - Rename / remap a field from a canonical path (the "from" key)
  - Apply per-field normalization:
      * "E164"      → phone numbers to E.164
      * "canonical" → skill names to canonical vocab
      * "ISO-3166"  → country names to ISO 3166-1 alpha-2 codes
  - Resolve nested dot-paths (location.city, links.github)
  - Resolve array-element paths (emails[0], phones[1])
  - Resolve list-projection paths (skills[].name → list of skill names)
  - Toggle provenance and confidence on/off
  - Handle missing values: null, omit, or error
"""

from typing import Dict, Any, List, Optional
from models.candidate import Candidate
from normalizers.phone import normalize_phone
from normalizers.skills import canonicalize_skill
from normalizers.country import normalize_country


class Projector:
    """
    Applies a runtime configuration to reshape Candidate records
    into the requested output schema.
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.on_missing = config.get("on_missing", "null")  # "null" | "omit" | "error"
        self.include_confidence = config.get("include_confidence", False)

        # Pre-build normalizer dispatch table
        self._normalizers = {
            "E164":      self._normalize_e164,
            "e164":      self._normalize_e164,
            "canonical": self._normalize_canonical,
            "ISO-3166":  self._normalize_iso3166,
            "iso-3166":  self._normalize_iso3166,
            "iso3166":   self._normalize_iso3166,
        }

    # ------------------------------------------------------------------
    # Path Resolution Engine
    # ------------------------------------------------------------------

    def _resolve_path(self, data: Dict[str, Any], path: str) -> Any:
        """
        Resolve a dot-separated path against a nested dictionary.

        Supported path patterns:
          - "full_name"          → simple key lookup
          - "location.city"     → nested dot access
          - "emails[0]"         → array index access
          - "skills[].name"     → list projection (returns list of values)
          - "links.github"      → nested object field access

        Parameters
        ----------
        data : dict
            The Candidate serialized as a dictionary.
        path : str
            The dot/bracket-separated path to resolve.

        Returns
        -------
        The resolved value, or None if the path doesn't exist.
        """
        if not path:
            return None

        # Handle list-projection pattern: "skills[].name"
        if "[]." in path:
            return self._resolve_list_projection(data, path)

        # Handle array-index pattern: "emails[0]"
        if "[" in path and "]" in path:
            return self._resolve_array_index(data, path)

        # Handle dot-path: "location.city"
        return self._resolve_dot_path(data, path)

    def _resolve_dot_path(self, data: Any, path: str) -> Any:
        """
        Traverse nested dicts using dot-separated keys.
        "location.city" → data["location"]["city"]
        """
        parts = path.split(".")
        current = data

        for part in parts:
            if current is None:
                return None

            # Handle array index within a dot-path segment: "phones[0]"
            if "[" in part and "]" in part:
                return self._resolve_array_index_segment(current, part)

            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None

        return current

    def _resolve_array_index(self, data: Dict[str, Any], path: str) -> Any:
        """
        Resolve "emails[0]" → data["emails"][0]
        Also handles nested: "experience[0].company"
        """
        # Split at the first bracket
        bracket_pos = path.index("[")
        base_key = path[:bracket_pos]
        rest = path[bracket_pos:]

        # Extract index
        try:
            close_bracket = rest.index("]")
            index = int(rest[1:close_bracket])
        except (ValueError, IndexError):
            return None

        # Get the array
        array_val = data.get(base_key)
        if not isinstance(array_val, list) or index >= len(array_val):
            return None

        element = array_val[index]

        # Check if there's more path after the bracket: "[0].company"
        remaining = rest[close_bracket + 1:]
        if remaining.startswith("."):
            remaining = remaining[1:]  # Strip leading dot
            if remaining and isinstance(element, dict):
                return self._resolve_dot_path(element, remaining)

        return element

    def _resolve_array_index_segment(self, data: Any, segment: str) -> Any:
        """Resolve a single path segment with an array index, e.g., 'phones[0]'."""
        bracket_pos = segment.index("[")
        key = segment[:bracket_pos]
        try:
            index = int(segment[bracket_pos + 1 : segment.index("]")])
        except (ValueError, IndexError):
            return None

        if isinstance(data, dict):
            arr = data.get(key)
        else:
            return None

        if isinstance(arr, list) and index < len(arr):
            return arr[index]
        return None

    def _resolve_list_projection(self, data: Dict[str, Any], path: str) -> Any:
        """
        Resolve "skills[].name" → [skill["name"] for skill in data["skills"]]
        """
        base, _, child_path = path.partition("[].")
        
        # Resolve the base path (could itself be nested)
        array_val = self._resolve_dot_path(data, base)

        if not isinstance(array_val, list):
            return None

        result = []
        for item in array_val:
            if isinstance(item, dict):
                val = self._resolve_dot_path(item, child_path)
                if val is not None:
                    result.append(val)
            else:
                # If items aren't dicts, just return the array as-is
                return array_val

        return result if result else None

    # ------------------------------------------------------------------
    # Per-Field Normalization
    # ------------------------------------------------------------------

    def _normalize_e164(self, value: Any) -> Any:
        """Apply E.164 phone normalization."""
        if isinstance(value, str):
            return normalize_phone(value) or value
        if isinstance(value, list):
            return [normalize_phone(v) or v for v in value if isinstance(v, str)]
        return value

    def _normalize_canonical(self, value: Any) -> Any:
        """Apply canonical skill normalization."""
        if isinstance(value, str):
            return canonicalize_skill(value) or value
        if isinstance(value, list):
            return [canonicalize_skill(v) or v for v in value if isinstance(v, str)]
        return value

    def _normalize_iso3166(self, value: Any) -> Any:
        """
        Normalize country names to ISO 3166-1 alpha-2 codes.
        Works on strings and on location objects (normalizes the country field).
        """
        if isinstance(value, str):
            return normalize_country(value) or value
        if isinstance(value, dict) and "country" in value:
            # Called on a whole location object — normalize just the country sub-field
            result = dict(value)
            if result.get("country"):
                result["country"] = normalize_country(result["country"]) or result["country"]
            return result
        return value

    def _apply_normalization(self, value: Any, normalize_key: Optional[str]) -> Any:
        """
        Dispatch to the appropriate normalizer based on the config's 'normalize' key.
        Returns the value unchanged if no normalizer matches.
        """
        if not normalize_key:
            return value

        normalizer_fn = self._normalizers.get(normalize_key)
        if normalizer_fn:
            return normalizer_fn(value)

        # Unknown normalizer — log a warning but don't crash
        return value

    # ------------------------------------------------------------------
    # Main Projection
    # ------------------------------------------------------------------

    def project(self, candidate: Candidate) -> Dict[str, Any]:
        """
        Transform a canonical Candidate into the requested output shape.

        For each field in the config:
          1. Resolve the source path (or use target path as default)
          2. Handle missing values according to on_missing policy
          3. Apply any per-field normalization
          4. Write to the output dict under the target key name

        Parameters
        ----------
        candidate : Candidate
            The internal canonical candidate record.

        Returns
        -------
        dict
            The projected, reshaped output record.
        """
        canonical_dict = candidate.model_dump()
        projected = {}

        for field_def in self.config.get("fields", []):
            target_key = field_def.get("path")
            source_path = field_def.get("from", target_key)
            is_required = field_def.get("required", False)
            normalize_key = field_def.get("normalize")

            # 1. Resolve the value from the canonical dict
            value = self._resolve_path(canonical_dict, source_path)

            # 2. Apply normalization if configured
            if value is not None:
                value = self._apply_normalization(value, normalize_key)

            # 3. Handle missing values
            if value is None or value == "" or value == []:
                if is_required and self.on_missing == "error":
                    raise ValueError(
                        f"Required field '{target_key}' (from '{source_path}') "
                        f"is missing for candidate {candidate.candidate_id}"
                    )

                if self.on_missing == "omit":
                    continue  # Skip this field entirely

                # Default: include as null
                projected[target_key] = None
            else:
                projected[target_key] = value

        # 4. Optionally attach confidence & provenance metadata
        if self.include_confidence:
            projected["_overall_confidence"] = canonical_dict.get("overall_confidence", 0.0)
            projected["_provenance"] = canonical_dict.get("provenance", [])

        return projected

    # ------------------------------------------------------------------
    # Batch Projection
    # ------------------------------------------------------------------

    def project_all(
        self, candidates: List[Candidate]
    ) -> tuple[List[Dict[str, Any]], List[str]]:
        """
        Project a list of candidates, collecting errors without crashing.

        Returns
        -------
        tuple[list[dict], list[str]]
            (projected_records, error_messages)
        """
        results = []
        errors = []

        for candidate in candidates:
            try:
                projected = self.project(candidate)
                results.append(projected)
            except ValueError as e:
                errors.append(str(e))

        return results, errors