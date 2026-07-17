from __future__ import annotations

import json
from pathlib import Path


class GoldenDatasetError(ValueError):
    pass


def target_key(item):
    document_id = str((item or {}).get("document_id") or "").strip()
    chunk_index = (item or {}).get("chunk_index")

    if not document_id:
        return ""

    return f"{document_id}:{int(chunk_index)}" if chunk_index is not None else f"{document_id}:*"


def validate_dataset(dataset, source="dataset"):
    if not isinstance(dataset, dict):
        raise GoldenDatasetError(f"{source} must contain a JSON object.")

    cases = dataset.get("cases")
    if not isinstance(cases, list) or not cases:
        raise GoldenDatasetError(f"{source} must define at least one evaluation case.")

    seen_case_ids = set()
    for case in cases:
        if not isinstance(case, dict):
            raise GoldenDatasetError("Each evaluation case must be an object.")

        case_id = str(case.get("id") or "").strip()
        query = str(case.get("query") or case.get("question") or "").strip()
        answerable = bool(case.get("answerable", True))
        targets = case.get("relevant_chunks", case.get("expected_chunk_ids", []))

        if not case_id or not query:
            raise GoldenDatasetError("Each evaluation case needs non-empty id and query fields.")
        if case_id in seen_case_ids:
            raise GoldenDatasetError(f"Duplicate evaluation case id '{case_id}'.")
        if not isinstance(targets, list):
            raise GoldenDatasetError(f"Case '{case_id}' relevant_chunks must be a list.")
        if answerable and (not targets or not all(target_key(target) for target in targets)):
            raise GoldenDatasetError(f"Case '{case_id}' needs relevant_chunks with document_id and optional chunk_index.")
        if not answerable and targets:
            raise GoldenDatasetError(f"Negative case '{case_id}' must not define relevant_chunks.")

        case["query"] = query
        case["answerable"] = answerable
        case["relevant_chunks"] = targets

        seen_case_ids.add(case_id)

    documents = dataset.get("documents", [])
    if documents and not isinstance(documents, list):
        raise GoldenDatasetError("documents must be a list when provided.")

    return dataset


def load_golden_dataset(path):
    source = Path(path)
    try:
        dataset = json.loads(source.read_text(encoding="utf-8"))
    except OSError as error:
        raise GoldenDatasetError(f"Could not read dataset '{source}': {error}") from error
    except json.JSONDecodeError as error:
        raise GoldenDatasetError(f"Dataset '{source}' is not valid JSON: {error}") from error

    return validate_dataset(dataset, str(source))


def load_answers(path):
    if not path:
        return {}

    source = Path(path)
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except OSError as error:
        raise GoldenDatasetError(f"Could not read answer file '{source}': {error}") from error
    except json.JSONDecodeError as error:
        raise GoldenDatasetError(f"Answer file '{source}' is not valid JSON: {error}") from error

    if not isinstance(payload, dict):
        raise GoldenDatasetError("Answer file must be a JSON object mapping case id to answer text.")

    return {str(case_id): str(answer or "") for case_id, answer in payload.items()}
