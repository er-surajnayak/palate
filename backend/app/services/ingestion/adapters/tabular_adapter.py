"""Deterministic CSV and Excel (.xlsx) ingestion adapter with column detection and mapping preview."""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import io
from pathlib import Path
import re

import openpyxl

from backend.app.schemas.extraction import PageExtractionResult, PageExtractionSummary
from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AmbiguityFlag,
    AmbiguityType,
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    MenuSubcategory,
    PriceVariant,
    SourceReference,
)
from backend.app.schemas.updates import ColumnMappingPreview
from backend.app.services.ingestion.adapters.base import (
    AdapterResult,
    FileSecurityError,
    sanitize_filename,
    validate_file_basics,
)

_FIELD_ALIASES: dict[str, set[str]] = {
    "item_id": {"item_id", "id", "sku", "item_code", "code"},
    "item_name": {"item_name", "item", "dish", "dish_name", "name", "menu_item", "product", "title"},
    "category": {"category", "section", "menu_category", "group", "course"},
    "subcategory": {"subcategory", "sub_category", "sub_section", "subgroup"},
    "price": {
        "price",
        "base_price",
        "rate",
        "cost",
        "amount",
        "mrp",
        "inr",
        "rs",
        "price_inr",
        "price_rs",
        "price_usd",
        "unit_price",
        "item_price",
        "selling_price",
        "menu_price",
        "mrp_inr",
        "cost_inr",
        "rate_inr",
    },
    "dietary_type": {"dietary_type", "dietary", "diet", "veg_nonveg", "veg", "food_type"},
    "variants": {"variants", "variant", "portion", "portions", "size", "sizes", "price_variants"},
    "addons": {"addons", "add_ons", "extras", "toppings", "surcharges"},
    "description": {"description", "desc", "details", "notes"},
    "availability": {"availability", "available", "status", "in_stock"},
}


def _norm_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", header.strip().lower()).strip("_")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_") or "item"


def _parse_decimal(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", str(raw).strip())
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
        if val < Decimal("0"):
            return None
        return val
    except InvalidOperation:
        return None


def _parse_dietary(raw: str | None) -> DietaryType:
    if not raw:
        return DietaryType.UNKNOWN
    norm = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if norm in {"veg", "vegetarian", "v"}:
        return DietaryType.VEG
    if norm in {"non_veg", "nonveg", "non_vegetarian", "nv"}:
        return DietaryType.NON_VEG
    if norm in {"egg", "eggetarian"}:
        return DietaryType.EGG
    if norm in {"vegan"}:
        return DietaryType.VEGAN
    if norm in {"jain"}:
        return DietaryType.JAIN
    return DietaryType.UNKNOWN


def _parse_availability(raw: str | None) -> AvailabilityStatus:
    if not raw:
        return AvailabilityStatus.UNKNOWN
    norm = raw.strip().lower()
    if norm in {"available", "yes", "true", "1", "in stock", "active"}:
        return AvailabilityStatus.AVAILABLE
    if norm in {"unavailable", "no", "false", "0", "out of stock", "sold out"}:
        return AvailabilityStatus.UNAVAILABLE
    if norm in {"seasonal"}:
        return AvailabilityStatus.SEASONAL
    return AvailabilityStatus.UNKNOWN


def _detect_columns(
    headers: list[str],
    rows: list[dict[str, str]],
    filename: str,
    explicit_mapping: dict[str, str] | None = None,
) -> tuple[dict[str, str], ColumnMappingPreview]:
    suggested: dict[str, str] = {}
    ambiguous: dict[str, list[str]] = {}
    mapped_headers: set[str] = set()

    if explicit_mapping:
        for field, col in explicit_mapping.items():
            if col in headers:
                suggested[field] = col
                mapped_headers.add(col)

    for field, aliases in _FIELD_ALIASES.items():
        if field in suggested:
            continue
        candidates = [h for h in headers if _norm_header(h) in aliases]
        if not candidates and field == "price":
            candidates = [
                h
                for h in headers
                if re.fullmatch(r"(?:base_)?price_(?:in_)?[a-z]{2,4}", _norm_header(h))
            ]
        if len(candidates) == 1:
            suggested[field] = candidates[0]
            mapped_headers.add(candidates[0])
        elif len(candidates) > 1:
            ambiguous[field] = candidates

    unmapped = [h for h in headers if h not in mapped_headers]
    requires_confirmation = ("item_name" not in suggested) or bool(ambiguous)

    preview = ColumnMappingPreview(
        filename=filename,
        headers=headers,
        suggested_mapping=suggested,
        ambiguous_fields=ambiguous,
        unmapped_columns=unmapped,
        sample_rows=rows[:3],
        requires_confirmation=requires_confirmation,
    )
    return suggested, preview


class TabularMenuAdapter:
    """Deterministic adapter for CSV and Excel (.xlsx) menu spreadsheets."""

    def __init__(self, max_file_size_mb: int = 20, max_rows: int = 5000) -> None:
        self.max_file_size_mb = max_file_size_mb
        self.max_rows = max_rows

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in {".csv", ".xlsx"}

    def _read_csv_rows(self, path: Path) -> tuple[list[str], list[dict[str, str]]]:
        raw_bytes = path.read_bytes()
        text: str | None = None
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise FileSecurityError(f"Unable to decode CSV file '{path.name}'.")

        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel

        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
        if not reader.fieldnames:
            raise FileSecurityError(f"CSV file '{path.name}' has no header row.")

        headers = [str(h).strip() for h in reader.fieldnames if h is not None]
        rows: list[dict[str, str]] = []
        for idx, row in enumerate(reader, start=1):
            if idx > self.max_rows:
                raise FileSecurityError(
                    f"Spreadsheet '{path.name}' exceeds maximum row limit of {self.max_rows}."
                )
            cleaned = {str(k).strip(): (str(v).strip() if v is not None else "") for k, v in row.items() if k is not None}
            if any(cleaned.values()):
                rows.append(cleaned)
        return headers, rows

    def _read_xlsx_rows(self, path: Path) -> tuple[list[str], list[dict[str, str]]]:
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as exc:
            raise FileSecurityError(f"Corrupt or unreadable Excel file '{path.name}': {exc}") from exc

        try:
            ws = wb.active
            if ws is None:
                raise FileSecurityError(f"Excel file '{path.name}' has no active worksheet.")

            row_iter = ws.iter_rows(values_only=True)
            try:
                header_row = next(row_iter)
            except StopIteration:
                raise FileSecurityError(f"Excel file '{path.name}' is empty.")

            headers = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(header_row)]
            rows: list[dict[str, str]] = []
            for idx, raw_row in enumerate(row_iter, start=1):
                if idx > self.max_rows:
                    raise FileSecurityError(
                        f"Spreadsheet '{path.name}' exceeds maximum row limit of {self.max_rows}."
                    )
                row_dict = {
                    headers[i]: (str(raw_row[i]).strip() if i < len(raw_row) and raw_row[i] is not None else "")
                    for i in range(len(headers))
                }
                if any(row_dict.values()):
                    rows.append(row_dict)
            return headers, rows
        finally:
            wb.close()

    def ingest(
        self,
        path: Path,
        start_page: int = 1,
        column_mapping: dict[str, str] | None = None,
    ) -> AdapterResult:
        validate_file_basics(path, max_size_mb=self.max_file_size_mb)
        safe_name = sanitize_filename(path.name)
        ext = path.suffix.lower()

        if ext == ".csv":
            headers, rows = self._read_csv_rows(path)
        elif ext == ".xlsx":
            headers, rows = self._read_xlsx_rows(path)
        else:
            raise FileSecurityError(f"Unsupported tabular format '{ext}'.")

        mapping, preview = _detect_columns(headers, rows, safe_name, explicit_mapping=column_mapping)
        out = AdapterResult()
        if preview.requires_confirmation:
            out.mapping_previews.append(preview)
            out.warnings.append(
                f"Ambiguous or missing column mapping for '{safe_name}'; confirmation recommended."
            )
            if "item_name" not in mapping:
                out.failed_pages.append(start_page)
                out.page_summaries.append(
                    PageExtractionSummary(
                        page_number=start_page,
                        image_filename=safe_name,
                        status="failed",
                        error_message="Could not determine item_name column without user mapping.",
                    )
                )
                return out

        categories: dict[str, MenuCategory] = {}
        ambiguities: list[AmbiguityFlag] = []

        for row_idx, row in enumerate(rows, start=1):
            name = row.get(mapping["item_name"], "").strip()
            if not name:
                continue

            cat_name = row.get(mapping.get("category", ""), "").strip() or "Uncategorised"
            sub_name = row.get(mapping.get("subcategory", ""), "").strip()
            raw_price = row.get(mapping.get("price", ""), "").strip() if "price" in mapping else ""
            base_price = _parse_decimal(raw_price) if raw_price else None

            item_id = (
                row.get(mapping["item_id"], "").strip()
                if "item_id" in mapping and row.get(mapping["item_id"], "").strip()
                else f"{_slug(cat_name)}_{_slug(name)}_{row_idx}"
            )
            src = SourceReference(image_filename=safe_name, page_number=start_page, raw_text_snippet=f"row {row_idx}")

            price_variants: list[PriceVariant] = []
            if "variants" in mapping and row.get(mapping["variants"], "").strip():
                raw_vars = row[mapping["variants"]].strip()
                for v_idx, part in enumerate(re.split(r"[|;]", raw_vars), start=1):
                    if ":" in part:
                        label, p_str = part.split(":", 1)
                        v_price = _parse_decimal(p_str)
                        if v_price is not None:
                            price_variants.append(
                                PriceVariant(
                                    variant_id=f"{item_id}_v{v_idx}",
                                    label=label.strip(),
                                    price=v_price,
                                )
                            )

            addon_groups: list[AddOnGroup] = []
            if "addons" in mapping and row.get(mapping["addons"], "").strip():
                raw_addons = row[mapping["addons"]].strip()
                options: list[AddOnOption] = []
                for a_idx, part in enumerate(re.split(r"[|;]", raw_addons), start=1):
                    if ":" in part:
                        a_name, a_price = part.split(":", 1)
                        delta = _parse_decimal(a_price)
                        options.append(
                            AddOnOption(
                                addon_id=f"{item_id}_a{a_idx}",
                                original_name=a_name.strip(),
                                normalised_name=a_name.strip(),
                                price_delta=delta,
                            )
                        )
                if options:
                    addon_groups.append(
                        AddOnGroup(group_id=f"{item_id}_addons", name="Add-ons", options=options)
                    )

            if raw_price and base_price is None and not price_variants:
                ambiguities.append(
                    AmbiguityFlag(
                        flag_id=f"tabular_bad_price_{item_id}",
                        item_id=item_id,
                        field_path="base_price",
                        issue_type=AmbiguityType.AMBIGUOUS_PRICE,
                        description=f"Unparseable price '{raw_price}' on row {row_idx} of '{safe_name}'.",
                        source=src,
                    )
                )

            item = MenuItem(
                item_id=item_id,
                original_name=name,
                normalised_name=name,
                description=row.get(mapping.get("description", ""), "").strip() or None,
                base_price=base_price,
                price_variants=price_variants,
                dietary_type=_parse_dietary(row.get(mapping.get("dietary_type", ""), "")),
                addon_groups=addon_groups,
                availability=_parse_availability(row.get(mapping.get("availability", ""), "")),
                source=src,
            )

            cat_key = _slug(cat_name)
            if cat_key not in categories:
                categories[cat_key] = MenuCategory(
                    category_id=f"cat_{cat_key}",
                    original_name=cat_name,
                    normalised_name=cat_name,
                    display_order=len(categories),
                    source=src,
                )

            target_cat = categories[cat_key]
            if sub_name:
                sub_key = f"{cat_key}_{_slug(sub_name)}"
                sub_obj = next((s for s in target_cat.subcategories if s.subcategory_id == sub_key), None)
                if sub_obj is None:
                    sub_obj = MenuSubcategory(
                        subcategory_id=sub_key,
                        original_name=sub_name,
                        normalised_name=sub_name,
                        display_order=len(target_cat.subcategories),
                        source=src,
                    )
                    target_cat.subcategories.append(sub_obj)
                sub_obj.items.append(item)
            else:
                target_cat.items.append(item)

        page_result = PageExtractionResult(
            page_number=start_page,
            image_filename=safe_name,
            categories=list(categories.values()),
            ambiguities=ambiguities,
        )
        item_count = sum(
            len(c.items) + sum(len(s.items) for s in c.subcategories)
            for c in page_result.categories
        )
        out.pages.append(page_result)
        out.page_summaries.append(
            PageExtractionSummary(
                page_number=start_page,
                image_filename=safe_name,
                status="success",
                cache_hit=False,
                attempts=1,
                categories_extracted=len(page_result.categories),
                subcategories_extracted=sum(len(c.subcategories) for c in page_result.categories),
                items_extracted=item_count,
                ambiguities_flagged=len(ambiguities),
            )
        )
        return out
