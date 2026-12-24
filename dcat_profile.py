from __future__ import annotations

import re
from typing import Any

# Canonical field definitions shared with the Schema-Guided LLM.
DATASET_FIELDS: dict[str, dict[str, Any]] = {
    "Title": {"resource_class": "dcat:Dataset", "property_URI": "dcterms:title",
              "description": "The name/title of the dataset."},
    "Description": {"resource_class": "dcat:Dataset", "property_URI": "dcterms:description",
                    "description": "The dataset's content, purpose, or scope."},
    "Publisher": {"resource_class": "dcat:Dataset", "property_URI": "dcterms:publisher",
                  "description": "The entity responsible for making the dataset available."},
    "Keyword": {"resource_class": "dcat:Dataset", "property_URI": "dcat:keyword",
                "description": "An explicitly stated topic, keyword, or tag."},
    "Landing Page": {"resource_class": "dcat:Dataset", "property_URI": "dcat:landingPage",
                     "description": "A web page providing access to or information about the dataset."},
    "Related Resource": {
        "resource_class": "dcat:Dataset",
        "property_URI": ["dcterms:references", "dcterms:isReferencedBy", "dcterms:relation"],
        "default_property_URI": "dcterms:relation",
        "description": "A resource explicitly related to the dataset, such as a paper, software, or another dataset.",
    },
    "Documentation": {"resource_class": "dcat:Dataset", "property_URI": "foaf:page",
                      "description": "A documentation page, manual, or usage guide."},
}

DISTRIBUTION_FIELDS: dict[str, dict[str, Any]] = {
    "Access URL": {"resource_class": "dcat:Distribution", "property_URI": "dcat:accessURL",
                   "description": "A URL through which this specific distribution can be accessed."},
    "License": {"resource_class": "dcat:Distribution", "property_URI": "dcterms:license",
                "description": "The license applying to this specific distribution."},
}

CONFIDENCE_LEVELS = {"high", "medium", "low"}
STATUSES = {"present", "missing", "unclear", "not_applicable"}
LLM_STATUSES = {"present", "unclear", "not_applicable"}
EVIDENCE_LOCATION_TYPES = {"line", "section"}
REPEATABLE_DATASET_FIELDS = {"Keyword", "Related Resource", "Documentation"}
SUBJECT_DATASET = "dataset"
_SUBJECT_DISTRIBUTION_RE = re.compile(r"^distribution:(\d+)$", re.IGNORECASE)
_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_SETEXT_UNDERLINE_RE = re.compile(r"^\s*(=+|-+)\s*$")
_LINE_REFERENCE_RE = re.compile(r"Lines?\s+(\d+)(?:\s*[-–]\s*(\d+))?", re.IGNORECASE)


def is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def _get_field_definition(field: str) -> dict[str, Any]:
    if not isinstance(field, str) or not field.strip():
        raise ValueError("field must be a non-empty string.")
    if field in DATASET_FIELDS:
        return DATASET_FIELDS[field]
    if field in DISTRIBUTION_FIELDS:
        return DISTRIBUTION_FIELDS[field]
    raise ValueError(f"Unknown metadata field: {field}")


def _validate_subject(subject: Any, resource_class: str | None = None) -> str:
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("Every metadata item must have a non-empty subject.")
    subject = subject.strip()
    if subject == SUBJECT_DATASET:
        if resource_class == "dcat:Distribution":
            raise ValueError("Distribution fields must use subject='distribution:N'.")
        return subject
    match = _SUBJECT_DISTRIBUTION_RE.fullmatch(subject)
    if match and int(match.group(1)) >= 1:
        if resource_class == "dcat:Dataset":
            raise ValueError("Dataset fields must use subject='dataset'.")
        return subject
    raise ValueError("Invalid subject. Use 'dataset' or 'distribution:N' (e.g. 'distribution:1').")


def _select_property_uri(field: str, definition: dict[str, Any],
                         property_uri: str | None = None) -> str:
    allowed = definition["property_URI"]
    if isinstance(allowed, list):
        if property_uri is not None and property_uri not in allowed:
            raise ValueError(f"Invalid property_URI for {field}. Allowed values: {allowed}")
        return property_uri or definition["default_property_URI"]
    if property_uri is not None and property_uri != allowed:
        raise ValueError(f"Invalid property_URI for {field}: expected {allowed}.")
    return allowed


def create_metadata_item(
    field: str,
    value: Any = None,
    evidence: str | None = None,
    evidence_location: dict[str, str] | None = None,
    confidence: str = "low",
    reason: str = "",
    status: str = "missing",
    subject: str = SUBJECT_DATASET,
    property_uri: str | None = None,
) -> dict[str, Any]:
    """Create one standardized metadata item. Every item must have a subject."""
    definition = _get_field_definition(field)
    if status not in STATUSES:
        raise ValueError(f"Invalid status: {status}")
    if confidence not in CONFIDENCE_LEVELS:
        raise ValueError(f"Invalid confidence: {confidence}")
    if not isinstance(reason, str):
        raise ValueError("reason must be a string.")

    resource_class = definition["resource_class"]
    subject = _validate_subject(subject, resource_class)
    selected_uri = _select_property_uri(field, definition, property_uri)

    if status == "present":
        if is_empty_value(value):
            raise ValueError("A present item must have a non-empty value.")
        if not isinstance(evidence, str) or not evidence:
            raise ValueError("A present item must have evidence.")
        if not isinstance(evidence_location, dict):
            raise ValueError("A present item must have an evidence_location object.")
    elif status == "missing":
        value, evidence, evidence_location, confidence = None, None, None, "low"
    elif status == "unclear":
        value = None
        if not isinstance(evidence, str) or not evidence:
            raise ValueError("An unclear item must include evidence.")
        if not isinstance(evidence_location, dict):
            raise ValueError("An unclear item must include evidence_location.")
        confidence = "low"
    elif status == "not_applicable":
        value = None
        if not isinstance(evidence, str) or not evidence:
            raise ValueError("A not_applicable item must include explicit supporting evidence.")
        if not isinstance(evidence_location, dict):
            raise ValueError("A not_applicable item must include evidence_location.")

    return {
        "subject": subject,
        "field": field,
        "resource_class": resource_class,
        "property_URI": selected_uri,
        "value": value,
        "evidence": evidence,
        "evidence_location": evidence_location,
        "confidence": confidence,
        "reason": reason,
        "status": status,
    }


def normalize_evidence_location(raw_location: Any) -> dict[str, str] | None:
    """Parse locations such as 'lines 12-14, ## Installation' or '## Dataset'."""
    if isinstance(raw_location, dict):
        kind, ref = raw_location.get("type"), raw_location.get("reference")
        if kind in EVIDENCE_LOCATION_TYPES and isinstance(ref, str) and ref.strip():
            return {"type": kind, "reference": ref.strip()}
        return None
    if not isinstance(raw_location, str) or not raw_location.strip():
        return None
    text = raw_location.strip()
    if text.casefold() in {"unknown", "n/a", "none", "null"}:
        return None
    match = _LINE_REFERENCE_RE.search(text)
    if match:
        start, end = int(match.group(1)), int(match.group(2) or match.group(1))
        ref = f"Line {start}" if start == end else f"Lines {start}-{end}"
        return {"type": "line", "reference": ref}
    heading = _ATX_HEADING_RE.match(text)
    if heading:
        return {"type": "section", "reference": text}
    if not re.match(r"^line\s+\d+", text, re.IGNORECASE):
        return {"type": "section", "reference": text}
    return None


def _markdown_headings(readme_text: str) -> list[tuple[int, int, str]]:
    lines = readme_text.splitlines()
    headings: list[tuple[int, int, str]] = []
    in_fence, fence_char, fence_length = False, None, 0
    i = 0
    while i < len(lines):
        fence = re.match(r"^\s*(`{3,}|~{3,})", lines[i])
        if fence:
            marker = fence.group(1)
            if not in_fence:
                in_fence, fence_char, fence_length = True, marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_length:
                in_fence, fence_char, fence_length = False, None, 0
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        atx = _ATX_HEADING_RE.match(lines[i])
        if atx:
            headings.append((i, len(atx.group(1)), atx.group(2).strip()))
            i += 1
            continue
        if i + 1 < len(lines):
            underline = _SETEXT_UNDERLINE_RE.match(lines[i + 1])
            if lines[i].strip() and underline:
                level = 1 if underline.group(1).startswith("=") else 2
                headings.append((i, level, lines[i].strip()))
                i += 2
                continue
        i += 1
    return headings


def extract_section(readme_text: str, section_name: str) -> str | None:
    if not isinstance(readme_text, str):
        raise TypeError("readme_text must be a string.")
    if not isinstance(section_name, str) or not section_name.strip():
        raise ValueError("section_name must be a non-empty string.")
    requested = section_name.strip()
    match = _ATX_HEADING_RE.match(requested)
    if match:
        requested = match.group(2).strip()
    lines, headings = readme_text.splitlines(), _markdown_headings(readme_text)
    for index, level, title in headings:
        if title.casefold() != requested.casefold():
            continue
        end = len(lines)
        for next_index, next_level, _ in headings:
            if next_index > index and next_level <= level:
                end = next_index
                break
        return "\n".join(lines[index:end])
    return None


def _validate_evidence_location(evidence: str, location: dict[str, Any],
                                readme_text: str) -> list[str]:
    errors: list[str] = []
    kind, reference = location.get("type"), location.get("reference")
    if kind not in EVIDENCE_LOCATION_TYPES:
        return [f"Invalid evidence location type: {kind}"]
    if not isinstance(reference, str) or not reference.strip():
        return ["Evidence location reference must be a non-empty string."]
    if kind == "line":
        match = _LINE_REFERENCE_RE.fullmatch(reference.strip())
        if not match:
            return [f"Invalid line reference: {reference}"]
        start, end = int(match.group(1)), int(match.group(2) or match.group(1))
        lines = readme_text.splitlines()
        if start < 1 or end < start:
            return [f"Invalid line range: {reference}"]
        if end > len(lines):
            return [f"Line reference exceeds README length: {reference}"]
        if evidence not in "\n".join(lines[start - 1:end]):
            errors.append("Evidence does not appear in the specified line(s).")
    else:
        section = extract_section(readme_text, reference)
        if section is None:
            errors.append(f"Section not found in README: {reference}")
        elif evidence not in section:
            errors.append("Evidence does not appear in the specified section.")
    return errors


def validate_metadata_item(item: dict[str, Any], readme_text: str) -> list[str]:
    """Validate a normalized item, including its subject and README evidence."""
    if not isinstance(item, dict):
        return ["Metadata item must be a dictionary."]
    if not isinstance(readme_text, str):
        return ["readme_text must be a string."]
    required = {"subject", "field", "resource_class", "property_URI", "value",
                "evidence", "evidence_location", "confidence", "reason", "status"}
    missing = required - set(item)
    if missing:
        return [f"Missing required keys: {sorted(missing)}"]

    errors: list[str] = []
    try:
        definition = _get_field_definition(item["field"])
    except ValueError as exc:
        return [str(exc)]
    field = item["field"]
    expected_class = definition["resource_class"]
    if item["resource_class"] != expected_class:
        errors.append(f"Incorrect resource_class for {field}. Expected {expected_class}.")
    try:
        _validate_subject(item["subject"], expected_class)
    except ValueError as exc:
        errors.append(str(exc))

    status, confidence = item["status"], item["confidence"]
    if status not in STATUSES:
        return errors + [f"Invalid status: {status}"]
    if confidence not in CONFIDENCE_LEVELS:
        errors.append(f"Invalid confidence: {confidence}")

    allowed = definition["property_URI"]
    actual_uri = item["property_URI"]
    if isinstance(allowed, list):
        if actual_uri not in allowed:
            errors.append(f"Invalid property_URI for {field}. Allowed values: {allowed}")
    elif actual_uri != allowed:
        errors.append(f"Incorrect property_URI for {field}. Expected {allowed}.")

    value, evidence, location = item["value"], item["evidence"], item["evidence_location"]
    if status == "present":
        if is_empty_value(value):
            errors.append("A present item must have a non-empty value.")
        if not isinstance(evidence, str) or not evidence:
            errors.append("A present item must have evidence.")
        if not isinstance(location, dict):
            errors.append("A present item must have an evidence_location object.")
    elif status == "missing":
        if value is not None:
            errors.append("A missing item must have value = None.")
        if evidence is not None:
            errors.append("A missing item must have evidence = None.")
        if location is not None:
            errors.append("A missing item must have evidence_location = None.")
        if confidence != "low":
            errors.append("A missing item must have low confidence.")
    else:
        if value is not None:
            errors.append(f"A {status} item must have value = None.")
        if not isinstance(evidence, str) or not evidence:
            errors.append(f"A {status} item must include evidence.")
        if not isinstance(location, dict):
            errors.append(f"A {status} item must include evidence_location.")
        if status == "unclear" and confidence != "low":
            errors.append("An unclear item must have low confidence.")

    if not isinstance(item["reason"], str):
        errors.append("reason must be a string.")
    if evidence is not None:
        if not isinstance(evidence, str):
            errors.append("Evidence must be a string.")
        elif evidence not in readme_text:
            errors.append("Evidence is not an exact substring of the README.")
        elif isinstance(location, dict):
            errors.extend(_validate_evidence_location(evidence, location, readme_text))
    return errors


def build_guided_schema() -> str:
    """Generate the prompt schema from the canonical field definitions."""
    lines = [
        "Extract only evidence-backed metadata from the README.",
        "Return a flat JSON object with one top-level key: metadata.",
        "Each item must contain: subject, field, value, evidence, evidence_location, status, confidence, reason.",
        "subject must be 'dataset' or 'distribution:N' (e.g. 'distribution:1').",
        "Use the same distribution number for all fields belonging to the same distribution.",
        "Do not return status='missing'; the normalizer inserts omitted required fields.",
        "Use status='present' for explicit information, 'unclear' for mentioned but ambiguous information,",
        "and 'not_applicable' only when the README explicitly supports that conclusion.",
        "Copy evidence exactly from the README. Do not paraphrase, correct, or translate it.",
        "evidence_location should be a string such as 'Line 12', 'lines 12-14, ## Installation', or '## Dataset'.",
        "confidence must be high, medium, or low. Do not invent values, evidence, URLs, or licenses.",
        "",
        "Dataset fields:",
    ]
    for field, definition in DATASET_FIELDS.items():
        lines.append(f"- {field}: {definition['description']}")
    lines.append("")
    lines.append("Distribution fields (only when a Distribution is identified):")
    for field, definition in DISTRIBUTION_FIELDS.items():
        lines.append(f"- {field}: {definition['description']}")
    lines.extend([
        "",
        "Do not add a Distribution Title field.",
        "Do not create a Distribution merely because the README contains an arbitrary link.",
    ])
    return "\n".join(lines)


def _normalize_raw_item(raw_item: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw_item, dict):
        raise ValueError("Every raw metadata item must be a dictionary.")
    field = raw_item.get("field")
    definition = _get_field_definition(field)
    subject = _validate_subject(raw_item.get("subject"), definition["resource_class"])
    status = raw_item.get("status", "present")
    if status not in LLM_STATUSES:
        raise ValueError(f"LLM status must be one of {sorted(LLM_STATUSES)}; got {status!r}.")
    return create_metadata_item(
        field=field,
        value=raw_item.get("value"),
        evidence=raw_item.get("evidence"),
        evidence_location=normalize_evidence_location(raw_item.get("evidence_location")),
        confidence=raw_item.get("confidence", "medium"),
        reason=raw_item.get("reason", ""),
        status=status,
        subject=subject,
        property_uri=raw_item.get("property_URI"),
    )


def normalize_extraction_result(
    raw_result: dict[str, Any] | None,
    readme_file: str,
    source_text: str,
) -> dict[str, Any]:
    """Normalize raw LLM output, add omitted required fields, and validate it.

    A Distribution is identified by at least one valid LLM item whose subject
    is distribution:N. No Distribution items are created if no such subject
    occurs. For every identified Distribution, missing Access URL and License
    items are inserted automatically. Distribution Title is not required.
    """
    if raw_result is None:
        raise ValueError("raw_result is None; the LLM did not return valid JSON.")
    if not isinstance(raw_result, dict):
        raise TypeError("raw_result must be a dictionary.")
    if not isinstance(readme_file, str) or not readme_file.strip():
        raise ValueError("readme_file must be a non-empty string.")
    if not isinstance(source_text, str):
        raise TypeError("source_text must be a string.")
    raw_metadata = raw_result.get("metadata")
    if not isinstance(raw_metadata, list):
        raise ValueError("raw_result must contain a 'metadata' list.")

    items: list[dict[str, Any]] = []
    distribution_subjects: set[str] = set()
    seen: set[tuple[str, str, str, str]] = set()
    for raw_item in raw_metadata:
        item = _normalize_raw_item(raw_item)
        subject = item["subject"]
        if subject != SUBJECT_DATASET:
            distribution_subjects.add(subject)
        key = (subject, item["field"], str(item["value"]), str(item["evidence"]))
        if key not in seen:
            items.append(item)
            seen.add(key)

    # Fill all seven Dataset fields without guessing their values.
    for field in DATASET_FIELDS:
        if not any(x["subject"] == SUBJECT_DATASET and x["field"] == field for x in items):
            items.append(create_metadata_item(
                field=field, subject=SUBJECT_DATASET, status="missing",
                reason="No evidence-backed value for this field was returned by the extractor.",
            ))

    # Fill Access URL and License for each Distribution identified by subject.
    for subject in sorted(distribution_subjects,
                          key=lambda s: int(_SUBJECT_DISTRIBUTION_RE.fullmatch(s).group(1))):
        for field in DISTRIBUTION_FIELDS:
            if not any(x["subject"] == subject and x["field"] == field for x in items):
                items.append(create_metadata_item(
                    field=field, subject=subject, status="missing",
                    reason="No evidence-backed value for this Distribution field was returned by the extractor.",
                ))

    result = {"readme_file": readme_file.strip(), "metadata": items}
    errors = validate_result(result, source_text)
    if errors:
        raise ValueError("Normalized result failed validation:\n" +
                         "\n".join(f"- {error}" for error in errors))
    return result


def validate_result(
    result: dict[str, Any],
    readme_text: str,
    dataset_identified: bool = True,
    distribution_names: list[str] | None = None,
) -> list[str]:
    """Validate a full result. distribution_names is retained for compatibility.

    Every Dataset field must occur at least once. Keyword, Related Resource,
    and Documentation may repeat. Each distribution:N requires Access URL and
    License. Distribution Title is not required.
    """
    if not isinstance(result, dict):
        return ["The result must be a dictionary."]
    if not isinstance(readme_text, str):
        return ["readme_text must be a string."]
    errors: list[str] = []
    filename = result.get("readme_file")
    if not isinstance(filename, str) or not filename.strip():
        errors.append("readme_file must be a non-empty string.")
    metadata = result.get("metadata")
    if not isinstance(metadata, list):
        return errors + ["metadata must be a list."]
    if not isinstance(dataset_identified, bool):
        return errors + ["dataset_identified must be True or False."]
    if distribution_names is not None and not isinstance(distribution_names, list):
        return errors + ["distribution_names must be a list."]
    if not dataset_identified:
        if metadata:
            errors.append("Metadata must be empty when no Dataset is identified.")
        return errors

    distribution_subjects: set[str] = set()
    for index, item in enumerate(metadata):
        if not isinstance(item, dict):
            errors.append(f"Metadata item {index + 1} must be a dictionary.")
            continue
        subject, field = item.get("subject"), item.get("field")
        if isinstance(subject, str) and _SUBJECT_DISTRIBUTION_RE.fullmatch(subject):
            distribution_subjects.add(subject)
        for message in validate_metadata_item(item, readme_text):
            errors.append(f"Metadata item {index + 1} ({field}): {message}")

    for field in DATASET_FIELDS:
        count = sum(1 for x in metadata if isinstance(x, dict)
                    and x.get("subject") == SUBJECT_DATASET and x.get("field") == field)
        if count == 0:
            errors.append(f"Missing required Dataset field: {field}")
        elif count > 1 and field not in REPEATABLE_DATASET_FIELDS:
            errors.append(f"Dataset field appears more than once: {field}")

    for subject in distribution_subjects:
        for field in DISTRIBUTION_FIELDS:
            count = sum(1 for x in metadata if isinstance(x, dict)
                        and x.get("subject") == subject and x.get("field") == field)
            if count == 0:
                errors.append(f"Missing {field} for {subject}.")
    return errors

