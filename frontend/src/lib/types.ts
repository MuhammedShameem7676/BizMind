export interface User {
  id: string;
  email: string;
  full_name: string;
  is_admin: boolean;
  is_demo: boolean;
  created_at: string;
}

export interface Business {
  id: string;
  name: string;
  industry: string;
  detected_industry?: string | null;
  currency: string;
  description?: string | null;
  is_synthetic_demo: boolean;
  dataset_count: number;
  sheet_count: number;
  created_at: string;
}

export interface BusinessModule {
  key: string;
  title: string;
  available: boolean;
  reason: string;
  missing_data: string[];
}

export interface BusinessModulesResponse {
  business_id: string;
  industry: string;
  industry_label: string;
  resource_label: string;
  focus_metrics: string[];
  detected_concepts: string[];
  sheet_categories: string[];
  modules: BusinessModule[];
}

export interface ColumnMapping {
  id: string;
  original_name: string;
  detected_dtype: string;
  suggested_concept: string;
  confirmed_concept: string;
  custom_label?: string | null;
  confidence: number;
  reasoning?: string | null;
  sample_values: unknown[];
  missing_count: number;
  missing_pct: number;
  unique_count: number;
  is_identifier: boolean;
  stats_json: Record<string, unknown>;
}

export interface ValidationCheck {
  name: string;
  status: "pass" | "warn" | "fail";
  detail: string;
}

export interface DatasetSheet {
  id: string;
  dataset_id: string;
  sheet_name: string;
  category: string;
  category_confidence: number;
  row_count: number;
  column_count: number;
  duplicate_count: number;
  missing_cell_count: number;
  date_range_start?: string | null;
  date_range_end?: string | null;
  data_quality_score: number;
  mapping_confirmed: boolean;
  profile_json: {
    completeness_pct?: number;
    preview_rows?: Record<string, unknown>[];
    detected_identifiers?: string[];
    ai_interpretation?: {
      mode?: string;
      ai_status?: string;
      provider?: string | null;
      model?: string | null;
      summary?: string | null;
      detected_industry_hint?: string | null;
      latency_ms?: number;
      tokens?: number;
      error?: string | null;
    };
    cleaning_log?: Array<{
      applied_at: string;
      options: Record<string, unknown>;
      summary: {
        rows_before: number;
        rows_after: number;
        rows_removed: number;
        duplicates_removed: number;
        cells_trimmed: number;
        numeric_cells_filled: number;
        data_quality_score_after: number;
        actions_taken: string[];
      };
    }>;
  };
  validation_json: {
    passed?: boolean;
    status?: string;
    score?: number;
    checks?: ValidationCheck[];
    warnings?: string[];
    errors?: string[];
  };
  columns: ColumnMapping[];
}

export interface Dataset {
  id: string;
  business_id: string;
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  file_sha256: string;
  status: string;
  is_synthetic: boolean;
  sheet_count: number;
  uploaded_at: string;
  sheets: DatasetSheet[];
}

export interface ConceptOption {
  id: string;
  label: string;
  group: string;
}

export interface KPIItem {
  value: number | null;
  label: string;
  available: boolean;
  sublabel?: string | null;
  methodology?: string;
  source?: string;
  reason?: string;
}

export interface DashboardSummary {
  has_data: boolean;
  message?: string;
  granularity?: string;
  kpis: Record<string, KPIItem>;
  trends: Array<{
    period: string;
    revenue: number;
    cogs?: number | null;
    gross_profit?: number | null;
    expenses?: number;
    net_profit?: number;
    quantity?: number | null;
    records: number;
  }>;
  category_performance: Array<{
    category: string;
    revenue: number;
    gross_profit?: number | null;
    quantity?: number | null;
    records: number;
    share_pct: number;
  }>;
  top_products: Array<{
    product: string;
    revenue: number;
    gross_profit?: number | null;
    margin_pct?: number | null;
    quantity?: number | null;
    records: number;
  }>;
  expense_breakdown: Array<{
    category: string;
    amount: number;
    records: number;
    share_pct: number;
  }>;
  variant_performance: Array<{
    variant: string;
    revenue: number;
    quantity?: number | null;
  }>;
  data_quality_warnings?: string[];
  provenance: {
    sources: Array<{ filename: string; sheet_name: string; category: string; rows: string }>;
    date_range: { start: string; end: string } | null;
    expense_date_range?: { start: string; end: string } | null;
    applied_filter?: { start: string | null; end: string | null };
  };
}

export interface InsightItem {
  id: string;
  category: string;
  title: string;
  explanation: string;
  evidence: Array<{ label: string; value: string }>;
  time_period: string;
  business_impact: string;
  recommended_action: string;
  priority: "high" | "medium" | "low";
  confidence: string;
  source: string;
  drill_down?: { filter_type: string; filter_value: string } | null;
}

export interface ForecastResponse {
  available: boolean;
  reason?: string;
  recommendation?: string;
  target_metric: string;
  metric_label?: string;
  horizon_days: number;
  source?: string;
  history_days?: number;
  observed_days?: number;
  imputed_zero_days?: number;
  train_days?: number;
  test_days?: number;
  data_sufficiency?: "high" | "moderate" | "limited";
  methodology?: {
    split_strategy: string;
    train_range: string;
    test_range: string;
    selection_criterion: string;
    error_metrics: string;
    interval_basis: string;
    interval_sigma: number;
  };
  selected_model?: { model_id: string; name: string; mae: number; rmse: number; wape_pct: number | null };
  models_evaluated: Array<{
    model_id: string;
    name: string;
    mae: number | null;
    rmse: number | null;
    wape_pct: number | null;
    status: string;
    reason?: string;
  }>;
  projected_total?: number;
  growth_vs_recent_pct?: number | null;
  history: Array<{ date: string; actual: number }>;
  forecast: Array<{ date: string; predicted: number; lower: number; upper: number }>;
  limitations?: string[];
}

export interface AnomalyItem {
  id: string;
  date: string;
  metric: string;
  type: string;
  severity: "high" | "medium";
  observed_value: number;
  baseline_value: number;
  expected_range: string;
  deviation_pct: number;
  z_score: number;
  method: string;
  possible_explanation: string;
  suggested_investigation: string;
  source: string;
}

export interface CustomerIntelResponse {
  available: boolean;
  reason?: string;
  source?: string;
  methodology?: string;
  privacy_note?: string;
  inactive_threshold_days?: number | null;
  summary?: {
    total_customers: number;
    repeat_customers: number;
    repeat_rate_pct: number;
    inactive_at_risk: number;
    avg_customer_spend: number;
    avg_estimated_clv: number;
    total_revenue: number;
  };
  segments: Array<{
    segment: string;
    customers: number;
    share_pct: number;
    revenue: number;
    revenue_share_pct: number;
    avg_recency_days: number | null;
    avg_frequency: number;
    avg_spend: number;
    recommended_action: string;
  }>;
  customers: Array<{
    customer_ref: string;
    segment: string;
    recency_days: number | null;
    frequency: number;
    total_spend: number;
    avg_spend: number;
    estimated_clv: number;
    churn_risk: "high" | "medium" | "low";
  }>;
}

export interface InventoryResponse {
  available: boolean;
  resource_label: string;
  industry?: string;
  reason?: string;
  sources?: string[];
  methodology?: string;
  summary?: {
    total_items: number;
    stockout_risks: number;
    overstock_risks: number;
    healthy_items: number;
    total_suggested_order_cost: number;
  };
  items: Array<{
    item: string;
    supplier: string | null;
    current_stock: number;
    reorder_point: number;
    calculated_rop: number;
    safety_stock: number;
    lead_time_days: number;
    avg_daily_demand: number;
    demand_source: string;
    days_of_stock_remaining: number | null;
    inventory_turnover: number | null;
    suggested_order_qty: number;
    estimated_order_cost: number | null;
    wastage: number | null;
    status: "stockout_risk" | "overstock_risk" | "healthy";
    formula: string;
  }>;
  operations_summary?: {
    total_production_output?: number;
    avg_batch_output?: number;
    total_working_hours?: number;
    output_per_hour?: number;
    total_wastage?: number;
    wastage_rate_pct?: number;
    top_wastage_items?: Array<{ item: string; wastage: number }>;
  };
}

export interface AIProviderInfo {
  provider: "gemini" | "openai" | "groq";
  label: string;
  is_primary_default: boolean;
  has_key: boolean;
  key_source: "user_config" | "env" | "none";
  masked_key: string;
  selected_model: string;
  available_models: Array<{ id: string; label: string }>;
  is_active: boolean;
  last_status: string;
  last_error?: string | null;
  last_tested_at?: string | null;
}

export interface AISettingsResponse {
  active_provider: string | null;
  active_model: string | null;
  providers: AIProviderInfo[];
  usage_summary: {
    total_calls: number;
    total_tokens: number;
    avg_latency_ms: number;
    error_count: number;
  };
  recent_logs: Array<{
    id: string;
    provider: string;
    model: string;
    task_type: string;
    total_tokens: number;
    latency_ms: number;
    success: boolean;
    error_message?: string | null;
    created_at: string;
  }>;
  privacy_disclosure: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  metadata?: {
    mode?: string;
    ai_status?: string;
    structured?: {
      summary?: string;
      evidence?: Array<{ label: string; value: string }>;
      recommendations?: string[];
    };
    provider?: string | null;
    model?: string | null;
    tool_calls?: Array<{ tool: string; args?: Record<string, unknown> }>;
    sources?: Array<{ filename: string; sheet_name: string }>;
    date_range?: { start: string; end: string } | null;
    latency_ms?: number;
    tokens?: number;
    provider_error?: string | null;
  };
  created_at: string;
}
