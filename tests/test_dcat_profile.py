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
        "reference": "## Dataset",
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
    assert any("Missing License for distribution:1" in error for error in errors)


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
