from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------- Auth ----------
class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    full_name: str
    is_admin: bool
    is_demo: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Business ----------
class BusinessCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    industry: str = "auto"
    currency: str = "INR"
    description: Optional[str] = None


class BusinessUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    industry: Optional[str] = None
    currency: Optional[str] = None
    description: Optional[str] = None


class BusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    industry: str
    detected_industry: Optional[str] = None
    currency: str
    description: Optional[str] = None
    is_synthetic_demo: bool
    dataset_count: int = 0
    sheet_count: int = 0
    created_at: datetime


# ---------- Datasets & Column Mapping ----------
class ColumnMappingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    original_name: str
    detected_dtype: str
    suggested_concept: str
    confirmed_concept: str
    custom_label: Optional[str] = None
    confidence: float
    reasoning: Optional[str] = None
    sample_values: List[Any] = []
    missing_count: int
    missing_pct: float
    unique_count: int
    is_identifier: bool
    stats_json: Dict[str, Any] = {}


class DatasetSheetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    dataset_id: str
    sheet_name: str
    category: str
    category_confidence: float
    row_count: int
    column_count: int
    duplicate_count: int
    missing_cell_count: int
    date_range_start: Optional[str] = None
    date_range_end: Optional[str] = None
    data_quality_score: float
    mapping_confirmed: bool
    profile_json: Dict[str, Any] = {}
    validation_json: Dict[str, Any] = {}
    columns: List[ColumnMappingOut] = []


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    business_id: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    file_sha256: str
    status: str
    is_synthetic: bool
    sheet_count: int
    uploaded_at: datetime
    sheets: List[DatasetSheetOut] = []


class ColumnMappingUpdateItem(BaseModel):
    column_id: str
    confirmed_concept: str
    custom_label: Optional[str] = None


class ConfirmMappingRequest(BaseModel):
    category: Optional[str] = None
    mappings: List[ColumnMappingUpdateItem]


class CleanSheetRequest(BaseModel):
    remove_duplicates: bool = False
    drop_missing_dates: bool = False
    drop_missing_revenue: bool = False
    trim_whitespace: bool = False
    normalize_text_case: str = Field(default="none", pattern="^(none|title|lower|upper)$")
    numeric_fill_strategy: str = Field(default="none", pattern="^(none|median|mean|zero)$")
    dry_run: bool = False


# ---------- Simulator ----------
class ScenarioRequest(BaseModel):
    name: str = Field(default="Untitled Scenario", max_length=200)
    description: Optional[str] = None
    price_change_pct: float = Field(default=0.0, ge=-90.0, le=300.0)
    cost_change_pct: float = Field(default=0.0, ge=-90.0, le=300.0)
    volume_change_pct: float = Field(default=0.0, ge=-90.0, le=500.0)
    expense_change_pct: float = Field(default=0.0, ge=-90.0, le=300.0)
    employee_cost_change_pct: float = Field(default=0.0, ge=-90.0, le=300.0)
    inventory_change_pct: float = Field(default=0.0, ge=-90.0, le=300.0)
    save: bool = False


class ScenarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    business_id: str
    name: str
    description: Optional[str] = None
    assumptions_json: Dict[str, Any]
    baseline_json: Dict[str, Any]
    projected_json: Dict[str, Any]
    created_at: datetime


# ---------- AI Provider Settings ----------
class ProviderConfigUpdate(BaseModel):
    provider: str = Field(pattern="^(gemini|openai|groq)$")
    api_key: Optional[str] = None  # Omit or None to keep existing key
    selected_model: Optional[str] = None
    set_active: bool = True


class ProviderTestRequest(BaseModel):
    provider: str = Field(pattern="^(gemini|openai|groq)$")
    api_key: Optional[str] = None
    model: Optional[str] = None


# ---------- Assistant ----------
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
