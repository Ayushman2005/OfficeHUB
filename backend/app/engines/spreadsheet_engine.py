"""Spreadsheet & structured data processing: inspect, clean, filter, sort, stats, charts, merge, split, export."""

from __future__ import annotations

import io
import json
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd

from app.core.exceptions import CorruptedFileError, ValidationError
from app.engines.common import ProgressCb
from app.utils.file_security import validate_zip_archive

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean_json_val(v: Any) -> Any:
    if isinstance(v, float):
        return None if (math.isnan(v) or math.isinf(v)) else round(v, 4)
    if isinstance(v, pd.Timestamp):
        return v.isoformat()
    if hasattr(v, "item"):
        return _clean_json_val(v.item())
    if pd.isna(v):
        return None
    return v


def _sanitize_cell_str(v: Any) -> Any:
    if isinstance(v, str):
        cleaned = _XML_CTRL_RE.sub("", v)
        if cleaned.startswith(_FORMULA_PREFIXES):
            return f"'{cleaned}"
        return cleaned
    return v


def _prepare_export_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if isinstance(out[col].dtype, pd.DatetimeTZDtype):
            out[col] = out[col].dt.tz_localize(None)
        elif out[col].dtype == object or pd.api.types.is_string_dtype(out[col].dtype):
            out[col] = out[col].map(_sanitize_cell_str)
    out.columns = [_sanitize_cell_str(str(c)) for c in out.columns]
    return out


def load_dataframe(path: Path, sheet_name: str | int | None = 0) -> tuple[pd.DataFrame, list[str]]:
    """Read XLSX, XLS, CSV, or JSON safely into a DataFrame plus available sheet names."""
    ext = path.suffix.lower()
    try:
        if ext in (".xlsx", ".xls"):
            if ext == ".xlsx":
                validate_zip_archive(path)
            with pd.ExcelFile(path) as xl:
                sheets = [str(s) for s in xl.sheet_names]
                target = sheet_name if (isinstance(sheet_name, str) and sheet_name in sheets) else (sheets[0] if sheets else 0)
                df = pd.read_excel(xl, sheet_name=target)
                return df, sheets
        if ext == ".csv":
            return pd.read_csv(path), ["Sheet1"]
        if ext == ".json":
            raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw, dict):
                raw = [raw]
            elif not isinstance(raw, list):
                raise ValidationError("JSON dataset must be an array of objects or a JSON object.")
            return pd.json_normalize(raw), ["JSON"]
    except ValidationError:
        raise
    except Exception as exc:
        raise CorruptedFileError(f"Could not parse tabular data from '{path.name}': {exc}") from exc
    raise ValidationError(f"Unsupported data format '{ext}'.")


def inspect_spreadsheet(path: Path, sheet_name: str | None = None) -> dict[str, Any]:
    """Return sheet names, column profiles, preview rows, descriptive stats, and chartable columns."""
    df, sheets = load_dataframe(path, sheet_name=sheet_name)
    numeric_cols = [str(c) for c in df.select_dtypes(include="number").columns]
    stats: list[dict[str, Any]] = []
    for col in df.columns:
        s = df[col]
        entry: dict[str, Any] = {
            "column": str(col),
            "dtype": str(s.dtype),
            "non_null": int(s.notna().sum()),
            "nulls": int(s.isna().sum()),
            "unique": int(s.nunique(dropna=True)),
        }
        if str(col) in numeric_cols and s.notna().any():
            finite_s = s.replace([float("inf"), float("-inf")], float("nan")).dropna()
            if not finite_s.empty:
                std_val = _clean_json_val(float(finite_s.std())) if len(finite_s) > 1 else 0.0
                entry.update(
                    {
                        "mean": _clean_json_val(float(finite_s.mean())),
                        "median": _clean_json_val(float(finite_s.median())),
                        "std": 0.0 if std_val is None else std_val,
                        "min": _clean_json_val(float(finite_s.min())),
                        "max": _clean_json_val(float(finite_s.max())),
                    }
                )
            else:
                entry.update({"mean": None, "median": None, "std": None, "min": None, "max": None})
        stats.append(entry)

    preview_df = df.head(200).astype(object).fillna("")
    rows = preview_df.astype(str).to_dict(orient="records")
    raw_chart = df.head(50).fillna(0).to_dict(orient="records")
    chart_rows = [{str(k): _clean_json_val(v) for k, v in rec.items()} for rec in raw_chart]

    return {
        "sheets": sheets,
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": [str(c) for c in df.columns],
        "numeric_columns": numeric_cols,
        "stats": stats,
        "preview_rows": rows,
        "chart_rows": chart_rows,
    }


def _apply_dataframe_transforms(df: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    out = df.copy()
    if bool(params.get("remove_duplicates", False)):
        out = out.drop_duplicates()

    missing = str(params.get("missing_strategy", "none"))
    if missing == "drop_rows":
        out = out.dropna()
    elif missing == "fill_mean":
        for c in out.select_dtypes(include="number").columns:
            out[c] = out[c].fillna(out[c].mean())
    elif missing == "fill_median":
        for c in out.select_dtypes(include="number").columns:
            out[c] = out[c].fillna(out[c].median())
    elif missing == "fill_zero":
        out = out.fillna(0)
    elif missing == "fill_custom":
        out = out.fillna(params.get("fill_value", ""))

    f_col = str(params.get("filter_column", "")).strip()
    f_op = str(params.get("filter_op", "contains"))
    f_val = str(params.get("filter_value", "")).strip()
    if f_col and f_col in out.columns:
        if f_op == "not_empty":
            out = out[out[f_col].notna() & (out[f_col].astype(str).str.strip() != "")]
        elif f_val:
            if f_op == "equals":
                out = out[out[f_col].astype(str) == f_val]
            elif f_op == "contains":
                out = out[out[f_col].astype(str).str.contains(f_val, case=False, na=False)]
            elif f_op in ("gt", "lt"):
                num_series = pd.to_numeric(out[f_col], errors="coerce")
                try:
                    threshold = float(f_val)
                except ValueError as exc:
                    raise ValidationError("Numeric filter requires a valid numeric threshold.") from exc
                out = out[num_series > threshold] if f_op == "gt" else out[num_series < threshold]

    sort_col = str(params.get("sort_by", "")).strip()
    if sort_col and sort_col in out.columns:
        try:
            out = out.sort_values(by=sort_col, ascending=bool(params.get("sort_asc", True)), kind="mergesort")
        except TypeError as exc:
            raise ValidationError(f"Column '{sort_col}' contains incompatible types for sorting.") from exc

    return out


def transform_spreadsheet(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(30, "Loading and transforming tabular dataset")
    sheet = params.get("sheet_name")
    df, sheets = load_dataframe(inputs[0], sheet_name=str(sheet) if sheet else None)
    cleaned = _apply_dataframe_transforms(df, params)

    target = str(params.get("output_format", "xlsx")).lower()
    progress(75, f"Exporting dataset as {target.upper()}")
    if target == "csv":
        export_df = _prepare_export_df(cleaned)
        data = export_df.to_csv(index=False).encode("utf-8")
        filename, mime = f"{inputs[0].stem}_processed.csv", "text/csv"
    elif target == "json":
        data = cleaned.to_json(orient="records", indent=2, date_format="iso").encode("utf-8")
        filename, mime = f"{inputs[0].stem}_processed.json", "application/json"
    else:
        export_df = _prepare_export_df(cleaned)
        buf = io.BytesIO()
        export_df.to_excel(buf, index=False, engine="openpyxl")
        data = buf.getvalue()
        filename, mime = f"{inputs[0].stem}_processed.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return {
        "outputs": [{"data": data, "filename": filename, "mime_type": mime}],
        "metadata": {
            "sheets": sheets,
            "rows_before": int(len(df)),
            "rows_after": int(len(cleaned)),
            "columns": [str(c) for c in cleaned.columns],
            "preview_rows": cleaned.head(100).astype(object).fillna("").astype(str).to_dict(orient="records"),
        },
        "engine_used": "pandas+openpyxl",
    }


def merge_excel_files(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValidationError("Upload at least two XLSX or CSV files to merge.")
    mode = str(params.get("mode", "append"))  # append | sheets
    buf = io.BytesIO()

    if mode == "sheets":
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            used_names: set[str] = set()
            for idx, p in enumerate(inputs):
                progress(int(15 + (idx / len(inputs)) * 75), f"Adding sheet from {p.name}")
                df, _ = load_dataframe(p)
                base_name = re.sub(r"[\\/*?:\[\]]+", "_", p.stem)[:28].strip() or f"Sheet_{idx + 1}"
                name = base_name
                suffix = 2
                while name in used_names:
                    name = f"{base_name[:25]}_{suffix}"
                    suffix += 1
                used_names.add(name)
                _prepare_export_df(df).to_excel(writer, sheet_name=name, index=False)
        total_rows = 0
    else:
        frames: list[pd.DataFrame] = []
        for idx, p in enumerate(inputs):
            progress(int(15 + (idx / len(inputs)) * 75), f"Reading rows from {p.name}")
            df, _ = load_dataframe(p)
            frames.append(df)
        merged = pd.concat(frames, ignore_index=True)
        _prepare_export_df(merged).to_excel(buf, index=False, engine="openpyxl")
        total_rows = len(merged)

    return {
        "outputs": [
            {
                "data": buf.getvalue(),
                "filename": "merged_workbook.xlsx",
                "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }
        ],
        "metadata": {"files_merged": len(inputs), "mode": mode, "total_rows": total_rows},
        "engine_used": "pandas+openpyxl",
    }


def split_excel_sheets(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    target = str(params.get("output_format", "xlsx")).lower()
    if inputs[0].suffix.lower() == ".xlsx":
        validate_zip_archive(inputs[0])
    outputs: list[dict[str, Any]] = []
    sheet_names: list[str] = []
    try:
        with pd.ExcelFile(inputs[0]) as xl:
            sheet_names = [str(s) for s in xl.sheet_names]
            used_files: set[str] = set()
            for idx, sheet_name in enumerate(xl.sheet_names):
                progress(int(15 + (idx / max(1, len(xl.sheet_names))) * 80), f"Splitting sheet '{sheet_name}'")
                df = _prepare_export_df(pd.read_excel(xl, sheet_name=sheet_name))
                base_safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(sheet_name)) or f"sheet_{idx + 1}"
                safe_sheet = base_safe
                suffix = 2
                while safe_sheet in used_files:
                    safe_sheet = f"{base_safe}_{suffix}"
                    suffix += 1
                used_files.add(safe_sheet)
                if target == "csv":
                    outputs.append({"data": df.to_csv(index=False).encode("utf-8"), "filename": f"{safe_sheet}.csv", "mime_type": "text/csv"})
                else:
                    buf = io.BytesIO()
                    df.to_excel(buf, sheet_name=str(sheet_name)[:31], index=False, engine="openpyxl")
                    outputs.append(
                        {
                            "data": buf.getvalue(),
                            "filename": f"{safe_sheet}.xlsx",
                            "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        }
                    )
    except ValidationError:
        raise
    except Exception as exc:
        raise CorruptedFileError(f"Could not read sheets from workbook '{inputs[0].name}'.") from exc

    return {
        "outputs": outputs,
        "metadata": {"sheet_count": len(outputs), "sheets": sheet_names},
        "engine_used": "pandas+openpyxl",
    }
