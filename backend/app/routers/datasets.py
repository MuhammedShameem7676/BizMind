from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.ai.semantic_llm import interpret_sheet_with_llm
from app.config import get_settings
from app.database import get_db
from app.engine.cleaning import clean_sheet_dataframe
from app.engine.ingestion import (
    load_processed_df,
    profile_dataframe,
    read_uploaded_sheets,
    save_processed_copy,
    save_raw_immutable,
)
from app.engine.semantic import (
    CANONICAL_CONCEPTS,
    DATASET_CATEGORIES,
    discover_relationships,
    normalize_col_name,
)
from app.engine.validation import validate_sheet
from app.models import ColumnMapping, Dataset, DatasetSheet, InsightCache, MappingMemory, User
from app.schemas import CleanSheetRequest, ConfirmMappingRequest, DatasetOut
from app.security import get_current_user, get_owned_business

router = APIRouter(prefix="/businesses/{business_id}/datasets", tags=["Datasets & Mapping"])


@router.get("/concepts")
def list_concepts(business_id: str):
    return {"concepts": CANONICAL_CONCEPTS, "categories": DATASET_CATEGORIES}


@router.get("", response_model=List[DatasetOut])
def list_datasets(business_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    get_owned_business(business_id, user, db)
    rows = (
        db.query(Dataset)
        .filter(Dataset.business_id == business_id)
        .order_by(Dataset.uploaded_at.desc())
        .all()
    )
    return [DatasetOut.model_validate(d) for d in rows]


@router.post("/upload", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    business_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")

    ext = Path(file.filename).suffix.lower().lstrip(".")
    if ext not in ("csv", "xlsx", "xls", "xlsm"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type '.{ext}'. Upload CSV, XLSX, or XLS.")

    content = await file.read()
    max_bytes = get_settings().MAX_UPLOAD_MB * 1024 * 1024
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {get_settings().MAX_UPLOAD_MB} MB limit.")

    # Save immutable raw copy
    raw_path, sha = save_raw_immutable(content, file.filename, biz.id)

    try:
        sheets = read_uploaded_sheets(raw_path, ext)
    except Exception as exc:
        Path(raw_path).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not parse file: {str(exc)[:200]}")

    if not sheets:
        raise HTTPException(status_code=400, detail="No readable sheets or data found in file.")

    # Load previously confirmed mapping memory for this business
    mem_rows = db.query(MappingMemory).filter(MappingMemory.business_id == biz.id).all()
    memory: Dict[str, Tuple[str, Optional[str]]] = {
        m.normalized_column_name: (m.confirmed_concept, m.custom_label) for m in mem_rows
    }

    ds = Dataset(
        business_id=biz.id,
        original_filename=file.filename,
        file_type="xlsx" if ext == "xlsm" else ext,
        file_size_bytes=len(content),
        raw_file_path=raw_path,
        file_sha256=sha,
        status="profiled",
        is_synthetic=False,
        sheet_count=len(sheets),
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)

    for sheet_name, df in sheets.items():
        prof = profile_dataframe(df, sheet_name, memory=memory)

        # Call real LLM provider for semantic interpretation (metadata + 3 short samples only)
        llm_interp = interpret_sheet_with_llm(
            db=db,
            user_id=user.id,
            business_id=biz.id,
            filename=file.filename,
            sheet_name=sheet_name,
            row_count=prof["row_count"],
            columns_meta=prof["columns"],
            heuristic_category=prof["category"],
        )
        prof_json = dict(prof["profile_json"])
        prof_json["ai_interpretation"] = {
            "mode": llm_interp.get("mode"),
            "ai_status": llm_interp.get("ai_status"),
            "provider": llm_interp.get("provider"),
            "model": llm_interp.get("model"),
            "summary": llm_interp.get("summary"),
            "detected_industry_hint": llm_interp.get("detected_industry_hint"),
            "latency_ms": llm_interp.get("latency_ms", 0),
            "tokens": llm_interp.get("tokens", 0),
            "error": llm_interp.get("error"),
        }

        final_cat = prof["category"]
        final_cat_conf = prof["category_confidence"]
        if llm_interp.get("ai_status") == "ok":
            final_cat = llm_interp.get("sheet_category") or final_cat
            final_cat_conf = llm_interp.get("category_confidence") or final_cat_conf
            col_updates = llm_interp.get("column_updates", {})
            for cm in prof["columns"]:
                norm = normalize_col_name(cm["original_name"])
                # Preserve explicit user MappingMemory overrides
                if norm in memory:
                    continue
                upd = col_updates.get(cm["original_name"])
                if upd:
                    cm["suggested_concept"] = upd["suggested_concept"]
                    cm["confirmed_concept"] = upd["suggested_concept"]
                    cm["confidence"] = upd["confidence"]
                    cm["reasoning"] = f"[AI · {llm_interp['provider']}] {upd['reasoning']}"

        sh = DatasetSheet(
            dataset_id=ds.id,
            sheet_name=sheet_name,
            category=final_cat,
            category_confidence=final_cat_conf,
            row_count=prof["row_count"],
            column_count=prof["column_count"],
            duplicate_count=prof["duplicate_count"],
            missing_cell_count=prof["missing_cell_count"],
            date_range_start=prof["date_range_start"],
            date_range_end=prof["date_range_end"],
            data_quality_score=prof["data_quality_score"],
            mapping_confirmed=False,
            profile_json=prof_json,
        )
        db.add(sh)
        db.commit()
        db.refresh(sh)

        sh.processed_path = save_processed_copy(prof["df_clean_headers"], biz.id, sh.id)

        cmap: Dict[str, str] = {}
        for cm in prof["columns"]:
            db.add(ColumnMapping(
                sheet_id=sh.id,
                original_name=cm["original_name"],
                detected_dtype=cm["detected_dtype"],
                suggested_concept=cm["suggested_concept"],
                confirmed_concept=cm["confirmed_concept"],
                custom_label=cm["custom_label"],
                confidence=cm["confidence"],
                reasoning=cm["reasoning"],
                sample_values=cm["sample_values"],
                missing_count=cm["missing_count"],
                missing_pct=cm["missing_pct"],
                unique_count=cm["unique_count"],
                is_identifier=cm["is_identifier"],
                stats_json=cm["stats_json"],
            ))
            if cm["suggested_concept"] != "other" and cm["suggested_concept"] not in cmap:
                cmap[cm["suggested_concept"]] = cm["original_name"]

        sh.validation_json = validate_sheet(prof["df_clean_headers"], cmap)
        db.commit()

    db.refresh(ds)
    return DatasetOut.model_validate(ds)


@router.post("/{dataset_id}/sheets/{sheet_id}/confirm-mapping")
def confirm_sheet_mapping(
    business_id: str,
    dataset_id: str,
    sheet_id: str,
    payload: ConfirmMappingRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    biz = get_owned_business(business_id, user, db)
    sh = (
        db.query(DatasetSheet)
        .join(Dataset, Dataset.id == DatasetSheet.dataset_id)
        .filter(DatasetSheet.id == sheet_id, Dataset.id == dataset_id, Dataset.business_id == biz.id)
        .first()
    )
    if not sh:
        raise HTTPException(status_code=404, detail="Dataset sheet not found.")

    col_map = {c.id: c for c in sh.columns}
    concept_to_col: Dict[str, str] = {}

    for item in payload.mappings:
        col_obj = col_map.get(item.column_id)
        if not col_obj:
            continue
        col_obj.confirmed_concept = item.confirmed_concept
        col_obj.custom_label = item.custom_label

        # Save to MappingMemory for future uploads
        norm = normalize_col_name(col_obj.original_name)
        if item.confirmed_concept and item.confirmed_concept != "other":
            mem = (
                db.query(MappingMemory)
                .filter(MappingMemory.business_id == biz.id, MappingMemory.normalized_column_name == norm)
                .first()
            )
            if mem:
                mem.confirmed_concept = item.confirmed_concept
                mem.custom_label = item.custom_label
                mem.use_count += 1
            else:
                db.add(MappingMemory(
                    business_id=biz.id,
                    normalized_column_name=norm,
                    confirmed_concept=item.confirmed_concept,
                    custom_label=item.custom_label,
                ))

    if payload.category and payload.category in DATASET_CATEGORIES:
        sh.category = payload.category

    for c in sh.columns:
        if c.confirmed_concept != "other" and c.confirmed_concept not in concept_to_col:
            concept_to_col[c.confirmed_concept] = c.original_name

    # Re-run Pandera validation on processed copy using confirmed mappings
    df = load_processed_df(sh.processed_path)
    sh.validation_json = validate_sheet(df, concept_to_col)
    sh.mapping_confirmed = True

    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if ds and all(s.mapping_confirmed for s in ds.sheets):
        ds.status = "validated"
    elif ds:
        ds.status = "mapped"

    db.commit()
    db.refresh(sh)
    return {
        "sheet_id": sh.id,
        "category": sh.category,
        "mapping_confirmed": sh.mapping_confirmed,
        "validation": sh.validation_json,
        "mapped_concepts": concept_to_col,
    }


@router.post("/{dataset_id}/sheets/{sheet_id}/interpret")
def re_interpret_sheet_with_ai(
    business_id: str,
    dataset_id: str,
    sheet_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Re-run real LLM semantic dataset interpretation on an existing sheet."""
    biz = get_owned_business(business_id, user, db)
    sh = (
        db.query(DatasetSheet)
        .join(Dataset, Dataset.id == DatasetSheet.dataset_id)
        .filter(DatasetSheet.id == sheet_id, Dataset.id == dataset_id, Dataset.business_id == biz.id)
        .first()
    )
    if not sh:
        raise HTTPException(status_code=404, detail="Dataset sheet not found.")
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()

    cols_meta = [
        {
            "original_name": c.original_name,
            "detected_dtype": c.detected_dtype,
            "unique_count": c.unique_count,
            "missing_pct": c.missing_pct,
            "sample_values": c.sample_values,
            "suggested_concept": c.suggested_concept,
        }
        for c in sh.columns
    ]
    llm_interp = interpret_sheet_with_llm(
        db=db,
        user_id=user.id,
        business_id=biz.id,
        filename=ds.original_filename if ds else sh.sheet_name,
        sheet_name=sh.sheet_name,
        row_count=sh.row_count,
        columns_meta=cols_meta,
        heuristic_category=sh.category,
    )
    prof_json = dict(sh.profile_json or {})
    prof_json["ai_interpretation"] = {
        "mode": llm_interp.get("mode"),
        "ai_status": llm_interp.get("ai_status"),
        "provider": llm_interp.get("provider"),
        "model": llm_interp.get("model"),
        "summary": llm_interp.get("summary"),
        "detected_industry_hint": llm_interp.get("detected_industry_hint"),
        "latency_ms": llm_interp.get("latency_ms", 0),
        "tokens": llm_interp.get("tokens", 0),
        "error": llm_interp.get("error"),
    }
    sh.profile_json = prof_json

    if llm_interp.get("ai_status") == "ok":
        sh.category = llm_interp.get("sheet_category") or sh.category
        sh.category_confidence = llm_interp.get("category_confidence") or sh.category_confidence
        col_updates = llm_interp.get("column_updates", {})
        for c in sh.columns:
            upd = col_updates.get(c.original_name)
            if upd:
                c.suggested_concept = upd["suggested_concept"]
                if not sh.mapping_confirmed:
                    c.confirmed_concept = upd["suggested_concept"]
                c.confidence = upd["confidence"]
                c.reasoning = f"[AI · {llm_interp['provider']}] {upd['reasoning']}"

    db.commit()
    db.refresh(sh)
    return {
        "sheet_id": sh.id,
        "category": sh.category,
        "ai_interpretation": prof_json["ai_interpretation"],
        "columns_updated": len(llm_interp.get("column_updates", {})),
    }


@router.post("/{dataset_id}/sheets/{sheet_id}/clean")
def clean_sheet(
    business_id: str,
    dataset_id: str,
    sheet_id: str,
    payload: CleanSheetRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Preview (dry_run=true) or apply explicit cleaning rules to the processed copy.
    The original raw uploaded file is NEVER modified.
    """
    biz = get_owned_business(business_id, user, db)
    sh = (
        db.query(DatasetSheet)
        .join(Dataset, Dataset.id == DatasetSheet.dataset_id)
        .filter(DatasetSheet.id == sheet_id, Dataset.id == dataset_id, Dataset.business_id == biz.id)
        .first()
    )
    if not sh:
        raise HTTPException(status_code=404, detail="Dataset sheet not found.")

    df = load_processed_df(sh.processed_path)
    if df.empty:
        raise HTTPException(status_code=400, detail="Processed sheet is empty or missing.")

    cmap: Dict[str, str] = {}
    for c in sh.columns:
        concept = c.confirmed_concept or c.suggested_concept
        if concept and concept != "other" and c.original_name in df.columns and concept not in cmap:
            cmap[concept] = c.original_name

    result = clean_sheet_dataframe(
        df=df,
        concept_map=cmap,
        remove_duplicates=payload.remove_duplicates,
        drop_missing_dates=payload.drop_missing_dates,
        drop_missing_revenue=payload.drop_missing_revenue,
        trim_whitespace=payload.trim_whitespace,
        normalize_text_case=payload.normalize_text_case,
        numeric_fill_strategy=payload.numeric_fill_strategy,
    )
    summary = result["summary"]
    cleaned_df = result["df_cleaned"]

    if payload.dry_run:
        return {
            "dry_run": True,
            "applied": False,
            "sheet_id": sh.id,
            "summary": summary,
        }

    # Refuse to wipe an entire sheet accidentally
    if len(cleaned_df) == 0:
        raise HTTPException(
            status_code=400,
            detail="These cleaning rules would remove every row in the sheet. Adjust your options and preview again.",
        )

    # Save cleaned dataframe ONLY to the processed copy (raw file remains immutable!)
    sh.processed_path = save_processed_copy(cleaned_df, biz.id, sh.id)
    sh.row_count = summary["rows_after"]
    sh.duplicate_count = summary["duplicates_after"]
    sh.missing_cell_count = summary["missing_cells_after"]
    sh.data_quality_score = summary["data_quality_score_after"]
    sh.validation_json = validate_sheet(cleaned_df, cmap)

    # Refresh per-column missing/unique stats to stay accurate
    row_n = max(len(cleaned_df), 1)
    for c in sh.columns:
        if c.original_name in cleaned_df.columns:
            col_s = cleaned_df[c.original_name]
            miss = int(col_s.isna().sum())
            c.missing_count = miss
            c.missing_pct = round(miss / row_n * 100.0, 1)
            c.unique_count = int(col_s.nunique(dropna=True))

    prof_json = dict(sh.profile_json or {})
    history = list(prof_json.get("cleaning_log") or [])
    history.append({
        "applied_at": datetime.now(timezone.utc).isoformat(),
        "options": payload.model_dump(exclude={"dry_run"}),
        "summary": summary,
    })
    prof_json["cleaning_log"] = history[-10:]
    sh.profile_json = prof_json

    # Invalidate cached AI insights so next visit reflects cleaned figures
    db.query(InsightCache).filter(InsightCache.business_id == biz.id).delete()
    db.commit()
    db.refresh(sh)

    return {
        "dry_run": False,
        "applied": True,
        "sheet_id": sh.id,
        "summary": summary,
        "validation": sh.validation_json,
        "cleaning_log": prof_json["cleaning_log"],
    }


@router.post("/{dataset_id}/sheets/{sheet_id}/restore")
def restore_sheet_from_raw(
    business_id: str,
    dataset_id: str,
    sheet_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Restore a sheet's processed copy back to the exact immutable raw uploaded file."""
    biz = get_owned_business(business_id, user, db)
    sh = (
        db.query(DatasetSheet)
        .join(Dataset, Dataset.id == DatasetSheet.dataset_id)
        .filter(DatasetSheet.id == sheet_id, Dataset.id == dataset_id, Dataset.business_id == biz.id)
        .first()
    )
    if not sh:
        raise HTTPException(status_code=404, detail="Dataset sheet not found.")
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds or not Path(ds.raw_file_path).exists():
        raise HTTPException(status_code=404, detail="Original raw file is unavailable for restore.")

    raw_sheets = read_uploaded_sheets(ds.raw_file_path, ds.file_type)
    if sh.sheet_name not in raw_sheets:
        raise HTTPException(status_code=404, detail=f"Sheet '{sh.sheet_name}' not found in original raw file.")

    raw_df = raw_sheets[sh.sheet_name].copy()
    raw_df.columns = [str(c).strip() if str(c).strip() else f"Unnamed_{i+1}" for i, c in enumerate(raw_df.columns)]

    sh.processed_path = save_processed_copy(raw_df, biz.id, sh.id)
    row_count = int(len(raw_df))
    col_count = int(len(raw_df.columns))
    dup_count = int(raw_df.duplicated().sum()) if row_count > 0 else 0
    miss_count = int(raw_df.isna().sum().sum()) if row_count > 0 else 0
    completeness = 1.0 - (miss_count / max(row_count * max(col_count, 1), 1))
    dup_penalty = min(0.25, (dup_count / max(row_count, 1)) * 0.5)

    sh.row_count = row_count
    sh.duplicate_count = dup_count
    sh.missing_cell_count = miss_count
    sh.data_quality_score = round(max(0.0, min(100.0, (completeness - dup_penalty) * 100.0)), 1)

    cmap: Dict[str, str] = {}
    for c in sh.columns:
        if c.original_name in raw_df.columns:
            col_s = raw_df[c.original_name]
            miss = int(col_s.isna().sum())
            c.missing_count = miss
            c.missing_pct = round(miss / max(row_count, 1) * 100.0, 1)
            c.unique_count = int(col_s.nunique(dropna=True))
        concept = c.confirmed_concept or c.suggested_concept
        if concept and concept != "other" and c.original_name in raw_df.columns and concept not in cmap:
            cmap[concept] = c.original_name

    sh.validation_json = validate_sheet(raw_df, cmap)
    prof_json = dict(sh.profile_json or {})
    prof_json.pop("cleaning_log", None)
    sh.profile_json = prof_json

    db.query(InsightCache).filter(InsightCache.business_id == biz.id).delete()
    db.commit()
    db.refresh(sh)

    return {
        "restored": True,
        "sheet_id": sh.id,
        "row_count": sh.row_count,
        "duplicate_count": sh.duplicate_count,
        "missing_cell_count": sh.missing_cell_count,
        "data_quality_score": sh.data_quality_score,
        "validation": sh.validation_json,
    }


@router.get("/relationships")
def get_dataset_relationships(business_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    get_owned_business(business_id, user, db)
    datasets = db.query(Dataset).filter(Dataset.business_id == business_id).all()
    sheets_info = []
    for ds in datasets:
        for sh in ds.sheets:
            df = load_processed_df(sh.processed_path)
            cols_info = []
            for c in sh.columns:
                sample_keys = []
                if c.confirmed_concept != "other" and c.original_name in df.columns:
                    sample_keys = df[c.original_name].dropna().astype(str).unique()[:300].tolist()
                cols_info.append({
                    "original_name": c.original_name,
                    "confirmed_concept": c.confirmed_concept,
                    "sample_key_set": sample_keys,
                })
            sheets_info.append({
                "sheet_id": sh.id,
                "filename": ds.original_filename,
                "sheet_name": sh.sheet_name,
                "columns": cols_info,
            })
    return {"relationships": discover_relationships(sheets_info)}


@router.get("/{dataset_id}/sheets/{sheet_id}/records")
def preview_sheet_records(
    business_id: str,
    dataset_id: str,
    sheet_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=5, le=100),
    search: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    sh = (
        db.query(DatasetSheet)
        .join(Dataset, Dataset.id == DatasetSheet.dataset_id)
        .filter(DatasetSheet.id == sheet_id, Dataset.id == dataset_id, Dataset.business_id == business_id)
        .first()
    )
    if not sh:
        raise HTTPException(status_code=404, detail="Sheet not found.")
    df = load_processed_df(sh.processed_path)
    if search:
        q = search.lower()
        mask = df.apply(lambda row: any(q in str(v).lower() for v in row.values if v is not None), axis=1)
        df = df[mask]
    total = len(df)
    start = (page - 1) * page_size
    page_df = df.iloc[start : start + page_size].copy()
    page_df = page_df.where(page_df.notna(), None)
    return {
        "sheet_name": sh.sheet_name,
        "columns": [str(c) for c in df.columns],
        "rows": page_df.to_dict(orient="records"),
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    business_id: str,
    dataset_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_owned_business(business_id, user, db)
    ds = db.query(Dataset).filter(Dataset.id == dataset_id, Dataset.business_id == business_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    # Remove stored files safely
    try:
        Path(ds.raw_file_path).unlink(missing_ok=True)
        for sh in ds.sheets:
            if sh.processed_path:
                Path(sh.processed_path).unlink(missing_ok=True)
    except Exception:
        pass
    db.delete(ds)
    db.commit()
    return None
