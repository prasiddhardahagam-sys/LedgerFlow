from __future__ import annotations

import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any


def normalize_quantity(value: Any) -> str:
    return str(Decimal(str(value)).normalize())


def normalize_money(value: Any) -> str | None:
    if value is None:
        return None
    return f"{Decimal(str(value)):.2f}"


def verify_static(root: Path, manifest: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    problems: list[str] = []
    cases = manifest.get("cases")
    if not isinstance(cases, list):
        return ["manifest.cases is missing or not a list"], {}

    if manifest.get("case_count") != len(cases):
        problems.append("manifest.case_count does not match number of cases")

    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    hash_to_cases: dict[str, list[str]] = {}
    case_map: dict[str, dict[str, Any]] = {}

    for case in cases:
        case_id = case.get("id", "<missing-id>")
        if case_id in seen_ids:
            problems.append(f"{case_id}: duplicate case id")
        seen_ids.add(case_id)
        case_map[case_id] = case

        relative_path = case.get("path")
        if not relative_path:
            problems.append(f"{case_id}: missing path")
            continue
        if relative_path in seen_paths:
            problems.append(f"{case_id}: duplicate path {relative_path}")
        seen_paths.add(relative_path)
        path = root / relative_path
        if not path.is_file():
            problems.append(f"{case_id}: file does not exist: {relative_path}")
            continue

        content = path.read_bytes()
        actual_sha = hashlib.sha256(content).hexdigest()
        if case.get("size_bytes") != len(content):
            problems.append(
                f"{case_id}: size_bytes {case.get('size_bytes')} != actual {len(content)}"
            )
        if case.get("sha256") != actual_sha:
            problems.append(f"{case_id}: sha256 does not match file")
        hash_to_cases.setdefault(actual_sha, []).append(case_id)

        if not relative_path.endswith(".pdf"):
            problems.append(f"{case_id}: output is not a .pdf file")

        expected = case.get("expected", {})
        if case.get("error_kind"):
            if expected.get("extraction") is not None:
                problems.append(f"{case_id}: error fixture must not have expected extraction")
            if case.get("error_kind") == "oversized_pdf" and len(content) <= 10 * 1024 * 1024:
                problems.append(f"{case_id}: oversized fixture is not larger than 10 MB")
            if case.get("error_kind") in {"not_pdf", "empty_pdf"} and content.lstrip().startswith(b"%PDF-"):
                problems.append(f"{case_id}: non-PDF fixture unexpectedly starts with a PDF header")
            continue

        if not content.lstrip().startswith(b"%PDF-"):
            problems.append(f"{case_id}: invoice file does not start with a PDF header")
        extraction = expected.get("extraction")
        if not isinstance(extraction, dict):
            problems.append(f"{case_id}: missing expected extraction")
            continue
        if expected.get("run_status") not in {"COMPLETED", "FAILED"}:
            problems.append(f"{case_id}: invalid expected run_status")
        if expected.get("run_status") == "COMPLETED" and expected.get("decision") not in {
            "APPROVED",
            "NEEDS_REVIEW",
            "REJECTED",
        }:
            problems.append(f"{case_id}: invalid expected decision")

        line_items = extraction.get("line_items", [])
        for index, item in enumerate(line_items, start=1):
            if not item.get("description"):
                problems.append(f"{case_id}: line item {index} missing description")
            for key in ("quantity", "unit_price", "total"):
                if item.get(key) is None:
                    problems.append(f"{case_id}: line item {index} missing {key}")

        if case.get("source_case_id"):
            source = case_map.get(case["source_case_id"])
            if source is None:
                problems.append(f"{case_id}: source case {case['source_case_id']} not found")
            else:
                source_path = root / source["path"]
                if source_path.is_file():
                    source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
                    if source_sha != actual_sha:
                        problems.append(f"{case_id}: exact-file copy differs from source")
                if expected.get("extraction") != source.get("expected", {}).get("extraction"):
                    problems.append(f"{case_id}: copied expected extraction differs from source")

    for _sha, ids in hash_to_cases.items():
        if len(ids) > 1:
            allowed = any(
                case_map.get(case_id, {}).get("expected", {}).get("source_case_id")
                for case_id in ids
            )
            if not allowed:
                problems.append(f"unexpected identical files: {', '.join(ids)}")

    for case_id, case in case_map.items():
        for dependency in case.get("expected", {}).get("depends_on", []):
            if dependency not in case_map:
                problems.append(f"{case_id}: unknown dependency {dependency}")

    counts = {
        pack: sum(1 for case in cases if case.get("pack") == pack)
        for pack in ("demo", "sequences", "regression", "errors")
    }
    if manifest.get("counts") != counts:
        problems.append(f"manifest.counts {manifest.get('counts')} != actual {counts}")

    return problems, case_map


def verify_extraction(
    root: Path,
    manifest: dict[str, Any],
) -> tuple[list[str], int]:
    cwd = str(Path.cwd())
    if cwd not in sys.path:
        sys.path.insert(0, cwd)
    from app.core.config import Settings
    from app.core.exceptions import AppError
    from app.services.extraction import extract_invoice
    from app.services.uploads import validate_pdf_upload

    settings = Settings(extraction_llm_provider="none")
    problems: list[str] = []
    checked = 0

    for case in manifest["cases"]:
        case_id = case["id"]
        path = root / case["path"]
        content = path.read_bytes()
        expected = case["expected"]
        checked += 1

        if case.get("error_kind"):
            if expected.get("upload_error"):
                try:
                    validate_pdf_upload(
                        filename=case["filename"],
                        content_type="application/pdf",
                        content=content,
                        settings=settings,
                    )
                    problems.append(
                        f"{case_id}: expected upload error {expected['upload_error']} but upload was accepted"
                    )
                except AppError as exc:
                    if exc.code != expected["upload_error"]:
                        problems.append(
                            f"{case_id}: upload error {exc.code} != expected {expected['upload_error']}"
                        )
            else:
                try:
                    extract_invoice(content, settings)
                    problems.append(
                        f"{case_id}: expected processing failure but extraction succeeded"
                    )
                except AppError as exc:
                    if exc.code != expected.get("error_code"):
                        problems.append(
                            f"{case_id}: processing error {exc.code} != expected {expected.get('error_code')}"
                        )
            continue

        try:
            invoice = extract_invoice(content, settings)
        except Exception as exc:
            problems.append(f"{case_id}: extraction raised {type(exc).__name__}: {exc}")
            continue

        actual = {
            "vendor_name": invoice.vendor_name.value,
            "vendor_tax_id": invoice.vendor_tax_id.value,
            "invoice_number": invoice.invoice_number.value,
            "invoice_date": (
                invoice.invoice_date.value.isoformat()
                if invoice.invoice_date.value is not None
                else None
            ),
            "due_date": invoice.due_date.value.isoformat() if invoice.due_date.value is not None else None,
            "po_number": invoice.po_number.value,
            "currency": invoice.currency.value,
            "subtotal": normalize_money(invoice.subtotal.value),
            "tax_amount": normalize_money(invoice.tax_amount.value),
            "total_amount": normalize_money(invoice.total_amount.value),
        }
        wanted = expected["extraction"]
        for key, value in actual.items():
            if value != wanted.get(key):
                problems.append(
                    f"{case_id}: {key} extracted {value!r} != expected {wanted.get(key)!r}"
                )

        actual_items = [
            {
                "description": item.description,
                "quantity": normalize_quantity(item.quantity),
                "unit_price": normalize_money(item.unit_price),
                "total": normalize_money(item.total),
            }
            for item in invoice.line_items
        ]
        wanted_items = [
            {
                "description": item["description"],
                "quantity": normalize_quantity(item["quantity"]),
                "unit_price": normalize_money(item["unit_price"]),
                "total": normalize_money(item["total"]),
            }
            for item in wanted.get("line_items", [])
        ]
        if actual_items != wanted_items:
            problems.append(
                f"{case_id}: line items {actual_items!r} != expected {wanted_items!r}"
            )

    return problems, checked


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the LedgerFlow invoice lab dataset.")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent / "sample_data" / "invoice_lab"),
    )
    parser.add_argument(
        "--extract",
        action="store_true",
        help="Also run extraction checks using the backend app (run inside the backend container).",
    )
    args = parser.parse_args()

    root = Path(args.root)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    problems, _ = verify_static(root, manifest)
    print(f"Static verification: {manifest.get('case_count', 0)} cases, {len(problems)} problem(s)")
    for problem in problems:
        print(f"  - {problem}")

    if args.extract:
        extraction_problems, checked = verify_extraction(root, manifest)
        print(
            f"Extraction verification: {checked} cases, {len(extraction_problems)} problem(s)"
        )
        for problem in extraction_problems:
            print(f"  - {problem}")
        problems.extend(extraction_problems)

    if problems:
        raise SystemExit(1)
    print("Dataset verification passed.")


if __name__ == "__main__":
    main()
