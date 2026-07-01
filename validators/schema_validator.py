"""
Schema Validator
----------------
Validates projected output records against the runtime configuration
schema. Catches type mismatches, missing required fields, and
structural issues *before* the output leaves the pipeline.

This is the "last line of defense" — the assignment says
"validate output before returning it."
"""

from typing import Dict, Any, List, Tuple
from normalizers.phone import is_valid_e164


# Map config type strings to Python type checks
_TYPE_CHECKERS = {
    "string":   lambda v: isinstance(v, str),
    "number":   lambda v: isinstance(v, (int, float)),
    "integer":  lambda v: isinstance(v, int),
    "boolean":  lambda v: isinstance(v, bool),
    "array":    lambda v: isinstance(v, list),
    "object":   lambda v: isinstance(v, dict),
    "string[]": lambda v: isinstance(v, list) and all(isinstance(i, str) for i in v),
}


class SchemaValidator:
    """
    Validates projected candidate records against the output config schema.
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.field_defs = config.get("fields", [])

    def validate(self, record: Dict[str, Any]) -> List[str]:
        """
        Validate a single projected record.

        Returns a list of error/warning strings. Empty list = valid.
        """
        errors = []

        for field_def in self.field_defs:
            path = field_def.get("path")
            expected_type = field_def.get("type")
            is_required = field_def.get("required", False)

            value = record.get(path)

            # Check required fields
            if is_required and (value is None or value == "" or value == []):
                errors.append(
                    f"REQUIRED_MISSING: Field '{path}' is required but missing or empty."
                )
                continue

            # Skip type checks for null/missing optional fields
            if value is None:
                continue

            # Type validation
            if expected_type and expected_type in _TYPE_CHECKERS:
                checker = _TYPE_CHECKERS[expected_type]
                if not checker(value):
                    actual_type = type(value).__name__
                    errors.append(
                        f"TYPE_MISMATCH: Field '{path}' expected type '{expected_type}' "
                        f"but got '{actual_type}' (value: {repr(value)[:80]})."
                    )

            # Format validation — check E.164 for phone fields
            normalize_key = field_def.get("normalize", "")
            if normalize_key.upper() == "E164" and value is not None:
                if isinstance(value, str) and not is_valid_e164(value):
                    errors.append(
                        f"FORMAT_INVALID: Field '{path}' has normalize=E164 but "
                        f"value {repr(value)} is not a valid E.164 number "
                        f"(expected +digits, 7-15 digits total)."
                    )

        # Check for unexpected fields (fields in record but not in config)
        configured_paths = {fd.get("path") for fd in self.field_defs}
        # Allow metadata fields
        metadata_fields = {"_overall_confidence", "_provenance"}
        for key in record:
            if key not in configured_paths and key not in metadata_fields:
                errors.append(
                    f"UNEXPECTED_FIELD: Field '{key}' is present in output "
                    f"but not defined in the config schema."
                )

        return errors

    def validate_batch(
        self, records: List[Dict[str, Any]]
    ) -> Tuple[int, int, List[Dict[str, Any]]]:
        """
        Validate a batch of projected records.

        Returns
        -------
        tuple[int, int, list[dict]]
            (valid_count, invalid_count, list of error details per invalid record)
        """
        valid = 0
        invalid = 0
        error_details = []

        for idx, record in enumerate(records):
            errors = self.validate(record)
            if errors:
                invalid += 1
                error_details.append({
                    "record_index": idx,
                    "candidate_id": record.get("candidate_id", "unknown"),
                    "errors": errors,
                })
            else:
                valid += 1

        return valid, invalid, error_details
