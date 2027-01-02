from __future__ import annotations

import json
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
# DCAT-AP 3.0 allows several landing pages and access URLs, but only one
# publisher per Dataset and one licence per Distribution.
REPEATABLE_DATASET_FIELDS = {"Keyword", "Landing Page", "Related Resource", "Documentation"}
REPEATABLE_DISTRIBUTION_FIELDS = {"Access URL"}
SUBJECT_DATASET = "dataset"
_SUBJECT_DISTRIBUTION_RE = re.compile(r"^distribution:(\d+)$", re.IGNORECASE)
_ATX_HEADING_RE = re.compile(
    r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$"
)
_SETEXT_UNDERLINE_RE = re.compile(r"^\s*(=+|-+)\s*$")
_LINE_RANGE_RE = re.compile(
    r"(\d+)\s*(?:[-–]\s*(\d+))?"
)
# A section note may follow the numbers: "line 43 (## Data)", "90; Architecture".
_LINE_NOTE_RE = re.compile(
    r"(\d+(?:\s*[-–]\s*\d+)?)\s*[;(|:].*", re.DOTALL
)
_PREFIXED_LINE_NOTE_RE = re.compile(
    r"(\d+(?:\s*[-–]\s*\d+)?)(?:\s*[;(|:]|\s).*", re.DOTALL
)

# Spelled-out license names and their usual short forms.
_LICENSE_ALIASES = [
    (r"creative\s*commons", "cc"),
    (r"\battribution\b", "by"),
    (r"\bnon[\s-]?commercial\b", "nc"),
    (r"\bshare[\s-]?alike\b", "sa"),
    (r"\bno[\s-]?deriv(?:ative)?s?\b", "nd"),
    (r"\b(?:gnu\s+)?affero\s+general\s+public\b", "agpl"),
    (r"\b(?:gnu\s+)?lesser\s+general\s+public\b", "lgpl"),
    (r"\b(?:gnu\s+)?general\s+public\b", "gpl"),
    (r"(?<=gpl)v(?=\d)", ""),
]
_LICENSE_FILLER = {"the", "a", "an", "license", "licence", "licensed", "version", "v", "gnu", "international"}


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

        return f"distribution:{int(match.group(1))}"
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
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError("A present item must have evidence.")
        if not isinstance(evidence_location, dict):
            raise ValueError("A present item must have an evidence_location object.")
    elif status == "missing":
        value, evidence, evidence_location, confidence = None, None, None, "low"
    elif status == "unclear":
        value = None
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError("An unclear item must include evidence.")
        if not isinstance(evidence_location, dict):
            raise ValueError("An unclear item must include evidence_location.")
        confidence = "low"
    elif status == "not_applicable":
        value = None
        if not isinstance(evidence, str) or not evidence.strip():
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

def parse_line_ranges(text: str) -> list[tuple[int, int]]:
    """Parse line references such as 'Lines 1-2, 4', '9-11' or 'line 43 (## Data)'."""
    if not isinstance(text, str):
        return []

    candidate = text.strip()
    candidate, prefixed = re.subn(r"^lines?\s+", "", candidate, flags=re.IGNORECASE)
    note_re = _PREFIXED_LINE_NOTE_RE if prefixed else _LINE_NOTE_RE

    ranges: list[tuple[int, int]] = []
    for part in candidate.split(","):
        part = part.strip()
        match = _LINE_RANGE_RE.fullmatch(part)
        note = None if match else note_re.fullmatch(part)
        if note:
            match = _LINE_RANGE_RE.fullmatch(note.group(1))
        if not match:
            # A trailing section title may follow the line ranges.
            break

        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start:
            return []
        ranges.append((start, end))
        if note:
            break

    return ranges


def normalize_evidence_location(raw_location: Any) -> dict[str, str] | None:
    """Normalize line, Markdown, HTML, and section-style references."""
    if isinstance(raw_location, dict):
        kind = raw_location.get("type")
        reference = raw_location.get("reference")
        if kind in EVIDENCE_LOCATION_TYPES and isinstance(reference, str) and reference.strip():
            if kind == "line":
                ranges = parse_line_ranges(reference)
                if ranges:
                    return {
                        "type": "line",
                        "reference": "Lines " + ", ".join(
                            str(start) if start == end else f"{start}-{end}"
                            for start, end in ranges
                        ),
                    }
            else:
                return {"type": "section", "reference": reference.strip()}
        return None

    if not isinstance(raw_location, str) or not raw_location.strip():
        return None

    text = raw_location.strip()
    if text.casefold() in {"unknown", "n/a", "none", "null"}:
        return None

    # A complete Markdown heading is a section reference, not a line reference.
    heading = _ATX_HEADING_RE.fullmatch(text)
    if heading:
        return {"type": "section", "reference": heading.group(2).strip()}

    # HTML heading references, e.g. <h2>Installation</h2>.
    html_heading = re.fullmatch(
        r"<h[1-6]\b[^>]*>\s*(.*?)\s*</h[1-6]\s*>",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if html_heading:
        title = re.sub(r"<[^>]+>", "", html_heading.group(1)).strip()
        if title:
            return {"type": "section", "reference": title}

    ranges = parse_line_ranges(text)
    if ranges:
        reference = "Lines " + ", ".join(
            str(start) if start == end else f"{start}-{end}"
            for start, end in ranges
        )
        return {"type": "line", "reference": reference}

    # Other non-empty references are treated as section names.
    return {"type": "section", "reference": text}


def infer_evidence_location(
    evidence: Any,
    readme_text: str,
) -> dict[str, str] | None:
    """Infer line numbers by finding exact evidence in the README."""

    if not isinstance(evidence, str) or not evidence.strip():
        return None

    if not isinstance(readme_text, str):
        return None

    # Find the exact evidence in the README.
    position = readme_text.find(evidence)

    if position == -1:
        return None

    start_line = readme_text.count("\n", 0, position) + 1
    end_position = position + len(evidence) - 1
    end_line = readme_text.count("\n", 0, end_position) + 1

    reference = (
        f"Line {start_line}"
        if start_line == end_line
        else f"Lines {start_line}-{end_line}"
    )

    return {
        "type": "line",
        "reference": reference,
    }


def _markdown_headings(readme_text: str) -> list[tuple[int, int, str]]:
    """Find ATX, Setext, HTML, and reStructuredText-style headings."""
    lines = readme_text.splitlines()
    headings: list[tuple[int, int, str]] = []
    in_fence = False
    fence_char: str | None = None
    fence_length = 0

    rst_levels = {"=": 1, "-": 2, "~": 3, "^": 4, '"': 5, "'": 6,
                  "+": 6, "*": 6, "#": 6, "<": 6, ">": 6, "_": 6}

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)

        if fence:
            marker, rest = fence.group(1), fence.group(2)
            valid_opening = marker[0] == "~" or "`" not in rest
            if valid_opening:
                if not in_fence:
                    in_fence = True
                    fence_char = marker[0]
                    fence_length = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_length and not rest.strip():
                    in_fence = False
                    fence_char = None
                    fence_length = 0
                i += 1
                continue

        if in_fence:
            i += 1
            continue

        # HTML headings: <h1>Title</h1> through <h6>Title</h6>.
        html = re.match(r"^ {0,3}<h([1-6])\b[^>]*>(.*?)</h\1\s*>", line, re.IGNORECASE)
        if html:
            title = re.sub(r"<[^>]+>", "", html.group(2)).strip()
            if title:
                headings.append((i, int(html.group(1)), title))
            i += 1
            continue

        atx = _ATX_HEADING_RE.match(line)
        if atx:
            headings.append((i, len(atx.group(1)), atx.group(2).strip()))
            i += 1
            continue

        if i + 1 < len(lines) and line.strip():
            underline = lines[i + 1].strip()
            # Markdown Setext headings.
            if _SETEXT_UNDERLINE_RE.fullmatch(underline):
                level = 1 if underline.startswith("=") else 2
                headings.append((i, level, line.strip()))
                i += 2
                continue

            # reStructuredText headings use a repeated punctuation underline.
            if (
                len(underline) >= len(line.strip())
                and len(set(underline)) == 1
                and underline[0] in rst_levels
            ):
                headings.append((i, rst_levels[underline[0]], line.strip()))
                i += 2
                continue

        i += 1

    return headings


def _resolve_evidence_location(
    raw_location: Any,
    evidence: Any,
    source_text: str,
) -> dict[str, str] | None:
    """Use the stated location if it holds the evidence, else infer the lines."""
    location = normalize_evidence_location(raw_location)
    if not isinstance(evidence, str) or not evidence.strip():
        return location
    if location and not _validate_evidence_location(evidence, location, source_text):
        return location
    return infer_evidence_location(evidence, source_text) or location


def extract_section(readme_text: str, section_name: str) -> str | None:
    if not isinstance(readme_text, str):
        raise TypeError("readme_text must be a string.")

    if not isinstance(section_name, str) or not section_name.strip():
        raise ValueError("section_name must be a non-empty string.")

    requested = section_name.strip()

    match = _ATX_HEADING_RE.match(requested)
    if match:
        requested = match.group(2).strip()

    lines = readme_text.splitlines()
    headings = _markdown_headings(readme_text)

    matching_sections = []

    for position, (index, level, title) in enumerate(headings):

        # Check every heading with the requested title.
        if title.casefold() != requested.casefold():
            continue

        end = len(lines)

        # Find the end of the current section.
        for next_index, next_level, _ in headings[position + 1:]:
            if next_level <= level:
                end = next_index
                break

        matching_sections.append(
            "\n".join(lines[index:end])
        )

    # Return all matching sections instead of only the first one.
    if matching_sections:
        return "\n\n".join(matching_sections)

    return None


def _validate_evidence_location(
    evidence: str,
    location: dict[str, Any],
    readme_text: str,
) -> list[str]:
    errors: list[str] = []
    kind = location.get("type")
    reference = location.get("reference")

    if kind not in EVIDENCE_LOCATION_TYPES:
        return [f"Invalid evidence location type: {kind}"]
    if not isinstance(reference, str) or not reference.strip():
        return ["Evidence location reference must be a non-empty string."]

    if kind == "line":
        ranges = parse_line_ranges(reference)
        if not ranges:
            return [f"Invalid line reference: {reference}"]

        lines = readme_text.splitlines()
        for start, end in ranges:
            if end > len(lines):
                errors.append(f"Line reference exceeds README length: {start}-{end}")
                continue
            if evidence in "\n".join(lines[start - 1:end]):
                return errors

        if not errors:
            errors.append("Evidence does not appear in any specified line range.")
        return errors

    section = extract_section(readme_text, reference)
    if section is None:
        return [f"Section not found in README: {reference}"]
    if evidence not in section:
        return ["Evidence does not appear in the specified section."]
    return []


def _license_tokens(text: str) -> set[str]:
    """Split a license name into comparable tokens ('CC-BY-4.0' -> cc, by, 4)."""
    text = text.casefold()
    for pattern, short in _LICENSE_ALIASES:
        text = re.sub(pattern, f" {short} ", text)
    text = re.sub(r"(\d)\.0\b", r"\1", text)
    return set(re.findall(r"[^\W\d_]+|\d+", text)) - _LICENSE_FILLER


def _license_in_evidence(value: str, evidence: str) -> bool:
    if value.strip().casefold() in evidence.casefold():
        return True
    tokens = _license_tokens(value)
    return bool(tokens) and tokens <= _license_tokens(evidence)


def validate_metadata_item(item: dict[str, Any], readme_text: str) -> list[str]:
    """Validate a normalized item, including its subject and README evidence."""
    if not isinstance(item, dict):
        return ["Metadata item must be a dictionary."]
    if not isinstance(readme_text, str):
        return ["readme_text must be a string."]

    required = {
        "subject", "field", "resource_class", "property_URI", "value",
        "evidence", "evidence_location", "confidence", "reason", "status",
    }
    missing = required - set(item)
    if missing:
        return [f"Missing required keys: {sorted(missing)}"]

    errors: list[str] = []
    try:
        definition = _get_field_definition(item["field"])
    except (ValueError, TypeError) as exc:
        return [str(exc)]

    field = item["field"]
    expected_class = definition["resource_class"]
    if item["resource_class"] != expected_class:
        errors.append(f"Incorrect resource_class for {field}. Expected {expected_class}.")

    try:
        _validate_subject(item["subject"], expected_class)
    except ValueError as exc:
        errors.append(str(exc))

    status = item["status"]
    confidence = item["confidence"]
    if not isinstance(status, str) or status not in STATUSES:
        return errors + [f"Invalid status: {status}"]
    if not isinstance(confidence, str) or confidence not in CONFIDENCE_LEVELS:
        errors.append(f"Invalid confidence: {confidence}")

    allowed = definition["property_URI"]
    actual_uri = item["property_URI"]
    if isinstance(allowed, list):
        if actual_uri not in allowed:
            errors.append(f"Invalid property_URI for {field}. Allowed values: {allowed}")
    elif actual_uri != allowed:
        errors.append(f"Incorrect property_URI for {field}. Expected {allowed}.")

    value = item["value"]
    evidence = item["evidence"]
    location = item["evidence_location"]

    url_evidence_fields = {"Access URL", "Landing Page", "Documentation"}
    if status == "present":
        if is_empty_value(value):
            errors.append("A present item must have a non-empty value.")
        if not isinstance(evidence, str) or not evidence.strip():
            errors.append("A present item must have evidence.")
        if not isinstance(location, dict):
            errors.append("A present item must have an evidence_location object.")

        if field in url_evidence_fields and (
            not isinstance(value, str)
            or not value.strip()
            or not isinstance(evidence, str)
            or value.strip() not in evidence
        ):
            errors.append(
                f"The value of {field} must appear explicitly in the evidence."
            )
        if field == "License" and isinstance(evidence, str) and not (
            isinstance(value, str) and _license_in_evidence(value, evidence)
        ):
            errors.append("The License must be named in the evidence.")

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
        if not isinstance(evidence, str) or not evidence.strip():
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
    """Generate the guided extraction prompt from canonical DCAT-AP definitions."""
    lines = [
        "Extract only evidence-backed metadata from the README.",
        "Return a flat JSON object with one top-level key: metadata.",
        "Each item must contain: subject, field, resource_class, property_URI, value, evidence, evidence_location, status, confidence, reason.",
        "subject must be 'dataset' or 'distribution:N' (e.g. 'distribution:1').",
        "Use the same distribution number for all fields belonging to the same distribution.",
        "Do not return status='missing'; the normalizer inserts omitted required fields.",
        "Use status='present' for explicit information, 'unclear' for mentioned but ambiguous information,",
        "and 'not_applicable' only when the README explicitly supports that conclusion.",
        "Copy evidence exactly from the README. Do not paraphrase, correct, or translate it.",
        "evidence_location may use line numbers/ranges or a Markdown, HTML, or reStructuredText section heading.",
        "confidence must be high, medium, or low. Do not invent values, evidence, URLs, or licenses.",
        "For every item, use the resource_class and property_URI listed below.",
        "For a field with multiple allowed property_URI values, choose exactly one appropriate URI.",
        "Do not return duplicate items with the same subject, field, and value, even if cited in different locations.",
        "",
        "Dataset fields:",
    ]

    for field, definition in DATASET_FIELDS.items():
        allowed = definition["property_URI"]
        if isinstance(allowed, list):
            uri_text = ", ".join(allowed)
            lines.append(
                f"- {field} (resource_class: {definition['resource_class']}): "
                f"{definition['description']} Allowed property_URI values: {uri_text}. "
                f"Default: {definition['default_property_URI']}."
            )
        else:
            lines.append(
                f"- {field} (resource_class: {definition['resource_class']}): "
                f"{definition['description']} property_URI: {allowed}."
            )

    lines.extend([
        "",
        "Dataset repetition rules:",
        "Keyword, Landing Page, Related Resource, and Documentation may have multiple distinct values.",
        "Title, Description, and Publisher must have at most one unique value.",
        "If the same value is supported by multiple locations, return it only once.",
        "For non-repeatable fields, do not return multiple different values.",
        "",
        "Distribution fields:",
    ])

    for field, definition in DISTRIBUTION_FIELDS.items():
        lines.append(
            f"- {field} (resource_class: {definition['resource_class']}): "
            f"{definition['description']} property_URI: {definition['property_URI']}."
        )

    lines.extend([
        "",
        "Distribution repetition rules:",
        "For each Distribution, return at most one unique License.",
        "A Distribution may have multiple Access URLs only if they give access to the same Distribution.",
        "Different Distributions may have different Access URLs and licenses.",
        "Do not add a Distribution Title field.",
        "Do not create a Distribution merely because the README contains an arbitrary link.",
    ])
    return "\n".join(lines)


def _normalize_property_uri(raw_uri: Any, definition: dict[str, Any]) -> str | None:
    """Return the model's URI where it has a choice, else None for the canonical one.

    The field name determines resource_class and, for most fields, property_URI,
    so a different spelling of them must not discard an otherwise valid item.
    """
    allowed = definition["property_URI"]
    if not isinstance(allowed, list) or not isinstance(raw_uri, str):
        return None
    uri = re.sub(r"^(?:https?://purl\.org/dc/terms/|dct:)", "dcterms:", raw_uri.strip())
    return uri if uri in allowed else None


def _normalize_raw_item(
    raw_item: dict[str, Any],
    source_text: str,
) -> dict[str, Any]:
    if not isinstance(raw_item, dict):
        raise ValueError("Every raw metadata item must be a dictionary.")
    field = raw_item.get("field")
    definition = _get_field_definition(field)
    subject = _validate_subject(raw_item.get("subject"), definition["resource_class"])
    # Normalize and validate status.
    raw_status = raw_item.get("status", "present")

    if not isinstance(raw_status, str):
        raise ValueError("LLM status must be a string.")

    status = raw_status.strip().casefold()

    if status not in LLM_STATUSES:
        raise ValueError(
            f"LLM status must be one of {sorted(LLM_STATUSES)}; "
            f"got {raw_status!r}."
        )

    # Normalize and validate confidence.
    raw_confidence = raw_item.get("confidence", "medium")

    if not isinstance(raw_confidence, str):
        raise ValueError("LLM confidence must be a string.")

    confidence = raw_confidence.strip().casefold()

    if confidence not in CONFIDENCE_LEVELS:
        raise ValueError(
            f"LLM confidence must be one of {sorted(CONFIDENCE_LEVELS)}; "
            f"got {raw_confidence!r}."
        )
    return create_metadata_item(
        field=field,
        value=raw_item.get("value"),
        evidence=raw_item.get("evidence"),
        evidence_location=_resolve_evidence_location(
            raw_item.get("evidence_location"),
            raw_item.get("evidence"),
            source_text,
        ),
        confidence=confidence,
        reason=raw_item.get("reason", ""),
        status=status,
        subject=subject,
        property_uri=_normalize_property_uri(raw_item.get("property_URI"), definition),
    )


def normalize_extraction_result(
    raw_result: dict[str, Any] | None,
    readme_file: str,
    source_text: str,
    dataset_identified: bool = True,
) -> dict[str, Any]:
    """Normalize LLM output, retain valid items, and record rejected items."""
    if raw_result is None:
        raise ValueError("raw_result is None; the LLM did not return valid JSON.")
    if not isinstance(raw_result, dict):
        raise TypeError("raw_result must be a dictionary.")
    if not isinstance(readme_file, str) or not readme_file.strip():
        raise ValueError("readme_file must be a non-empty string.")
    if not isinstance(source_text, str):
        raise TypeError("source_text must be a string.")
    if not isinstance(dataset_identified, bool):
        raise TypeError("dataset_identified must be a boolean.")

    raw_metadata = raw_result.get("metadata")
    if not isinstance(raw_metadata, list):
        raise ValueError("raw_result must contain a 'metadata' list.")

    if not dataset_identified:
        result = {"readme_file": readme_file.strip(), "metadata": []}
        errors = validate_result(result, source_text, dataset_identified=False)
        if errors:
            raise ValueError(
                "Normalized result failed validation:\n"
                + "\n".join(f"- {error}" for error in errors)
            )
        return result

    items: list[dict[str, Any]] = []
    distribution_subjects: set[str] = set()
    rejected_items: list[dict[str, Any]] = []

    for index, raw_item in enumerate(raw_metadata):
        try:
            item = _normalize_raw_item(raw_item, source_text)
        except (ValueError, TypeError, KeyError) as exc:
            rejected_items.append({
                "index": index,
                "field": raw_item.get("field") if isinstance(raw_item, dict) else None,
                "reason": str(exc),
            })
            continue

        item_errors = validate_metadata_item(item, source_text)
        if item_errors:
            rejected_items.append({
                "index": index,
                "field": item.get("field"),
                "subject": item.get("subject"),
                "reason": item_errors,
            })
            continue

        subject = item["subject"]
        field = item["field"]
        raw_value = item["value"]
        value_key = (
            json.dumps(raw_value, sort_keys=True, ensure_ascii=False)
            if not isinstance(raw_value, str)
            else raw_value.strip().casefold()
        )

        # Merge identical field/value pairs even when evidence differs.
        duplicate = any(
            existing["subject"] == subject
            and existing["field"] == field
            and (
                json.dumps(existing["value"], sort_keys=True, ensure_ascii=False)
                if not isinstance(existing["value"], str)
                else existing["value"].strip().casefold()
            ) == value_key
            for existing in items
            if existing["status"] == "present" and item["status"] == "present"
        )
        if duplicate:
            continue

        # Non-repeatable fields may not contain conflicting present values.
        repeatable = field in REPEATABLE_DATASET_FIELDS | REPEATABLE_DISTRIBUTION_FIELDS
        if not repeatable and item["status"] == "present":
            conflict = any(
                existing["subject"] == subject
                and existing["field"] == field
                and existing["status"] == "present"
                for existing in items
            )
            if conflict:
                rejected_items.append({
                    "index": index,
                    "field": field,
                    "subject": subject,
                    "reason": [
                        f"Conflicting value for non-repeatable field: {field}."
                    ],
                })
                continue

        items.append(item)
        if subject != SUBJECT_DATASET:
            distribution_subjects.add(subject)

    # Add one placeholder for each required Dataset field not returned.
    for field in DATASET_FIELDS:
        if not any(
            x["subject"] == SUBJECT_DATASET and x["field"] == field
            for x in items
        ):
            items.append(create_metadata_item(
                field=field,
                subject=SUBJECT_DATASET,
                status="missing",
                reason="No evidence-backed value for this field was returned by the extractor.",
            ))

    # Add missing Distribution fields only for identified Distributions.
    for subject in sorted(
        distribution_subjects,
        key=lambda value: int(_SUBJECT_DISTRIBUTION_RE.fullmatch(value).group(1)),
    ):
        for field in DISTRIBUTION_FIELDS:
            if not any(
                x["subject"] == subject and x["field"] == field
                for x in items
            ):
                items.append(create_metadata_item(
                    field=field,
                    subject=subject,
                    status="missing",
                    reason="No evidence-backed value for this Distribution field was returned by the extractor.",
                ))

    result = {
        "readme_file": readme_file.strip(),
        "metadata": items,
        "rejected_items": rejected_items,
    }
    errors = validate_result(result, source_text, dataset_identified=dataset_identified)
    if errors:
        raise ValueError(
            "Normalized result failed validation:\n"
            + "\n".join(f"- {error}" for error in errors)
        )
    return result


def validate_result(
    result: dict[str, Any],
    readme_text: str,
    dataset_identified: bool = True,
    distribution_names: list[str] | None = None,
) -> list[str]:
    """Validate a complete normalized result and detect conflicting values."""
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

        subject = item.get("subject")
        field = item.get("field")
        if isinstance(subject, str):
            try:
                canonical_subject = _validate_subject(subject)
            except ValueError:
                canonical_subject = None
            if canonical_subject and canonical_subject != SUBJECT_DATASET:
                distribution_subjects.add(canonical_subject)

        for message in validate_metadata_item(item, readme_text):
            errors.append(f"Metadata item {index + 1} ({field}): {message}")

    # Dataset required fields and non-repeatable value conflicts.
    for field in DATASET_FIELDS:
        matching = [
            item for item in metadata
            if isinstance(item, dict)
            and item.get("subject") == SUBJECT_DATASET
            and item.get("field") == field
        ]
        if not matching:
            errors.append(f"Missing required Dataset field: {field}")
            continue

        if field not in REPEATABLE_DATASET_FIELDS:
            values = {
                str(item.get("value")).strip().casefold()
                for item in matching
                if item.get("status") == "present"
                and isinstance(item.get("value"), str)
                and item["value"].strip()
            }
            if len(values) > 1:
                errors.append(
                    f"Conflicting values for non-repeatable Dataset field: {field}."
                )

    # Each Distribution is checked independently, for every required field.
    for subject in distribution_subjects:
        for field in DISTRIBUTION_FIELDS:
            matching = [
                item for item in metadata
                if isinstance(item, dict)
                and isinstance(item.get("subject"), str)
                and _SUBJECT_DISTRIBUTION_RE.fullmatch(item["subject"])
                and _validate_subject(item["subject"]) == subject
                and item.get("field") == field
            ]

            if not matching:
                errors.append(
                    f"Missing required Distribution field: {field} for {subject}."
                )
                continue

            present_values = {
                str(item["value"]).strip().casefold()
                for item in matching
                if item.get("status") == "present"
                and isinstance(item.get("value"), str)
                and item["value"].strip()
            }
            if field not in REPEATABLE_DISTRIBUTION_FIELDS and len(present_values) > 1:
                errors.append(
                    f"Conflicting values for Distribution field {field} "
                    f"in {subject}: {sorted(present_values)}."
                )

    return errors
