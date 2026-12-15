"""Provider directory filtering and affordable worsening-care recommendations."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from healthcare.models import ProviderItem


def row_to_provider(row: sqlite3.Row) -> ProviderItem:
    """Convert a SQLite providers row into a ProviderItem model."""
    return ProviderItem(
        provider_id=row["provider_id"],
        name=row["name"],
        category=row["category"],
        city=row["city"],
        address=row["address"],
        fee_inr=int(row["fee_inr"]),
        fee_tier=row["fee_tier"],
        next_available_days=int(row["next_available_days"]),
        available_slots=json.loads(row["available_slots_json"]),
        consultation_modes=json.loads(row["consultation_modes_json"]),
        languages=json.loads(row["languages_json"]),
        specialties=json.loads(row["specialties_json"]),
        emergency_capable=bool(row["emergency_capable"]),
        accepting_new_patients=bool(row["accepting_new_patients"]),
        is_simulated=bool(row["is_simulated"]),
        simulated_disclaimer=row["simulated_disclaimer"],
    )


def query_providers(
    conn: sqlite3.Connection,
    *,
    category: str | None = None,
    max_fee: int | None = None,
    max_wait_days: int | None = None,
    city: str | None = None,
    language: str | None = None,
    mode: str | None = None,
    q: str | None = None,
    accepting_only: bool = True,
) -> list[ProviderItem]:
    """Query providers with budget, availability, location, language, and mode filters."""
    sql = "SELECT * FROM providers WHERE 1=1"
    params: list[Any] = []

    if category:
        sql += " AND category = ?"
        params.append(category.strip().lower())
    if max_fee is not None:
        sql += " AND fee_inr <= ?"
        params.append(max_fee)
    if max_wait_days is not None:
        sql += " AND next_available_days <= ?"
        params.append(max_wait_days)
    if city:
        sql += " AND LOWER(city) LIKE ?"
        params.append(f"%{city.strip().lower()}%")
    if accepting_only:
        sql += " AND accepting_new_patients = 1"

    sql += " ORDER BY fee_inr ASC, next_available_days ASC, name ASC"
    rows = conn.execute(sql, params).fetchall()
    items = [row_to_provider(r) for r in rows]

    if language:
        lang = language.strip().lower()
        items = [p for p in items if any(lang == l.lower() for l in p.languages)]
    if mode:
        m = mode.strip().lower()
        items = [p for p in items if any(m == cm.lower() for cm in p.consultation_modes)]
    if q:
        needle = q.strip().lower()
        items = [
            p
            for p in items
            if needle in p.name.lower()
            or needle in p.city.lower()
            or any(needle in s.lower() for s in p.specialties)
        ]

    return items


def get_provider(conn: sqlite3.Connection, provider_id: str) -> ProviderItem | None:
    """Fetch a single provider by ID."""
    row = conn.execute(
        "SELECT * FROM providers WHERE provider_id = ?",
        (provider_id,),
    ).fetchone()
    return row_to_provider(row) if row else None


def recommend_affordable_alternatives(
    conn: sqlite3.Connection,
    *,
    exclude_provider_id: str | None = None,
    current_wait_days: int | None = None,
    budget_max_inr: int | None = None,
    limit: int = 3,
) -> list[ProviderItem]:
    """Return low-cost, earlier-available govt/NGO/medical-college care alternatives."""
    fee_cap = 250 if budget_max_inr is None else min(budget_max_inr, 250)
    rows = conn.execute(
        """
        SELECT * FROM providers
        WHERE accepting_new_patients = 1
          AND category IN ('government_hospital', 'ngo', 'medical_college')
          AND fee_inr <= ?
        ORDER BY next_available_days ASC, fee_inr ASC
        """,
        (max(fee_cap, 0),),
    ).fetchall()

    candidates = [
        row_to_provider(r)
        for r in rows
        if r["provider_id"] != exclude_provider_id
    ]
    if current_wait_days is not None:
        faster = [c for c in candidates if c.next_available_days <= current_wait_days]
        if faster:
            candidates = faster

    return candidates[:limit]
