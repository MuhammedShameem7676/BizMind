from __future__ import annotations

import math
import re
from collections import Counter
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from sqlalchemy.orm import Session

from app.ai.provider import log_ai_usage, resolve_active_provider, run_structured_json
from app.engine.analytics import CanonicalFrame, load_business_frames
from app.engine.cache import business_data_version, get_or_compute


NAME_COL_PATTERNS = [
    r"^(product_?name|item_?name|description|desc|product_?desc|item_?desc|item_?title|sku_?name|dish_?name|garment_?style|title|name)$",
    r"(product|item|sku|dish|merch)_?(name|title|desc|description)$",
]
ID_COL_PATTERNS = [
    r"^(product_?id|item_?id|stock_?code|sku|sku_?id|item_?code|product_?code|prod_?id|article_?id|part_?no)$",
    r"(product|item|stock|sku)_?(id|code|no)$",
]
CAT_COL_PATTERNS = [
    r"^(category|product_?category|cat|dept|department|dept_?group|menu_?section|collection|group)$",
    r"(prod|product|item|menu)_?(cat|category|group|section)$",
]


def _match_col(columns: List[str], patterns: List[str], exclude: set[str] | None = None) -> Optional[str]:
    excl = exclude or set()
    for pat in patterns:
        for c in columns:
            if c in excl:
                continue
            if re.search(pat, str(c).strip().lower()):
                return c
    return None


def _looks_like_code(series: pd.Series) -> bool:
    sample = series.dropna().astype(str).str.strip().head(80)
    if sample.empty:
        return False
    # Typical codes: "22697", "85123A", "P001", "SKU-104" (no spaces, mostly digits/short tokens)
    code_ratio = sample.str.match(r"^[A-Za-z0-9\-_]{1,14}$").mean()
    has_digit_ratio = sample.str.contains(r"\d").mean()
    return bool(code_ratio >= 0.75 and has_digit_ratio >= 0.65)


def _format_readable_name(raw: str) -> str:
    s = re.sub(r"\s+", " ", str(raw).strip())
    # If all uppercase (like UCI Online Retail "GREEN REGENCY TEACUP AND SAUCER"), convert to clean Title Case
    if len(s) > 4 and s == s.upper() and any(ch.isalpha() for ch in s):
        return s.title()
    return s


def _build_product_lookup(
    sf: CanonicalFrame,
    all_frames: List[CanonicalFrame],
    prod_col: str,
) -> Tuple[Dict[str, str], Dict[str, str], str, bool]:
    """
    Dynamically build:
      - name_map: raw_key -> human-readable Product Name
      - cat_map : raw_key/name -> Product Category (when available)
      - label_source: description of where readable names came from
      - was_code_resolved: True if a code column was resolved to readable names
    Never hardcodes product names or categories.
    """
    name_map: Dict[str, str] = {}
    cat_map: Dict[str, str] = {}
    label_source = f"Column '{prod_col}'"
    was_code_resolved = False

    is_code = bool(
        re.search(r"(id|code|sku|stock_?code)", prod_col.strip().lower())
        or _looks_like_code(sf.df[prod_col])
    )

    same_sheet_name_col = _match_col(list(sf.df.columns), NAME_COL_PATTERNS, exclude={prod_col})
    same_sheet_cat_col = sf.concept_map.get("product_category") or _match_col(list(sf.df.columns), CAT_COL_PATTERNS, exclude={prod_col})

    # 1. Same-sheet readable name column (e.g. StockCode -> Description, Product_ID -> Product_Name)
    if is_code and same_sheet_name_col:
        pair = sf.df[[prod_col, same_sheet_name_col]].dropna()
        if not pair.empty:
            pair = pair.assign(
                _k=pair[prod_col].astype(str).str.strip(),
                _n=pair[same_sheet_name_col].astype(str).str.strip(),
            )
            pair = pair[(pair["_k"] != "") & (pair["_n"] != "")]
            # Most frequent non-empty description per code (vectorized)
            vc = pair.groupby(["_k", "_n"], sort=False).size().reset_index(name="_c")
            vc = vc.sort_values("_c", ascending=False).drop_duplicates(subset=["_k"])
            for k, v in zip(vc["_k"], vc["_n"]):
                name_map[str(k)] = _format_readable_name(v)
            label_source = f"'{prod_col}' → '{same_sheet_name_col}' (same sheet)"
            was_code_resolved = True

    # 2. Cross-sheet Product Master lookup (fills any remaining gaps or resolves IDs!)
    master_frames = sorted(
        [f for f in all_frames if f.sheet_id != sf.sheet_id],
        key=lambda f: (
            1 if re.search(r"master|catalog|product|item|menu", f.sheet_name.lower()) else 0,
            len(f.df),
        ),
        reverse=True,
    )
    for mf in master_frames:
        mcols = list(mf.df.columns)
        m_id_col = _match_col(mcols, ID_COL_PATTERNS)
        m_name_col = _match_col(mcols, NAME_COL_PATTERNS, exclude={m_id_col} if m_id_col else set())
        m_cat_col = mf.concept_map.get("product_category") or _match_col(mcols, CAT_COL_PATTERNS)

        if is_code and m_id_col and m_name_col:
            sub = mf.df[[m_id_col, m_name_col]].dropna()
            added = 0
            for _, r in sub.iterrows():
                k = str(r[m_id_col]).strip()
                v = str(r[m_name_col]).strip()
                if k and v and k not in name_map:
                    name_map[k] = _format_readable_name(v)
                    added += 1
            if added > 0 and not was_code_resolved:
                label_source = f"Joined with '{mf.sheet_name}' ({m_id_col} → {m_name_col})"
                was_code_resolved = True

        # Populate categories from master sheet (keyed by both ID and readable name)
        if m_cat_col and (m_name_col or m_id_col):
            cols_to_read = [c for c in (m_id_col, m_name_col, m_cat_col) if c]
            sub = mf.df[cols_to_read].dropna(subset=[m_cat_col])
            for _, r in sub.iterrows():
                cat_val = str(r[m_cat_col]).strip()
                if not cat_val:
                    continue
                if m_id_col and pd.notna(r[m_id_col]):
                    cat_map.setdefault(str(r[m_id_col]).strip(), cat_val)
                if m_name_col and pd.notna(r[m_name_col]):
                    nm = _format_readable_name(r[m_name_col])
                    cat_map.setdefault(nm, cat_val)
                    cat_map.setdefault(str(r[m_name_col]).strip(), cat_val)

    # 3. Same-sheet category lookup
    if same_sheet_cat_col and same_sheet_cat_col in sf.df.columns:
        sub = sf.df[[prod_col, same_sheet_cat_col]].dropna()
        if not sub.empty:
            tmp = pd.DataFrame({
                "k": sub[prod_col].astype(str).str.strip(),
                "c": sub[same_sheet_cat_col].astype(str).str.strip(),
            })
            tmp = tmp[(tmp["k"] != "") & (tmp["c"] != "")]
            if not tmp.empty:
                vc = tmp.groupby(["k", "c"], sort=False).size().reset_index(name="_cnt")
                vc = vc.sort_values("_cnt", ascending=False).drop_duplicates(subset=["k"])
                for k, c in zip(vc["k"], vc["c"]):
                    sk = str(k)
                    cat_map.setdefault(sk, str(c))
                    if sk in name_map:
                        cat_map.setdefault(name_map[sk], str(c))

    return name_map, cat_map, label_source, was_code_resolved


def _resolve_display_label(raw_key: str, name_map: Dict[str, str], is_code_mode: bool) -> Tuple[str, bool]:
    k = str(raw_key).strip()
    if k in name_map:
        return name_map[k], True
    if is_code_mode:
        # Honest fallback when ID genuinely cannot be mapped to a name
        return "Unknown product", False
    return _format_readable_name(k), True


def list_basket_candidate_sheets(all_frames: List[CanonicalFrame]) -> List[Dict[str, Any]]:
    """Return all transaction-level sheets containing both a txn/order ID and a product column."""
    cands: List[Dict[str, Any]] = []
    for f in all_frames:
        if f.category in ("expenses", "inventory", "customers"):
            continue
        txn_col = f.concept_map.get("transaction_id") or f.concept_map.get("order_id")
        prod_col = f.concept_map.get("product")
        if not txn_col or not prod_col:
            continue
        cands.append({
            "sheet_id": f.sheet_id,
            "filename": f.filename,
            "sheet_name": f.sheet_name,
            "label": f"{f.filename} · {f.sheet_name}",
            "row_count": len(f.df),
            "txn_col": txn_col,
            "prod_col": prod_col,
            "has_names": bool(
                not _looks_like_code(f.df[prod_col])
                or _match_col(list(f.df.columns), NAME_COL_PATTERNS, exclude={prod_col})
            ),
        })
    # Prefer sheets that explicitly contain human-readable product names & rich transaction data
    cands.sort(
        key=lambda c: (
            1 if c["has_names"] else 0,
            1 if re.search(r"basket|transaction_?items|pos|order|sale", c["sheet_name"].lower()) else 0,
            c["row_count"],
        ),
        reverse=True,
    )
    return cands


def _build_baskets(
    df: pd.DataFrame,
    txn_col: str,
    prod_col: str,
    max_baskets: int = 25000,
    max_unique_items: int = 65,
) -> Tuple[List[frozenset[str]], int, int, Dict[str, List[str]], bool]:
    sub = df[[txn_col, prod_col]].dropna()
    if sub.empty:
        return [], 0, 0, {}, False

    clean = pd.DataFrame({
        "txn": sub[txn_col].astype(str).str.strip(),
        "prod": sub[prod_col].astype(str).str.strip(),
    })
    clean = clean[(clean["txn"] != "") & (clean["prod"] != "")]

    unique_txns = clean["txn"].unique()
    was_sampled = False
    if len(unique_txns) > max_baskets:
        keep_set = set(unique_txns[-max_baskets:])
        clean = clean[clean["txn"].isin(keep_set)]
        was_sampled = True

    clean = clean.drop_duplicates(subset=["txn", "prod"])

    prod_counts = clean["prod"].value_counts()
    unique_products = int(len(prod_counts))
    if unique_products > max_unique_items:
        top_items = set(prod_counts.head(max_unique_items).index)
        clean = clean[clean["prod"].isin(top_items)]

    grouped = clean.groupby("txn")["prod"].apply(lambda s: frozenset(s.values))
    total_baskets = int(len(grouped))
    multi = grouped[grouped.apply(len) >= 2]
    baskets = list(multi.values)

    pair_samples: Dict[str, List[str]] = {}
    for txn_id, items in multi.items():
        if len(items) > 25:
            continue
        for a, b in combinations(sorted(items), 2):
            key = f"{a}|||{b}"
            lst = pair_samples.get(key)
            if lst is None:
                pair_samples[key] = [str(txn_id)]
            elif len(lst) < 8:
                lst.append(str(txn_id))

    return baskets, total_baskets, unique_products, pair_samples, was_sampled


def _build_smart_store_suggestions(rules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    suggestions: List[Dict[str, Any]] = []
    for r in rules[:6]:
        pa = r["product_a"]
        pb = r["product_b"]
        ca = r.get("category_a")
        cb = r.get("category_b")

        if ca and cb and ca != cb:
            headline = f"Create a {ca} + {cb} Pairing Zone"
        elif ca:
            headline = f"Highlight {ca} Cross-Sell Pair"
        else:
            headline = f"Cross-Sell Opportunity: {pa} & {pb}"

        explanation = (
            f"Customers who buy {pa} also pick up {pb} in {r['confidence_pct']}% of those purchases "
            f"({r['lift']}× more often than independent chance, seen across {r['together_count']:,} transactions)."
        )
        actions = [
            f"Place {pa} and {pb} on adjacent shelves or end-cap displays.",
            f"Test a combined {pa} + {pb} bundle offer or value pack.",
            f"Prompt staff or checkout screens to recommend {pb} when {pa} is scanned.",
        ]
        suggestions.append({
            "id": f"sug-{r['id']}",
            "rule_id": r["id"],
            "headline": headline,
            "product_a": pa,
            "product_b": pb,
            "category_a": ca,
            "category_b": cb,
            "explanation": explanation,
            "support_pct": r["support_pct"],
            "confidence_pct": r["confidence_pct"],
            "lift": r["lift"],
            "together_count": r["together_count"],
            "strength": r["strength"],
            "recommended_action": actions[0],
            "actions": actions,
        })
    return suggestions


def _deterministic_narrative(rules: List[Dict[str, Any]], total_txns: int) -> str:
    if not rules:
        return "No strong product combinations passed the current filters. Try lowering the lift or confidence threshold."
    top = rules[0]
    second = rules[1] if len(rules) > 1 else None
    msg = (
        f"Across {total_txns:,} transactions, your strongest pairing is {top['product_a']} and {top['product_b']} "
        f"— {top['confidence_pct']}% of customers buying {top['product_a']} also bought {top['product_b']} "
        f"({top['lift']}× stronger than chance, {top['together_count']:,} baskets)."
    )
    if second:
        msg += (
            f" Another standout pair is {second['product_a']} + {second['product_b']} ({second['lift']}× lift). "
            "Consider testing shelf proximity or bundle offers on these pairs."
        )
    return msg


def compute_market_basket(
    db: Session,
    business_id: str,
    sheet_id: Optional[str] = None,
    min_support: float = 0.005,
    min_confidence: float = 0.08,
    min_lift: float = 1.05,
    category_filter: Optional[str] = None,
    search: Optional[str] = None,
    max_rules: int = 36,
) -> Dict[str, Any]:
    ver = business_data_version(db, business_id)
    key = (
        "market_basket_v2",
        business_id,
        ver,
        sheet_id,
        round(min_support, 4),
        round(min_confidence, 3),
        round(min_lift, 2),
        (category_filter or "").strip().lower(),
        (search or "").strip().lower(),
        max_rules,
    )
    return get_or_compute(
        key,
        lambda: _compute_market_basket_uncached(
            db, business_id, sheet_id, min_support, min_confidence, min_lift, category_filter, search, max_rules
        ),
    )


def _compute_market_basket_uncached(
    db: Session,
    business_id: str,
    sheet_id: Optional[str],
    min_support: float,
    min_confidence: float,
    min_lift: float,
    category_filter: Optional[str],
    search: Optional[str],
    max_rules: int,
) -> Dict[str, Any]:
    all_frames = load_business_frames(db, business_id)
    candidates = list_basket_candidate_sheets(all_frames)
    if not candidates:
        return {
            "available": False,
            "reason": "Upload a transaction-level sales file containing both a Transaction/Order ID and Product column.",
            "missing_requirements": ["Transaction / Order ID column", "Product / Item column"],
            "sheet_options": [],
            "rules": [],
            "nodes": [],
            "edges": [],
            "smart_suggestions": [],
            "available_categories": [],
        }

    chosen_meta = next((c for c in candidates if c["sheet_id"] == sheet_id), None) if sheet_id else candidates[0]
    if not chosen_meta:
        chosen_meta = candidates[0]
    sf = next(f for f in all_frames if f.sheet_id == chosen_meta["sheet_id"])

    txn_col = chosen_meta["txn_col"]
    prod_col = chosen_meta["prod_col"]

    # Prefer readable name column directly when mapping points to Product_ID and same-sheet name exists
    name_map, cat_map, label_source, was_code_resolved = _build_product_lookup(sf, all_frames, prod_col)
    is_code_mode = bool(
        re.search(r"(id|code|sku|stock_?code)", prod_col.strip().lower())
        or _looks_like_code(sf.df[prod_col])
    )

    baskets, total_baskets, unique_products, pair_samples, was_sampled = _build_baskets(
        sf.df, txn_col, prod_col
    )
    if total_baskets < 5 or len(baskets) < 2:
        return {
            "available": False,
            "sheet_options": candidates,
            "active_sheet_id": sf.sheet_id,
            "total_transactions": total_baskets,
            "multi_item_baskets": len(baskets),
            "reason": (
                f"Found {total_baskets} transaction(s) in '{sf.sheet_name}', but only {len(baskets)} contained 2 or more distinct items. "
                "Upload line-item basket data where multiple products share the same Order/Invoice ID."
            ),
            "missing_requirements": ["Multiple product rows sharing the same Transaction / Order ID"],
            "rules": [],
            "nodes": [],
            "edges": [],
            "smart_suggestions": [],
            "available_categories": [],
        }

    df_clean = sf.df[[txn_col, prod_col]].dropna()
    df_clean = df_clean.assign(
        _t=df_clean[txn_col].astype(str).str.strip(),
        _p=df_clean[prod_col].astype(str).str.strip(),
    ).drop_duplicates(subset=["_t", "_p"])
    if was_sampled:
        keep_txns = set(df_clean["_t"].unique()[-25000:])
        df_clean = df_clean[df_clean["_t"].isin(keep_txns)]
    item_counts: Counter[str] = Counter(df_clean["_p"].values)

    pair_counts: Counter[Tuple[str, str]] = Counter()
    for items in baskets:
        if len(items) > 25:
            continue
        for a, b in combinations(sorted(items), 2):
            pair_counts[(a, b)] += 1

    rules: List[Dict[str, Any]] = []
    min_pair_count = max(2, int(total_baskets * min_support))
    unresolved_count = 0
    seen_cats: set[str] = set()

    for (a, b), both_cnt in pair_counts.items():
        if both_cnt < min_pair_count:
            continue
        cnt_a = item_counts.get(a, both_cnt)
        cnt_b = item_counts.get(b, both_cnt)
        support = both_cnt / total_baskets
        conf_ab = both_cnt / max(cnt_a, 1)
        conf_ba = both_cnt / max(cnt_b, 1)
        p_b = cnt_b / total_baskets
        p_a = cnt_a / total_baskets
        lift_ab = conf_ab / p_b if p_b > 0 else 0.0
        lift_ba = conf_ba / p_a if p_a > 0 else 0.0

        if conf_ab >= conf_ba:
            raw_src, raw_dst, conf, lift = a, b, conf_ab, lift_ab
            src_cnt, dst_cnt = cnt_a, cnt_b
        else:
            raw_src, raw_dst, conf, lift = b, a, conf_ba, lift_ba
            src_cnt, dst_cnt = cnt_b, cnt_a

        if conf < min_confidence or lift < min_lift:
            continue

        disp_a, ok_a = _resolve_display_label(raw_src, name_map, is_code_mode)
        disp_b, ok_b = _resolve_display_label(raw_dst, name_map, is_code_mode)
        if not ok_a:
            unresolved_count += 1
        if not ok_b:
            unresolved_count += 1

        cat_a = cat_map.get(raw_src) or cat_map.get(disp_a)
        cat_b = cat_map.get(raw_dst) or cat_map.get(disp_b)
        if cat_a:
            seen_cats.add(cat_a)
        if cat_b:
            seen_cats.add(cat_b)

        # Apply optional category & product search filters
        if category_filter and category_filter.lower() != "all":
            cf = category_filter.lower()
            if (cat_a or "").lower() != cf and (cat_b or "").lower() != cf:
                continue
        if search:
            sq = search.lower().strip()
            if sq and sq not in disp_a.lower() and sq not in disp_b.lower():
                continue

        sample_key = f"{a}|||{b}"
        rules.append({
            "id": f"pair-{len(rules)}",
            "product_a_key": raw_src,
            "product_b_key": raw_dst,
            "product_a": disp_a,
            "product_b": disp_b,
            "category_a": cat_a,
            "category_b": cat_b,
            "together_count": int(both_cnt),
            "product_a_count": int(src_cnt),
            "product_b_count": int(dst_cnt),
            "support_pct": round(support * 100.0, 2),
            "confidence_pct": round(conf * 100.0, 1),
            "lift": round(lift, 2),
            "strength": "strong" if (lift >= 1.5 and conf >= 0.25) else ("moderate" if lift >= 1.2 else "emerging"),
            "sample_transactions": pair_samples.get(sample_key, [])[:6],
            "recommendation": (
                f"Customers who buy {disp_a} frequently purchase {disp_b} as well ({conf*100:.1f}% of baskets). "
                "Consider placing them near each other or testing a combined offer."
            ),
        })

    # Balanced priority ranking (Lift × Confidence × log(co-occurrence count))
    rules.sort(key=lambda r: r["lift"] * (r["confidence_pct"] / 100.0) * math.log(r["together_count"] + 1), reverse=True)
    top_rules = rules[:max_rules]

    # Network graph built from top readable pairs (capped to 14 nodes to prevent label overlap!)
    node_freq: Counter[str] = Counter()
    node_degree: Counter[str] = Counter()
    node_cat: Dict[str, Optional[str]] = {}
    node_related: Dict[str, List[str]] = {}

    graph_rules = top_rules[:16]
    for r in graph_rules:
        node_freq[r["product_a"]] = r["product_a_count"]
        node_freq[r["product_b"]] = r["product_b_count"]
        node_degree[r["product_a"]] += 1
        node_degree[r["product_b"]] += 1
        node_cat.setdefault(r["product_a"], r.get("category_a"))
        node_cat.setdefault(r["product_b"], r.get("category_b"))
        node_related.setdefault(r["product_a"], [])
        node_related.setdefault(r["product_b"], [])
        if r["product_b"] not in node_related[r["product_a"]]:
            node_related[r["product_a"]].append(r["product_b"])
        if r["product_a"] not in node_related[r["product_b"]]:
            node_related[r["product_b"]].append(r["product_a"])

    nodes = [
        {
            "id": name,
            "label": name if len(name) <= 22 else name[:20] + "…",
            "full_name": name,
            "category": node_cat.get(name) or "General",
            "frequency": int(freq),
            "connections": int(node_degree[name]),
            "related": node_related.get(name, [])[:4],
        }
        for name, freq in node_freq.most_common(14)
    ]
    node_ids = {n["id"] for n in nodes}
    edges = [
        {
            "source": r["product_a"],
            "target": r["product_b"],
            "together_count": r["together_count"],
            "support_pct": r["support_pct"],
            "confidence_pct": r["confidence_pct"],
            "lift": r["lift"],
            "rule_id": r["id"],
        }
        for r in graph_rules
        if r["product_a"] in node_ids and r["product_b"] in node_ids
    ]

    smart_suggestions = _build_smart_store_suggestions(top_rules)

    return {
        "available": True,
        "sheet_options": candidates,
        "active_sheet_id": sf.sheet_id,
        "source": f"{sf.filename} · {sf.sheet_name}",
        "label_source": label_source,
        "product_names_resolved": was_code_resolved or not is_code_mode,
        "unresolved_product_count": unresolved_count,
        "algorithm": "Apriori Pairwise Association Rule Mining",
        "transaction_column": txn_col,
        "product_column": prod_col,
        "total_transactions": total_baskets,
        "multi_item_baskets": len(baskets),
        "unique_products": unique_products,
        "sampled_recent_25k": was_sampled,
        "available_categories": sorted(seen_cats),
        "total_rules_found": len(rules),
        "note": (
            "Lift > 1.0 means products appear together more often than chance. "
            "Placement & bundle suggestions are testable opportunities — not guaranteed revenue increases."
        ),
        "rules": top_rules,
        "nodes": nodes,
        "edges": edges,
        "smart_suggestions": smart_suggestions,
        "default_narrative": _deterministic_narrative(top_rules, total_baskets),
    }


def generate_basket_ai_narrative(
    db: Session,
    user_id: str,
    business_id: str,
    sheet_id: Optional[str] = None,
) -> Dict[str, Any]:
    mb = compute_market_basket(db, business_id, sheet_id=sheet_id, max_rules=10)
    if not mb.get("available") or not mb.get("rules"):
        return {
            "ai_status": "no_data",
            "provider": None,
            "model": None,
            "headline": "Not enough basket data yet",
            "narrative": mb.get("reason") or "No strong product combinations found.",
            "tips": [],
        }

    resolved = resolve_active_provider(db, user_id)
    if not resolved:
        return {
            "ai_status": "unconfigured",
            "provider": None,
            "model": None,
            "headline": f"Top Pairing: {mb['rules'][0]['product_a']} + {mb['rules'][0]['product_b']}",
            "narrative": mb["default_narrative"],
            "tips": [s["recommended_action"] for s in mb["smart_suggestions"][:3]],
        }

    import json
    sys_prompt = """You are a friendly retail merchandising advisor writing for a non-technical supermarket or store owner.
Given ONLY real calculated Market Basket Analysis rules (product names, support %, confidence %, lift, basket counts):
1. NEVER invent product names, numbers, or guaranteed revenue claims.
2. Explain the top 2–3 product purchasing patterns in simple, warm, everyday English.
3. Return 2–3 practical, testable store placement or bundle tips.
Respond STRICTLY with valid JSON:
{
  "headline": "<short catchy headline citing the top real product pair>",
  "narrative": "<2-3 simple sentences citing exact real numbers>",
  "tips": ["<practical tip 1>", "<practical tip 2>"]
}"""
    payload = {
        "source": mb["source"],
        "total_transactions": mb["total_transactions"],
        "top_pairs": [
            {
                "product_a": r["product_a"],
                "product_b": r["product_b"],
                "support_pct": r["support_pct"],
                "confidence_pct": r["confidence_pct"],
                "lift": r["lift"],
                "together_count": r["together_count"],
                "category_a": r.get("category_a"),
                "category_b": r.get("category_b"),
            }
            for r in mb["rules"][:5]
        ],
    }

    try:
        res = run_structured_json(resolved, sys_prompt, json.dumps(payload, default=str), temperature=0.25, max_tokens=700)
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business_id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="basket_insight",
            latency_ms=res["latency_ms"],
            prompt_tokens=res["prompt_tokens"],
            completion_tokens=res["completion_tokens"],
            success=True,
        )
        d = res["data"] if isinstance(res["data"], dict) else {}
        return {
            "ai_status": "ok",
            "provider": res["provider"],
            "model": res["model"],
            "latency_ms": res["latency_ms"],
            "headline": str(d.get("headline") or f"Top Pairing: {mb['rules'][0]['product_a']} + {mb['rules'][0]['product_b']}"),
            "narrative": str(d.get("narrative") or mb["default_narrative"]),
            "tips": [str(t) for t in (d.get("tips") or [])][:4],
        }
    except Exception as exc:
        err = str(exc)
        if resolved.api_key and resolved.api_key in err:
            err = err.replace(resolved.api_key, "[REDACTED]")
        log_ai_usage(
            db=db,
            user_id=user_id,
            business_id=business_id,
            provider=resolved.provider,
            model=resolved.model,
            task_type="basket_insight",
            latency_ms=0,
            success=False,
            error_message=err,
        )
        return {
            "ai_status": "error",
            "provider": resolved.provider,
            "model": resolved.model,
            "headline": f"Top Pairing: {mb['rules'][0]['product_a']} + {mb['rules'][0]['product_b']}",
            "narrative": mb["default_narrative"],
            "tips": [s["recommended_action"] for s in mb["smart_suggestions"][:3]],
            "error": err[:220],
        }


def get_combination_detail(
    db: Session,
    business_id: str,
    product_a: str,
    product_b: str,
    sheet_id: Optional[str] = None,
) -> Dict[str, Any]:
    mb = compute_market_basket(
        db, business_id, sheet_id=sheet_id, min_support=0.001, min_confidence=0.01, min_lift=0.5, max_rules=300
    )
    if not mb.get("available"):
        return {"found": False, "reason": mb.get("reason")}

    pa, pb = product_a.strip(), product_b.strip()
    matched = next(
        (
            r for r in mb["rules"]
            if (r["product_a"] == pa and r["product_b"] == pb)
            or (r["product_a"] == pb and r["product_b"] == pa)
            or (r["product_a_key"] == pa and r["product_b_key"] == pb)
        ),
        None,
    )
    if not matched:
        return {"found": False, "reason": f"No tracked basket pair found for '{pa}' and '{pb}'."}

    related = [
        r for r in mb["rules"]
        if r["id"] != matched["id"]
        and (r["product_a"] in (matched["product_a"], matched["product_b"]) or r["product_b"] in (matched["product_a"], matched["product_b"]))
    ][:6]

    return {
        "found": True,
        "source": mb["source"],
        "total_transactions": mb["total_transactions"],
        "combination": matched,
        "statistical_explanation": (
            f"Out of {mb['total_transactions']:,} transactions, {matched['product_a']} and {matched['product_b']} "
            f"appeared together in {matched['together_count']:,} basket(s) ({matched['support_pct']}% support). "
            f"When a customer buys {matched['product_a']}, {matched['confidence_pct']}% also add {matched['product_b']}. "
            f"A Lift of {matched['lift']}× means this combination happens {matched['lift']}× more often than independent chance."
        ),
        "merchandising_actions": [
            f"Place {matched['product_b']} next to {matched['product_a']} for easier discovery.",
            f"Test a limited-time {matched['product_a']} + {matched['product_b']} bundle promotion.",
            f"Recommend {matched['product_b']} at checkout when {matched['product_a']} is purchased.",
        ],
        "related_combinations": related,
    }
