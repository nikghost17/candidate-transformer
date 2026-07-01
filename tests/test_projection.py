"""
Rigorous tests for the Projection and Validation layers.

Covers every documented feature of Projector and SchemaValidator:
  - Simple field extraction
  - Field renaming (path ≠ from)
  - Nested dot-path resolution (location.city, links.github)
  - Array-index path (emails[0], phones[1])
  - List-projection path (skills[].name)
  - on_missing policies: null, omit, error
  - include_confidence toggle
  - Per-field normalizers: E164, canonical, ISO-3166
  - Unknown normalizer (safe fallback)
  - project_all() batch with error isolation
  - SchemaValidator: required fields, type checks, unexpected fields, batch
"""

import pytest
from models.candidate import Candidate, Skill, Location, Links, Experience, ProvenanceRecord
from projection.projector import Projector
from validators.schema_validator import SchemaValidator


# ─────────────────────────────────────────────────────────────────────────────
# Helpers — build minimal Candidate objects for tests
# ─────────────────────────────────────────────────────────────────────────────

def make_candidate(**kwargs) -> Candidate:
    """Return a Candidate with sane defaults, overridden by kwargs."""
    defaults = dict(
        candidate_id="test-001",
        full_name="Alice Smith",
        emails=["alice@work.com"],
        phones=["+15551234567"],
        headline="Senior Engineer",
        years_experience=8.0,
        skills=[
            Skill(name="python", confidence=0.9, sources=["recruiter_csv"]),
            Skill(name="react.js", confidence=0.8, sources=["recruiter_csv"]),
        ],
        location=Location(city="San Francisco", region="CA", country="US"),
        links=Links(
            linkedin="https://linkedin.com/in/alice",
            github="https://github.com/alice",
            portfolio="https://alice.dev",
        ),
        experience=[
            Experience(company="TechCorp", title="Senior Engineer"),
            Experience(company="OldCo", title="Junior Engineer"),
        ],
        overall_confidence=0.85,
        provenance=[
            ProvenanceRecord(field_name="full_name", source="recruiter_csv",
                             method="extracted", confidence=0.9),
        ],
    )
    defaults.update(kwargs)
    return Candidate(**defaults)


def projector(fields, *, on_missing="null", include_confidence=False):
    """Build a Projector from a list of field defs."""
    return Projector({
        "fields": fields,
        "on_missing": on_missing,
        "include_confidence": include_confidence,
    })


# ═════════════════════════════════════════════════════════════════════════════
# 1. SIMPLE FIELD EXTRACTION
# ═════════════════════════════════════════════════════════════════════════════

class TestSimpleFieldExtraction:

    def test_extracts_top_level_string(self):
        p = projector([{"path": "full_name", "type": "string"}])
        out = p.project(make_candidate())
        assert out["full_name"] == "Alice Smith"

    def test_extracts_top_level_number(self):
        p = projector([{"path": "years_experience", "type": "number"}])
        out = p.project(make_candidate())
        assert out["years_experience"] == 8.0

    def test_extracts_list_field_as_list(self):
        p = projector([{"path": "emails", "type": "array"}])
        out = p.project(make_candidate())
        assert out["emails"] == ["alice@work.com"]

    def test_multiple_fields_all_present(self):
        p = projector([
            {"path": "full_name"},
            {"path": "years_experience"},
            {"path": "headline"},
        ])
        out = p.project(make_candidate())
        assert out["full_name"] == "Alice Smith"
        assert out["years_experience"] == 8.0
        assert out["headline"] == "Senior Engineer"

    def test_only_configured_fields_appear_in_output(self):
        """No extra fields should leak through."""
        p = projector([{"path": "full_name"}])
        out = p.project(make_candidate())
        assert list(out.keys()) == ["full_name"]

    def test_candidate_id_extracted(self):
        p = projector([{"path": "candidate_id"}])
        out = p.project(make_candidate())
        assert out["candidate_id"] == "test-001"


# ═════════════════════════════════════════════════════════════════════════════
# 2. FIELD RENAMING  (path ≠ from)
# ═════════════════════════════════════════════════════════════════════════════

class TestFieldRenaming:

    def test_from_renames_field_in_output(self):
        """'from: full_name' with 'path: name' → output key is 'name'."""
        p = projector([{"path": "name", "from": "full_name"}])
        out = p.project(make_candidate())
        assert "name" in out
        assert "full_name" not in out
        assert out["name"] == "Alice Smith"

    def test_primary_email_from_emails_array(self):
        p = projector([{"path": "primary_email", "from": "emails[0]"}])
        out = p.project(make_candidate())
        assert out["primary_email"] == "alice@work.com"

    def test_multiple_renames_in_one_config(self):
        p = projector([
            {"path": "name",  "from": "full_name"},
            {"path": "email", "from": "emails[0]"},
            {"path": "title", "from": "headline"},
        ])
        out = p.project(make_candidate())
        assert out["name"] == "Alice Smith"
        assert out["email"] == "alice@work.com"
        assert out["title"] == "Senior Engineer"
        # Original names must NOT appear
        assert "full_name" not in out
        assert "emails" not in out
        assert "headline" not in out


# ═════════════════════════════════════════════════════════════════════════════
# 3. NESTED DOT-PATH RESOLUTION
# ═════════════════════════════════════════════════════════════════════════════

class TestDotPathResolution:

    def test_location_city(self):
        p = projector([{"path": "city", "from": "location.city"}])
        out = p.project(make_candidate())
        assert out["city"] == "San Francisco"

    def test_location_region(self):
        p = projector([{"path": "region", "from": "location.region"}])
        out = p.project(make_candidate())
        assert out["region"] == "CA"

    def test_location_country(self):
        p = projector([{"path": "country", "from": "location.country"}])
        out = p.project(make_candidate())
        assert out["country"] == "US"

    def test_links_github(self):
        p = projector([{"path": "github", "from": "links.github"}])
        out = p.project(make_candidate())
        assert out["github"] == "https://github.com/alice"

    def test_links_portfolio(self):
        p = projector([{"path": "portfolio", "from": "links.portfolio"}])
        out = p.project(make_candidate())
        assert out["portfolio"] == "https://alice.dev"

    def test_links_linkedin(self):
        p = projector([{"path": "linkedin", "from": "links.linkedin"}])
        out = p.project(make_candidate())
        assert out["linkedin"] == "https://linkedin.com/in/alice"

    def test_missing_nested_field_returns_null(self):
        """links.other_url doesn't exist → should return null, not crash."""
        p = projector([{"path": "other", "from": "links.other_url"}])
        out = p.project(make_candidate())
        assert out["other"] is None

    def test_null_parent_returns_null(self):
        """If location is None, location.city should be null, not crash."""
        cand = make_candidate(location=None)
        p = projector([{"path": "city", "from": "location.city"}])
        out = p.project(cand)
        assert out["city"] is None


# ═════════════════════════════════════════════════════════════════════════════
# 4. ARRAY INDEX PATHS
# ═════════════════════════════════════════════════════════════════════════════

class TestArrayIndexPaths:

    def test_emails_index_0(self):
        p = projector([{"path": "primary_email", "from": "emails[0]"}])
        out = p.project(make_candidate(emails=["a@b.com", "c@d.com"]))
        assert out["primary_email"] == "a@b.com"

    def test_emails_index_1(self):
        p = projector([{"path": "secondary_email", "from": "emails[1]"}])
        out = p.project(make_candidate(emails=["a@b.com", "c@d.com"]))
        assert out["secondary_email"] == "c@d.com"

    def test_phones_index_0(self):
        p = projector([{"path": "phone", "from": "phones[0]"}])
        out = p.project(make_candidate(phones=["+15551234567"]))
        assert out["phone"] == "+15551234567"

    def test_out_of_bounds_index_returns_null(self):
        """emails[5] on a 1-item list → null, not IndexError."""
        p = projector([{"path": "extra_email", "from": "emails[5]"}])
        out = p.project(make_candidate(emails=["only@one.com"]))
        assert out["extra_email"] is None

    def test_index_on_empty_list_returns_null(self):
        p = projector([{"path": "phone", "from": "phones[0]"}])
        out = p.project(make_candidate(phones=[]))
        assert out["phone"] is None

    def test_index_on_null_field_returns_null(self):
        """phones field is always a list (Pydantic enforced); empty list → phones[0] is null."""
        p = projector([{"path": "phone", "from": "phones[0]"}])
        out = p.project(make_candidate(phones=[]))
        assert out["phone"] is None


# ═════════════════════════════════════════════════════════════════════════════
# 5. LIST PROJECTION PATHS  (skills[].name)
# ═════════════════════════════════════════════════════════════════════════════

class TestListProjectionPaths:

    def test_skills_list_projection(self):
        p = projector([{"path": "skills", "from": "skills[].name"}])
        out = p.project(make_candidate())
        assert out["skills"] == ["python", "react.js"]

    def test_list_projection_preserves_order(self):
        cand = make_candidate(skills=[
            Skill(name="sql", confidence=0.7, sources=["csv"]),
            Skill(name="python", confidence=0.9, sources=["csv"]),
            Skill(name="docker", confidence=0.8, sources=["csv"]),
        ])
        p = projector([{"path": "skills", "from": "skills[].name"}])
        out = p.project(cand)
        assert out["skills"] == ["sql", "python", "docker"]

    def test_list_projection_on_empty_list_returns_null(self):
        cand = make_candidate(skills=[])
        p = projector([{"path": "skills", "from": "skills[].name"}])
        out = p.project(cand)
        assert out["skills"] is None

    def test_experience_company_projection(self):
        p = projector([{"path": "companies", "from": "experience[].company"}])
        out = p.project(make_candidate())
        assert out["companies"] == ["TechCorp", "OldCo"]

    def test_experience_title_projection(self):
        p = projector([{"path": "titles", "from": "experience[].title"}])
        out = p.project(make_candidate())
        assert out["titles"] == ["Senior Engineer", "Junior Engineer"]


# ═════════════════════════════════════════════════════════════════════════════
# 6. on_missing POLICIES
# ═════════════════════════════════════════════════════════════════════════════

class TestOnMissingPolicies:

    def test_null_policy_includes_field_as_none(self):
        cand = make_candidate(phones=[])
        p = projector([{"path": "phone", "from": "phones[0]"}], on_missing="null")
        out = p.project(cand)
        assert "phone" in out
        assert out["phone"] is None

    def test_omit_policy_skips_missing_field(self):
        cand = make_candidate(phones=[])
        p = projector([{"path": "phone", "from": "phones[0]"}], on_missing="omit")
        out = p.project(cand)
        assert "phone" not in out

    def test_omit_policy_keeps_present_fields(self):
        p = projector([
            {"path": "full_name"},
            {"path": "phone", "from": "phones[0]"},
        ], on_missing="omit")
        out = p.project(make_candidate(phones=[]))
        assert "full_name" in out
        assert "phone" not in out

    def test_error_policy_raises_on_required_missing(self):
        cand = make_candidate(phones=[])
        p = projector(
            [{"path": "phone", "from": "phones[0]", "required": True}],
            on_missing="error"
        )
        with pytest.raises(ValueError, match="phone"):
            p.project(cand)

    def test_error_policy_does_not_raise_when_value_present(self):
        p = projector(
            [{"path": "full_name", "required": True}],
            on_missing="error"
        )
        out = p.project(make_candidate())
        assert out["full_name"] == "Alice Smith"

    def test_null_policy_for_none_location(self):
        cand = make_candidate(location=None)
        p = projector([{"path": "location", "type": "object"}], on_missing="null")
        out = p.project(cand)
        assert out["location"] is None

    def test_omit_policy_for_empty_skills_list(self):
        cand = make_candidate(skills=[])
        p = projector(
            [{"path": "skills", "from": "skills[].name"}],
            on_missing="omit"
        )
        out = p.project(cand)
        assert "skills" not in out


# ═════════════════════════════════════════════════════════════════════════════
# 7. include_confidence TOGGLE
# ═════════════════════════════════════════════════════════════════════════════

class TestIncludeConfidence:

    def test_confidence_off_by_default(self):
        p = projector([{"path": "full_name"}])
        out = p.project(make_candidate())
        assert "_overall_confidence" not in out
        assert "_provenance" not in out

    def test_confidence_on_adds_metadata(self):
        p = projector([{"path": "full_name"}], include_confidence=True)
        out = p.project(make_candidate())
        assert "_overall_confidence" in out
        assert "_provenance" in out

    def test_confidence_value_matches_candidate(self):
        p = projector([{"path": "full_name"}], include_confidence=True)
        out = p.project(make_candidate(overall_confidence=0.91))
        assert out["_overall_confidence"] == 0.91

    def test_provenance_is_list(self):
        p = projector([{"path": "full_name"}], include_confidence=True)
        out = p.project(make_candidate())
        assert isinstance(out["_provenance"], list)

    def test_provenance_contains_expected_record(self):
        p = projector([{"path": "full_name"}], include_confidence=True)
        out = p.project(make_candidate())
        prov = out["_provenance"]
        assert any(r["field_name"] == "full_name" for r in prov)


# ═════════════════════════════════════════════════════════════════════════════
# 8. PER-FIELD NORMALIZERS
# ═════════════════════════════════════════════════════════════════════════════

class TestPerFieldNormalizers:

    # --- E164 normalizer ---

    def test_e164_normalizer_on_string(self):
        """A raw phone string in a field gets E.164-normalized."""
        p = projector([{"path": "phone", "from": "phones[0]", "normalize": "E164"}])
        out = p.project(make_candidate(phones=["(555) 000-1111"]))
        assert out["phone"] == "+15550001111"

    def test_e164_normalizer_already_e164_unchanged(self):
        p = projector([{"path": "phone", "from": "phones[0]", "normalize": "E164"}])
        out = p.project(make_candidate(phones=["+447911123456"]))
        assert out["phone"] == "+447911123456"

    def test_e164_lowercase_key_also_works(self):
        p = projector([{"path": "phone", "from": "phones[0]", "normalize": "e164"}])
        out = p.project(make_candidate(phones=["555.123.4567"]))
        assert out["phone"] == "+15551234567"

    # --- canonical normalizer ---

    def test_canonical_normalizer_on_list(self):
        """skills[].name → each name gets re-canonicalized (idempotent if already canonical)."""
        p = projector([{"path": "skills", "from": "skills[].name", "normalize": "canonical"}])
        cand = make_candidate(skills=[
            Skill(name="Python", confidence=0.9, sources=["csv"]),
            Skill(name="ML", confidence=0.8, sources=["csv"]),
        ])
        out = p.project(cand)
        assert "python" in out["skills"]
        assert "machine learning" in out["skills"]

    def test_canonical_normalizer_on_string(self):
        """A single skill string gets canonicalized."""
        p = projector([{"path": "skill", "from": "skills[0].name", "normalize": "canonical"}])
        # Use a candidate where the first skill is not yet canonical
        cand = make_candidate(skills=[Skill(name="JS", confidence=0.9, sources=["csv"])])
        out = p.project(cand)
        assert out["skill"] == "javascript"

    # --- ISO-3166 normalizer ---

    def test_iso3166_normalizer_on_location_object(self):
        """Whole location object → country sub-field normalized to ISO code."""
        cand = make_candidate(
            location=Location(city="Mumbai", region="Maharashtra", country="India")
        )
        p = projector([{"path": "location", "normalize": "ISO-3166"}])
        out = p.project(cand)
        assert out["location"]["country"] == "IN"

    def test_iso3166_normalizer_on_country_string(self):
        p = projector([{"path": "country", "from": "location.country", "normalize": "ISO-3166"}])
        cand = make_candidate(
            location=Location(city="Berlin", country="Germany")
        )
        out = p.project(cand)
        assert out["country"] == "DE"

    def test_iso3166_lowercase_key_works(self):
        p = projector([{"path": "country", "from": "location.country", "normalize": "iso3166"}])
        cand = make_candidate(location=Location(country="United Kingdom"))
        out = p.project(cand)
        assert out["country"] == "GB"

    # --- Unknown normalizer (should not crash) ---

    def test_unknown_normalizer_returns_value_unchanged(self):
        p = projector([{"path": "full_name", "normalize": "NONEXISTENT"}])
        out = p.project(make_candidate())
        assert out["full_name"] == "Alice Smith"


# ═════════════════════════════════════════════════════════════════════════════
# 9. project_all() BATCH PROJECTION
# ═════════════════════════════════════════════════════════════════════════════

class TestProjectAll:

    def test_projects_multiple_candidates(self):
        cand1 = make_candidate(candidate_id="001", full_name="Alice")
        cand2 = make_candidate(candidate_id="002", full_name="Bob")
        p = projector([{"path": "full_name"}])
        results, errors = p.project_all([cand1, cand2])
        assert len(results) == 2
        assert errors == []
        names = [r["full_name"] for r in results]
        assert "Alice" in names
        assert "Bob" in names

    def test_empty_list_returns_empty(self):
        p = projector([{"path": "full_name"}])
        results, errors = p.project_all([])
        assert results == []
        assert errors == []

    def test_error_in_one_candidate_isolated(self):
        """on_missing=error + missing required field → that candidate's error is
        captured; other candidates still project successfully."""
        cand_ok = make_candidate(candidate_id="ok", emails=["a@b.com"])
        cand_bad = make_candidate(candidate_id="bad", emails=[])
        p = projector(
            [{"path": "email", "from": "emails[0]", "required": True}],
            on_missing="error"
        )
        results, errors = p.project_all([cand_ok, cand_bad])
        assert len(results) == 1
        assert len(errors) == 1
        assert results[0]["email"] == "a@b.com"

    def test_overall_confidence_in_batch(self):
        cand1 = make_candidate(overall_confidence=0.80)
        cand2 = make_candidate(overall_confidence=0.95)
        p = projector([{"path": "full_name"}], include_confidence=True)
        results, _ = p.project_all([cand1, cand2])
        assert results[0]["_overall_confidence"] == 0.80
        assert results[1]["_overall_confidence"] == 0.95


# ═════════════════════════════════════════════════════════════════════════════
# 10. SCHEMA VALIDATOR — validate()
# ═════════════════════════════════════════════════════════════════════════════

class TestSchemaValidatorSingle:

    def _config(self, fields):
        return {"fields": fields}

    def test_valid_record_returns_no_errors(self):
        config = self._config([
            {"path": "full_name", "type": "string", "required": True},
            {"path": "primary_email", "type": "string", "required": True},
        ])
        v = SchemaValidator(config)
        errors = v.validate({"full_name": "Alice", "primary_email": "a@b.com"})
        assert errors == []

    def test_required_missing_field_raises_error(self):
        config = self._config([{"path": "full_name", "type": "string", "required": True}])
        v = SchemaValidator(config)
        errors = v.validate({"full_name": None})
        assert any("REQUIRED_MISSING" in e for e in errors)
        assert any("full_name" in e for e in errors)

    def test_required_empty_string_fails(self):
        config = self._config([{"path": "name", "type": "string", "required": True}])
        v = SchemaValidator(config)
        errors = v.validate({"name": ""})
        assert any("REQUIRED_MISSING" in e for e in errors)

    def test_required_empty_list_fails(self):
        config = self._config([{"path": "skills", "type": "array", "required": True}])
        v = SchemaValidator(config)
        errors = v.validate({"skills": []})
        assert any("REQUIRED_MISSING" in e for e in errors)

    def test_type_mismatch_string_expected_got_int(self):
        config = self._config([{"path": "full_name", "type": "string"}])
        v = SchemaValidator(config)
        errors = v.validate({"full_name": 12345})
        assert any("TYPE_MISMATCH" in e for e in errors)
        assert any("full_name" in e for e in errors)

    def test_type_mismatch_number_expected_got_string(self):
        config = self._config([{"path": "years_experience", "type": "number"}])
        v = SchemaValidator(config)
        errors = v.validate({"years_experience": "eight"})
        assert any("TYPE_MISMATCH" in e for e in errors)

    def test_type_mismatch_array_expected_got_string(self):
        config = self._config([{"path": "skills", "type": "array"}])
        v = SchemaValidator(config)
        errors = v.validate({"skills": "python"})
        assert any("TYPE_MISMATCH" in e for e in errors)

    def test_type_mismatch_object_expected_got_list(self):
        config = self._config([{"path": "location", "type": "object"}])
        v = SchemaValidator(config)
        errors = v.validate({"location": ["not", "an", "object"]})
        assert any("TYPE_MISMATCH" in e for e in errors)

    def test_string_array_type_check_passes(self):
        config = self._config([{"path": "skills", "type": "string[]"}])
        v = SchemaValidator(config)
        errors = v.validate({"skills": ["python", "sql"]})
        assert errors == []

    def test_string_array_fails_if_contains_non_string(self):
        config = self._config([{"path": "skills", "type": "string[]"}])
        v = SchemaValidator(config)
        errors = v.validate({"skills": ["python", 123]})
        assert any("TYPE_MISMATCH" in e for e in errors)

    def test_null_optional_field_skips_type_check(self):
        """Optional fields with null value should not trigger type error."""
        config = self._config([{"path": "phone", "type": "string"}])
        v = SchemaValidator(config)
        errors = v.validate({"phone": None})
        assert errors == []

    def test_unexpected_field_triggers_error(self):
        config = self._config([{"path": "full_name", "type": "string"}])
        v = SchemaValidator(config)
        errors = v.validate({"full_name": "Alice", "sneaky_extra": "bad"})
        assert any("UNEXPECTED_FIELD" in e for e in errors)
        assert any("sneaky_extra" in e for e in errors)

    def test_metadata_fields_are_not_unexpected(self):
        """_overall_confidence and _provenance are always allowed."""
        config = self._config([{"path": "full_name"}])
        v = SchemaValidator(config)
        errors = v.validate({
            "full_name": "Alice",
            "_overall_confidence": 0.9,
            "_provenance": [],
        })
        assert not any("UNEXPECTED_FIELD" in e for e in errors)

    def test_multiple_errors_reported_together(self):
        config = self._config([
            {"path": "full_name", "type": "string", "required": True},
            {"path": "primary_email", "type": "string", "required": True},
        ])
        v = SchemaValidator(config)
        errors = v.validate({"full_name": None, "primary_email": None})
        assert len(errors) == 2


# ═════════════════════════════════════════════════════════════════════════════
# 11. SCHEMA VALIDATOR — validate_batch()
# ═════════════════════════════════════════════════════════════════════════════

class TestSchemaValidatorBatch:

    def _config(self, fields):
        return {"fields": fields}

    def test_all_valid_records(self):
        config = self._config([{"path": "full_name", "type": "string", "required": True}])
        v = SchemaValidator(config)
        records = [{"full_name": "Alice"}, {"full_name": "Bob"}]
        valid, invalid, details = v.validate_batch(records)
        assert valid == 2
        assert invalid == 0
        assert details == []

    def test_one_invalid_one_valid(self):
        config = self._config([{"path": "full_name", "type": "string", "required": True}])
        v = SchemaValidator(config)
        records = [{"full_name": "Alice"}, {"full_name": None}]
        valid, invalid, details = v.validate_batch(records)
        assert valid == 1
        assert invalid == 1
        assert len(details) == 1
        assert details[0]["record_index"] == 1

    def test_all_invalid_records(self):
        config = self._config([{"path": "email", "type": "string", "required": True}])
        v = SchemaValidator(config)
        records = [{"email": None}, {"email": None}, {"email": None}]
        valid, invalid, _ = v.validate_batch(records)
        assert valid == 0
        assert invalid == 3

    def test_empty_batch_returns_zeros(self):
        config = self._config([{"path": "full_name"}])
        v = SchemaValidator(config)
        valid, invalid, details = v.validate_batch([])
        assert valid == 0
        assert invalid == 0
        assert details == []

    def test_error_details_contain_record_index(self):
        config = self._config([{"path": "name", "type": "string", "required": True}])
        v = SchemaValidator(config)
        records = [
            {"name": "Alice"},
            {"name": None},
            {"name": "Carol"},
            {"name": None},
        ]
        _, _, details = v.validate_batch(records)
        indices = [d["record_index"] for d in details]
        assert 1 in indices
        assert 3 in indices
        assert 0 not in indices
        assert 2 not in indices


# ═════════════════════════════════════════════════════════════════════════════
# 12. END-TO-END: Projector → Validator pipeline
# ═════════════════════════════════════════════════════════════════════════════

class TestProjectorValidatorIntegration:

    def test_full_default_config_projects_and_validates(self):
        """Simulate the default output_config.json running on a complete candidate."""
        config = {
            "fields": [
                {"path": "candidate_id", "type": "string"},
                {"path": "full_name", "type": "string", "required": True},
                {"path": "primary_email", "from": "emails[0]", "type": "string", "required": True},
                {"path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164"},
                {"path": "location", "type": "object"},
                {"path": "links", "type": "object"},
                {"path": "headline", "type": "string"},
                {"path": "years_experience", "type": "number"},
                {"path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical"},
                {"path": "experience", "type": "array"},
                {"path": "education", "type": "array"},
            ],
            "include_confidence": True,
            "on_missing": "null",
        }
        p = Projector(config)
        v = SchemaValidator(config)

        cand = make_candidate()
        projected = p.project(cand)
        errors = v.validate(projected)

        assert errors == []
        assert projected["full_name"] == "Alice Smith"
        assert projected["primary_email"] == "alice@work.com"
        assert projected["phone"] == "+15551234567"
        assert projected["location"]["city"] == "San Francisco"
        assert "python" in projected["skills"]
        assert "_overall_confidence" in projected

    def test_custom_config_slim_4_fields(self):
        """Simulate custom_config.json with only 4 fields."""
        config = {
            "fields": [
                {"path": "full_name", "type": "string", "required": True},
                {"path": "primary_email", "from": "emails[0]", "type": "string", "required": True},
                {"path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164"},
                {"path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical"},
            ],
            "include_confidence": True,
            "on_missing": "null",
        }
        p = Projector(config)
        v = SchemaValidator(config)

        cand = make_candidate()
        projected = p.project(cand)
        errors = v.validate(projected)

        assert errors == []
        # Exactly 4 fields + 2 metadata
        assert set(projected.keys()) == {
            "full_name", "primary_email", "phone", "skills",
            "_overall_confidence", "_provenance",
        }

    def test_candidate_with_no_email_fails_required_validation(self):
        config = {
            "fields": [
                {"path": "full_name", "type": "string", "required": True},
                {"path": "primary_email", "from": "emails[0]", "type": "string", "required": True},
            ],
            "on_missing": "null",
        }
        p = Projector(config)
        v = SchemaValidator(config)

        cand = make_candidate(emails=[])
        projected = p.project(cand)
        errors = v.validate(projected)

        assert any("primary_email" in e for e in errors)
        assert any("REQUIRED_MISSING" in e for e in errors)

    def test_omit_policy_output_passes_validator(self):
        """With on_missing=omit, missing fields are absent → validator should not see them."""
        config = {
            "fields": [
                {"path": "full_name", "type": "string", "required": True},
                {"path": "phone", "from": "phones[0]", "type": "string"},
            ],
            "on_missing": "omit",
        }
        p = Projector(config)
        v = SchemaValidator(config)

        cand = make_candidate(phones=[])
        projected = p.project(cand)
        errors = v.validate(projected)

        assert "phone" not in projected
        assert errors == []
