"""Pytest tests for the Schema-Guided DCAT-AP profile module."""

import sys
from pathlib import Path

# Add the project's src directory to the import path when this file is run
# from the repository's tests/ directory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dcat_profile import (  # noqa: E402
    build_guided_schema,
    create_metadata_item,
    extract_section,
    infer_evidence_location,
    normalize_evidence_location,
    normalize_extraction_result,
    validate_metadata_item,
    validate_result,
)


SAMPLE_README = """# Example Resource
A sample description for a dataset.

## Data
The file sample-data.csv contains the dataset.
It is available at https://example.org/sample-data.csv.

## License
The data is released under the CC BY 4.0 license.
"""


def make_missing_dataset_item(field):
    return create_metadata_item(
        field=field,
        subject="dataset",
        reason="No explicit information was identified in this test README.",
        status="missing",
    )


def make_missing_distribution_item(field, subject):
    return create_metadata_item(
        field=field,
        subject=subject,
        reason="No explicit value was identified in this test README.",
        status="missing",
    )


def make_complete_dataset_metadata():
    title = create_metadata_item(
        field="Title",
        subject="dataset",
        value="Example Resource",
        evidence="# Example Resource",
        evidence_location={"type": "line", "reference": "Line 1"},
        confidence="high",
        reason="The README heading identifies the resource name.",
        status="present",
    )
    return [
        title,
        make_missing_dataset_item("Description"),
        make_missing_dataset_item("Publisher"),
        make_missing_dataset_item("Keyword"),
        make_missing_dataset_item("Landing Page"),
        make_missing_dataset_item("Related Resource"),
        make_missing_dataset_item("Documentation"),
    ]


def test_create_metadata_item_for_dataset_field():
    item = create_metadata_item(
        field="Title",
        subject="dataset",
        value="Example Resource",
        evidence="# Example Resource",
        evidence_location={"type": "line", "reference": "Line 1"},
        confidence="high",
        reason="The README heading identifies the resource name.",
        status="present",
    )

    assert item["subject"] == "dataset"
    assert item["field"] == "Title"
    assert item["resource_class"] == "dcat:Dataset"
    assert item["property_URI"] == "dcterms:title"
    assert item["value"] == "Example Resource"


def test_missing_publisher_is_normalized():
    item = make_missing_dataset_item("Publisher")

    assert item["subject"] == "dataset"
    assert item["value"] is None
    assert item["evidence"] is None
    assert item["evidence_location"] is None
    assert item["confidence"] == "low"
    assert item["status"] == "missing"
    assert item["property_URI"] == "dcterms:publisher"


def test_distribution_item_uses_subject_identifier():
    item = make_missing_distribution_item("Access URL", "distribution:1")

    assert item["subject"] == "distribution:1"
    assert item["resource_class"] == "dcat:Distribution"
    assert item["property_URI"] == "dcat:accessURL"
    assert "resource_name" not in item


def test_dataset_field_rejects_distribution_subject():
    try:
        create_metadata_item(
            field="Title",
            subject="distribution:1",
            status="missing",
        )
    except ValueError as exc:
        assert "Dataset fields must use subject='dataset'" in str(exc)
    else:
        raise AssertionError("A Dataset field must not use a Distribution subject.")


def test_distribution_field_rejects_dataset_subject():
    try:
        create_metadata_item(
            field="Access URL",
            subject="dataset",
            status="missing",
        )
    except ValueError as exc:
        assert "Distribution fields must use subject='distribution:N'" in str(exc)
    else:
        raise AssertionError("A Distribution field must use a Distribution subject.")


def test_invalid_subject_is_rejected():
    try:
        create_metadata_item(
            field="Access URL",
            subject="distribution:0",
            status="missing",
        )
    except ValueError as exc:
        assert "Invalid subject" in str(exc)
    else:
        raise AssertionError("distribution:0 should be rejected.")


def test_unknown_creator_field_is_rejected():
    try:
        create_metadata_item(field="Creator", subject="dataset", status="missing")
    except ValueError as exc:
        assert "Unknown metadata field" in str(exc)
    else:
        raise AssertionError("The obsolete Creator field should be rejected.")


def test_related_resource_accepts_allowed_uri():
    item = create_metadata_item(
        field="Related Resource",
        subject="dataset",
        value="A related research paper",
        evidence="# Example Resource",
        evidence_location={"type": "line", "reference": "Line 1"},
        confidence="medium",
        reason="The test verifies the configured relationship URI.",
        status="present",
        property_uri="dcterms:references",
    )

    assert item["property_URI"] == "dcterms:references"


def test_related_resource_defaults_to_generic_relation_uri():
    item = make_missing_dataset_item("Related Resource")
    assert item["property_URI"] == "dcterms:relation"


def test_valid_evidence_and_line_location():
    item = create_metadata_item(
        field="Title",
        subject="dataset",
        value="Example Resource",
        evidence="# Example Resource",
        evidence_location={"type": "line", "reference": "Line 1"},
        confidence="high",
        reason="The README heading identifies the resource name.",
        status="present",
    )

    assert validate_metadata_item(item, SAMPLE_README) == []


def test_evidence_not_in_readme_is_rejected():
    item = create_metadata_item(
        field="Title",
        subject="dataset",
        value="Example Resource",
        evidence="This text does not occur in the README.",
        evidence_location={"type": "line", "reference": "Line 1"},
        confidence="high",
        reason="This is deliberately invalid test evidence.",
        status="present",
    )

    errors = validate_metadata_item(item, SAMPLE_README)
    assert any("exact substring" in error for error in errors)


def test_wrong_line_location_is_rejected():
    item = create_metadata_item(
        field="Title",
        subject="dataset",
        value="Example Resource",
        evidence="# Example Resource",
        evidence_location={"type": "line", "reference": "Line 2"},
        confidence="high",
        reason="The evidence is deliberately assigned to the wrong line.",
        status="present",
    )

    errors = validate_metadata_item(item, SAMPLE_README)
    assert any("specified line" in error for error in errors)


def test_section_evidence_is_supported():
    item = create_metadata_item(
        field="Description",
        subject="dataset",
        value="The file sample-data.csv contains the dataset.",
        evidence="The file sample-data.csv contains the dataset.",
        evidence_location={"type": "section", "reference": "Data"},
        confidence="high",
        reason="The Data section contains this statement.",
        status="present",
    )

    assert validate_metadata_item(item, SAMPLE_README) == []


def test_setext_markdown_heading_is_supported():
    text = (
        "Dataset\n=======\nThe dataset is described here.\n\n"
        "Other section\n=============\nOther text."
    )
    section = extract_section(text, "Dataset")

    assert section is not None
    assert "The dataset is described here." in section
    assert "Other section" not in section


def test_string_evidence_location_is_normalized():
    assert normalize_evidence_location("lines 12-14, ## Installation") == {
        "type": "line",
        "reference": "Lines 12-14",
    }
    assert normalize_evidence_location("## Dataset") == {
        "type": "section",
        "reference": "Dataset",
    }


def test_complete_result_without_distribution_passes():
    result = {
        "readme_file": "example_README.md",
        "metadata": make_complete_dataset_metadata(),
    }

    assert validate_result(result, SAMPLE_README) == []


def test_complete_result_with_multiple_distributions_passes():
    metadata = make_complete_dataset_metadata()
    for subject in ("distribution:1", "distribution:2"):
        metadata.append(make_missing_distribution_item("Access URL", subject))
        metadata.append(make_missing_distribution_item("License", subject))

    result = {"readme_file": "example_README.md", "metadata": metadata}

    assert validate_result(result, SAMPLE_README) == []


def test_missing_dataset_field_is_detected():
    metadata = make_complete_dataset_metadata()[1:]
    result = {"readme_file": "example_README.md", "metadata": metadata}

    errors = validate_result(result, SAMPLE_README)
    assert any("Missing required Dataset field: Title" in error for error in errors)


def test_distribution_missing_required_field_is_detected():
    metadata = make_complete_dataset_metadata()
    metadata.append(make_missing_distribution_item("Access URL", "distribution:1"))
    result = {"readme_file": "example_README.md", "metadata": metadata}

    errors = validate_result(result, SAMPLE_README)
    assert any("Missing required Distribution field: License for distribution:1" in error for error in errors)


def test_no_dataset_can_return_empty_metadata():
    result = {"readme_file": "software_README.md", "metadata": []}

    assert validate_result(
        result,
        SAMPLE_README,
        dataset_identified=False,
    ) == []


def test_invalid_metadata_item_type_is_reported():
    errors = validate_metadata_item(None, SAMPLE_README)
    assert errors == ["Metadata item must be a dictionary."]


def test_empty_readme_file_name_is_rejected():
    result = {
        "readme_file": "   ",
        "metadata": make_complete_dataset_metadata(),
    }

    errors = validate_result(result, SAMPLE_README)
    assert any("readme_file must be a non-empty string" in error for error in errors)


def test_normalizer_fills_missing_dataset_and_distribution_fields():
    raw_result = {
        "metadata": [
            {
                "subject": "dataset",
                "field": "Title",
                "value": "Example Resource",
                "evidence": "# Example Resource",
                "evidence_location": "Line 1",
                "status": "present",
                "confidence": "high",
                "reason": "The README heading identifies the dataset.",
            },
            {
                "subject": "distribution:1",
                "field": "Access URL",
                "value": "https://example.org/sample-data.csv",
                "evidence": "It is available at https://example.org/sample-data.csv.",
                "evidence_location": "lines 4-6, ## Data",
                "status": "present",
                "confidence": "high",
                "reason": "The README gives the file access URL.",
            },
        ]
    }

    result = normalize_extraction_result(
        raw_result,
        "example_README.md",
        SAMPLE_README,
    )

    dataset_fields = {
        item["field"]
        for item in result["metadata"]
        if item["subject"] == "dataset"
    }
    distribution_fields = {
        item["field"]
        for item in result["metadata"]
        if item["subject"] == "distribution:1"
    }

    assert dataset_fields == {
        "Title", "Description", "Publisher", "Keyword",
        "Landing Page", "Related Resource", "Documentation",
    }
    assert distribution_fields == {"Access URL", "License"}

    # The LLM location string is converted to the structured representation.
    access_url = next(
        item for item in result["metadata"]
        if item["subject"] == "distribution:1" and item["field"] == "Access URL"
    )
    assert access_url["evidence_location"] == {
        "type": "line",
        "reference": "Lines 4-6",
    }


def test_normalizer_does_not_create_distribution_without_distribution_subject():
    raw_result = {
        "metadata": [
            {
                "subject": "dataset",
                "field": "Title",
                "value": "Example Resource",
                "evidence": "# Example Resource",
                "evidence_location": "Line 1",
                "status": "present",
                "confidence": "high",
                "reason": "The README heading identifies the dataset.",
            }
        ]
    }

    result = normalize_extraction_result(
        raw_result,
        "example_README.md",
        SAMPLE_README,
    )

    assert not any(
        item["resource_class"] == "dcat:Distribution"
        for item in result["metadata"]
    )


def test_build_guided_schema_contains_canonical_fields_and_subject_rule():
    schema = build_guided_schema()

    assert "subject" in schema
    assert "distribution:N" in schema
    for field in (
        "Title", "Description", "Publisher", "Keyword",
        "Landing Page", "Related Resource", "Documentation",
        "Access URL", "License",
    ):
        assert field in schema
    assert "Do not return status='missing'" in schema


# ---------------------------------------------------------------------------
# Regression tests for the review comments
# ---------------------------------------------------------------------------

def test_bare_line_number_is_normalized():
    assert normalize_evidence_location("12") == {
        "type": "line",
        "reference": "Lines 12",
    }


def test_bare_line_range_is_normalized():
    assert normalize_evidence_location("9-11") == {
        "type": "line",
        "reference": "Lines 9-11",
    }


def test_multiple_line_ranges_are_preserved():
    assert normalize_evidence_location("lines 1-2, 4") == {
        "type": "line",
        "reference": "Lines 1-2, 4",
    }


def test_numeric_heading_is_not_treated_as_line_reference():
    assert normalize_evidence_location("## Pipeline 2") == {
        "type": "section",
        "reference": "Pipeline 2",
    }


def test_unknown_location_can_be_inferred_from_exact_evidence():
    readme = "# Dataset\nDescription is on this line.\n"
    location = infer_evidence_location(
        "Description is on this line.",
        readme,
    )
    assert location == {"type": "line", "reference": "Line 2"}


def test_unknown_location_is_inferred_during_normalization():
    readme = "# Example Resource\nA dataset for research.\n"
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Description",
                    "value": "A dataset for research.",
                    "evidence": "A dataset for research.",
                    "evidence_location": "unknown",
                    "status": "present",
                    "confidence": "high",
                    "reason": "Explicit description.",
                }
            ]
        },
        "example_README.md",
        readme,
    )
    item = next(
        item for item in result["metadata"]
        if item["field"] == "Description" and item["status"] == "present"
    )
    assert item["evidence_location"] == {
        "type": "line",
        "reference": "Line 2",
    }


def test_inline_backticks_do_not_hide_following_heading():
    text = (
        "# Dataset\n"
        "Install with `pip install x`.\n"
        "## Installation\n"
        "Install dependencies here.\n"
    )
    section = extract_section(text, "Installation")
    assert section is not None
    assert "Install dependencies here." in section


def test_fenced_code_headings_are_ignored():
    text = (
        "# Dataset\n"
        "```bash\n"
        "## Not a real heading\n"
        "pip install x\n"
        "```\n"
        "## Installation\n"
        "Install dependencies here.\n"
    )
    section = extract_section(text, "Installation")
    assert section is not None
    assert "Install dependencies here." in section
    assert "Not a real heading" not in section


def test_indented_markdown_heading_is_recognized():
    text = (
        "# Dataset\n"
        "   ## Installation\n"
        "Install dependencies here.\n"
    )
    section = extract_section(text, "Installation")
    assert section is not None
    assert "Install dependencies here." in section


def test_html_heading_is_recognized():
    text = (
        "# Dataset\n"
        "<h2>Installation</h2>\n"
        "Install dependencies here.\n"
    )
    section = extract_section(text, "Installation")
    assert section is not None
    assert "Install dependencies here." in section


def test_duplicate_section_titles_are_all_checked():
    text = (
        "# Dataset\n"
        "## Data\n"
        "First data section.\n"
        "## Installation\n"
        "Install dependencies.\n"
        "## Data\n"
        "Target evidence is in the second Data section.\n"
    )
    section = extract_section(text, "Data")
    assert section is not None
    assert "First data section." in section
    assert "Target evidence is in the second Data section." in section


def test_multiple_ranges_accept_evidence_in_later_range():
    readme = (
        "# Dataset\n"
        "Other text.\n"
        "Another line.\n"
        "Target evidence is here.\n"
    )
    item = create_metadata_item(
        field="Description",
        subject="dataset",
        value="Target evidence is here.",
        evidence="Target evidence is here.",
        evidence_location={"type": "line", "reference": "Lines 1-2, 4"},
        confidence="high",
        reason="Explicit evidence.",
        status="present",
    )
    assert validate_metadata_item(item, readme) == []


def test_single_space_evidence_is_rejected():
    item = {
        "subject": "dataset",
        "field": "Description",
        "resource_class": "dcat:Dataset",
        "property_URI": "dcterms:description",
        "value": "Description",
        "evidence": " ",
        "evidence_location": {"type": "line", "reference": "Line 1"},
        "confidence": "high",
        "reason": "Invalid whitespace evidence.",
        "status": "present",
    }
    errors = validate_metadata_item(item, "Description\n")
    assert any("must have evidence" in error for error in errors)


def test_url_value_must_appear_in_evidence():
    item = create_metadata_item(
        field="Access URL",
        subject="distribution:1",
        value="https://fake.example/data.csv",
        evidence="Download: https://example.org/data.csv",
        evidence_location={"type": "line", "reference": "Line 1"},
        confidence="high",
        reason="Deliberately mismatched URL.",
        status="present",
    )
    errors = validate_metadata_item(
        item,
        "Download: https://example.org/data.csv\n",
    )
    assert any("must appear explicitly in the evidence" in error for error in errors)


def test_confidence_and_status_are_normalized_case_insensitively():
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Example Resource",
                    "evidence": "# Example Resource",
                    "evidence_location": "Line 1",
                    "confidence": " HIGH ",
                    "status": " PRESENT ",
                    "reason": "Explicit title.",
                }
            ]
        },
        "example_README.md",
        SAMPLE_README,
    )
    title = next(
        item for item in result["metadata"]
        if item["field"] == "Title" and item["status"] == "present"
    )
    assert title["confidence"] == "high"
    assert title["status"] == "present"


def test_non_string_confidence_is_rejected_without_losing_other_items():
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Example Resource",
                    "evidence": "# Example Resource",
                    "evidence_location": "Line 1",
                    "confidence": ["high"],
                    "status": "present",
                    "reason": "Invalid confidence type.",
                },
                {
                    "subject": "dataset",
                    "field": "Description",
                    "value": "A sample description for a dataset.",
                    "evidence": "A sample description for a dataset.",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Valid description.",
                },
            ]
        },
        "example_README.md",
        SAMPLE_README,
    )
    assert any(
        item["field"] == "Description" and item["status"] == "present"
        for item in result["metadata"]
    )
    assert len(result["rejected_items"]) == 1
    assert "confidence must be a string" in result["rejected_items"][0]["reason"]


def test_invalid_item_does_not_discard_valid_items():
    readme = "# Example Dataset\nA valid description.\n"
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Example Dataset",
                    "evidence": "# Example Dataset",
                    "evidence_location": "Line 1",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Valid title.",
                },
                {
                    "subject": "dataset",
                    "field": "Description",
                    "value": "A valid description.",
                    "evidence": "This evidence is not in the README.",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Invalid evidence.",
                },
            ]
        },
        "example_README.md",
        readme,
    )
    assert any(
        item["field"] == "Title" and item["status"] == "present"
        for item in result["metadata"]
    )
    assert len(result["rejected_items"]) == 1
    assert result["rejected_items"][0]["field"] == "Description"


def test_identical_field_value_with_different_evidence_is_merged():
    readme = (
        "# Example Resource\n"
        "The dataset is called Example Resource.\n"
    )
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Example Resource",
                    "evidence": "# Example Resource",
                    "evidence_location": "Line 1",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Title in heading.",
                },
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Example Resource",
                    "evidence": "The dataset is called Example Resource.",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Same title in prose.",
                },
            ]
        },
        "example_README.md",
        readme,
    )
    titles = [
        item for item in result["metadata"]
        if item["field"] == "Title" and item["status"] == "present"
    ]
    assert len(titles) == 1


def test_conflicting_non_repeatable_dataset_value_is_rejected():
    readme = (
        "# Example Resource\n"
        "The project is also named Another Resource.\n"
    )
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Example Resource",
                    "evidence": "# Example Resource",
                    "evidence_location": "Line 1",
                    "confidence": "high",
                    "status": "present",
                    "reason": "First title.",
                },
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Another Resource",
                    "evidence": "The project is also named Another Resource.",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Conflicting title.",
                },
            ]
        },
        "example_README.md",
        readme,
    )
    titles = [
        item for item in result["metadata"]
        if item["field"] == "Title" and item["status"] == "present"
    ]
    assert len(titles) == 1
    assert any(
        "Conflicting value" in str(item["reason"])
        for item in result["rejected_items"]
    )


def test_different_keyword_values_are_preserved():
    readme = "# Dataset\nKeywords: NLP, Machine Learning.\n"
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Keyword",
                    "value": "NLP",
                    "evidence": "Keywords: NLP, Machine Learning.",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "First keyword.",
                },
                {
                    "subject": "dataset",
                    "field": "Keyword",
                    "value": "Machine Learning",
                    "evidence": "Keywords: NLP, Machine Learning.",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Second keyword.",
                },
            ]
        },
        "example_README.md",
        readme,
    )
    keywords = [
        item["value"] for item in result["metadata"]
        if item["field"] == "Keyword" and item["status"] == "present"
    ]
    assert set(keywords) == {"NLP", "Machine Learning"}


def test_distribution_conflicting_licenses_are_reported():
    metadata = make_complete_dataset_metadata()
    metadata.extend([
        make_missing_distribution_item("Access URL", "distribution:1"),
        create_metadata_item(
            field="License",
            subject="distribution:1",
            value="MIT",
            evidence="The data is released under the CC BY 4.0 license.",
            evidence_location={"type": "line", "reference": "Line 9"},
            confidence="high",
            reason="First license statement.",
            status="present",
        ),
        create_metadata_item(
            field="License",
            subject="distribution:1",
            value="GPL-3.0",
            evidence="The data is released under the CC BY 4.0 license.",
            evidence_location={"type": "line", "reference": "Line 9"},
            confidence="high",
            reason="Conflicting license for validation test.",
            status="present",
        ),
    ])
    result = {"readme_file": "example_README.md", "metadata": metadata}
    errors = validate_result(result, SAMPLE_README)
    assert any(
        "Conflicting values for Distribution field License" in error
        for error in errors
    )


def test_normalizer_records_conflicting_distribution_license_and_keeps_valid_item():
    readme = (
        "# Dataset\n"
        "Download: https://example.org/data.csv\n"
        "License: MIT\n"
        "Alternative license: GPL-3.0\n"
    )
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Dataset",
                    "evidence": "# Dataset",
                    "evidence_location": "Line 1",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Title.",
                },
                {
                    "subject": "distribution:1",
                    "field": "Access URL",
                    "value": "https://example.org/data.csv",
                    "evidence": "Download: https://example.org/data.csv",
                    "evidence_location": "Line 2",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Access URL.",
                },
                {
                    "subject": "distribution:1",
                    "field": "License",
                    "value": "MIT",
                    "evidence": "License: MIT",
                    "evidence_location": "Line 3",
                    "confidence": "high",
                    "status": "present",
                    "reason": "License.",
                },
                {
                    "subject": "distribution:1",
                    "field": "License",
                    "value": "GPL-3.0",
                    "evidence": "Alternative license: GPL-3.0",
                    "evidence_location": "Line 4",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Conflicting license.",
                },
            ]
        },
        "example_README.md",
        readme,
    )
    licenses = [
        item for item in result["metadata"]
        if item["subject"] == "distribution:1"
        and item["field"] == "License"
        and item["status"] == "present"
    ]
    assert len(licenses) == 1
    assert len(result["rejected_items"]) == 1
    assert result["rejected_items"][0]["field"] == "License"


def test_no_dataset_returns_empty_metadata_without_placeholders():
    result = normalize_extraction_result(
        {"metadata": []},
        "software_README.md",
        "# Software Project\nA command-line tool.",
        dataset_identified=False,
    )
    assert result["metadata"] == []


def test_no_dataset_discards_llm_metadata():
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "dataset",
                    "field": "Title",
                    "value": "Software Project",
                    "evidence": "# Software Project",
                    "evidence_location": "Line 1",
                    "confidence": "high",
                    "status": "present",
                    "reason": "LLM proposed a title.",
                }
            ]
        },
        "software_README.md",
        "# Software Project",
        dataset_identified=False,
    )
    assert result["metadata"] == []


def test_distribution_subject_leading_zero_is_canonicalized():
    result = normalize_extraction_result(
        {
            "metadata": [
                {
                    "subject": "Distribution:01",
                    "field": "Access URL",
                    "value": "https://example.org/sample-data.csv",
                    "evidence": "It is available at https://example.org/sample-data.csv.",
                    "evidence_location": "Line 6",
                    "confidence": "high",
                    "status": "present",
                    "reason": "Explicit access URL.",
                }
            ]
        },
        "example_README.md",
        SAMPLE_README,
    )
    assert any(
        item["subject"] == "distribution:1"
        and item["field"] == "Access URL"
        for item in result["metadata"]
    )


def test_guided_schema_lists_property_uris_and_repeatability_rules():
    schema = build_guided_schema()
    for uri in (
        "dcterms:references",
        "dcterms:isReferencedBy",
        "dcterms:relation",
        "dcat:accessURL",
        "dcterms:license",
    ):
        assert uri in schema
    assert "Keyword, Landing Page, Related Resource, and Documentation" in schema
    assert "at most one unique License" in schema


NOTES_README = """# Dataset
A described dataset.

## Data
Get it at https://example.org/a.csv or https://mirror.example.org/a.csv.

## License
Released under the Creative Commons Attribution 4.0 International License.
"""


def normalize_one(**overrides):
    item = {
        "subject": "dataset",
        "field": "Description",
        "value": "A described dataset.",
        "evidence": "A described dataset.",
        "evidence_location": "Line 2",
        "confidence": "high",
        "status": "present",
        "reason": "Test item.",
    }
    item.update(overrides)
    return normalize_extraction_result({"metadata": [item]}, "README.md", NOTES_README)


def present_items(result):
    return [item for item in result["metadata"] if item["status"] == "present"]


def test_line_location_with_section_note_is_parsed():
    for text, reference in (
        ("line 43 (## Data)", "Lines 43"),
        ("line 90; Architecture", "Lines 90"),
        ("lines 105-107 under section Training", "Lines 105-107"),
        ("44-60 (Running the code)", "Lines 44-60"),
        ("lines 1-2, 4 (## Data)", "Lines 1-2, 4"),
    ):
        assert normalize_evidence_location(text) == {"type": "line", "reference": reference}


def test_numbered_section_title_is_not_a_line_reference():
    for text in ("2. Installation", "3 Results"):
        assert normalize_evidence_location(text) == {"type": "section", "reference": text}


def test_location_is_inferred_when_stated_location_is_wrong():
    for location in ("Line 7", "## Nope", "Dataset section (line 2)", "L2"):
        result = normalize_one(evidence_location=location)
        assert result["rejected_items"] == []
        assert present_items(result)[0]["evidence_location"] == {
            "type": "line", "reference": "Line 2",
        }


def test_evidence_missing_from_readme_is_still_rejected():
    result = normalize_one(evidence="Not in the README.")
    assert present_items(result) == []
    assert len(result["rejected_items"]) == 1


def test_multiple_access_urls_and_landing_pages_are_kept():
    evidence = "Get it at https://example.org/a.csv or https://mirror.example.org/a.csv."
    for subject, field in (("distribution:1", "Access URL"), ("dataset", "Landing Page")):
        result = normalize_extraction_result(
            {"metadata": [
                {"subject": subject, "field": field, "value": url, "evidence": evidence,
                 "evidence_location": "Line 5", "status": "present"}
                for url in ("https://example.org/a.csv", "https://mirror.example.org/a.csv")
            ]},
            "README.md",
            NOTES_README,
        )
        assert result["rejected_items"] == []
        assert len(present_items(result)) == 2


def test_license_must_be_named_in_evidence():
    license_line = "Released under the Creative Commons Attribution 4.0 International License."
    for value, evidence, accepted in (
        ("CC BY 4.0", license_line, True),
        ("CC-BY-4.0", license_line, True),
        ("Creative Commons Attribution 4.0 International License", license_line, True),
        ("CC BY-NC 4.0", license_line, False),
        ("GPL-3.0", license_line, False),
        ("MIT", "A described dataset.", False),
    ):
        result = normalize_one(subject="distribution:1", field="License",
                               value=value, evidence=evidence, evidence_location="unknown")
        assert bool(present_items(result)) is accepted, value


def test_mislabelled_class_or_uri_does_not_discard_item():
    result = normalize_one(resource_class="Dataset",
                           property_URI="http://purl.org/dc/terms/description")
    assert result["rejected_items"] == []
    item = present_items(result)[0]
    assert item["resource_class"] == "dcat:Dataset"
    assert item["property_URI"] == "dcterms:description"


def test_related_resource_uri_is_expanded_or_defaulted():
    for raw, expected in (
        ("http://purl.org/dc/terms/references", "dcterms:references"),
        ("dct:isReferencedBy", "dcterms:isReferencedBy"),
        ("schema:citation", "dcterms:relation"),
    ):
        result = normalize_one(field="Related Resource", property_URI=raw)
        assert present_items(result)[0]["property_URI"] == expected
