"""Activity Check (AC) business logic."""

from typing import Optional, List, Dict, Any
from datetime import date, datetime
from sqlalchemy import func
from sqlmodel import select, Session

from database.engine import db_session
from database.models import Member
from utils.tenant_context import get_tenant_id
from database.ac_constants import (
    ACTIVITY_TYPES,
    AC_QUOTAS,
)
from database.ac_models import (
    ACPeriod,
    ACExemption,
    ActivityEntry,
    InactivityNotice,
    MonthlyActivityEntry,
    ActivityType,
    RankQuota,
    Title,
    TitleAward,
    get_month_key,
    _get_periods_in_group,
    get_hwtm_winner,
    get_leggionary_winner,
    get_monthly_activity_counts,
    get_scout_winner,
    get_taskmaster_winner,
)


def _resolve_tenant_id(tenant_id: Optional[int] = None) -> int:
    """Resolve explicit tenant_id or active request context tenant_id."""
    if tenant_id is not None:
        return int(tenant_id)
    return int(get_tenant_id() or 1)


def get_activity_types_map(tenant_id: Optional[int] = None) -> dict:
    """Return dict of {name: {'points': float, 'limited': bool, 'description': str}} from DB with constants fallback."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    try:
        session = db_session()
        db_types = session.exec(
            select(ActivityType).where(
                ActivityType.tenant_id == effective_tenant,
                ActivityType.is_active == True,
            )
        ).all()
        if db_types:
            return {
                a.name: {
                    'points': a.points,
                    'limited': a.is_limited,
                    'description': a.description or '',
                }
                for a in db_types
            }
    except Exception:
        pass
    return ACTIVITY_TYPES


def get_rank_quotas_map(tenant_id: Optional[int] = None) -> dict:
    """Return dict of {rank_name: required_points} from DB with constants fallback."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    try:
        session = db_session()
        db_quotas = session.exec(
            select(RankQuota).where(RankQuota.tenant_id == effective_tenant)
        ).all()
        if db_quotas:
            return {q.rank_name: q.required_points for q in db_quotas}
    except Exception:
        pass
    return AC_QUOTAS


def get_member_quota(rank: str, tenant_id: Optional[int] = None) -> float:
    """Get AC quota for a member's rank."""
    quotas = get_rank_quotas_map(tenant_id)
    for r_name, pts in quotas.items():
        if r_name.lower() == (rank or '').lower():
            return pts
    return 0.0


def get_activity_points(activity_type: str, tenant_id: Optional[int] = None) -> float:
    """Get point value for an activity type."""
    types_map = get_activity_types_map(tenant_id)
    for name, data in types_map.items():
        if name.lower() == (activity_type or '').lower():
            return data.get('points', 0.0)
    return 0.0


def is_limited_activity(activity_type: str, tenant_id: Optional[int] = None) -> bool:
    """Check if activity type is limited to 1 per cycle."""
    types_map = get_activity_types_map(tenant_id)
    for name, data in types_map.items():
        if name.lower() == (activity_type or '').lower():
            return data.get('limited', False)
    return False


# -- Dynamic Activity Types & Rank Quotas Management -------------------------

def get_all_activity_types(tenant_id: Optional[int] = None, include_inactive: bool = True) -> list:
    """Return all ActivityType objects for a tenant, ordered by name."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    stmt = select(ActivityType).where(ActivityType.tenant_id == effective_tenant)
    if not include_inactive:
        stmt = stmt.where(ActivityType.is_active == True)
    return session.exec(stmt.order_by(ActivityType.name)).all()


def create_activity_type(
    name: str,
    points: float,
    is_limited: bool = False,
    description: str = "",
    tenant_id: Optional[int] = None,
) -> dict:
    """Create a new activity type."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    name = (name or "").strip()
    if not name:
        return {"success": False, "error": "Name is required"}

    session = db_session()
    existing = session.exec(
        select(ActivityType).where(
            ActivityType.tenant_id == effective_tenant,
            func.lower(ActivityType.name) == name.lower(),
        )
    ).first()
    if existing:
        return {"success": False, "error": f"Activity '{name}' already exists"}

    new_type = ActivityType(
        tenant_id=effective_tenant,
        name=name,
        points=float(points),
        is_limited=bool(is_limited),
        description=description.strip() if description else None,
        is_active=True,
    )
    session.add(new_type)
    session.commit()
    session.refresh(new_type)
    return {"success": True, "activity_type": new_type}


def update_activity_type(
    activity_type_id: int,
    name: str,
    points: float,
    is_limited: bool,
    description: str,
    is_active: bool = True,
    tenant_id: Optional[int] = None,
) -> dict:
    """Update an existing activity type (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    name = (name or "").strip()
    if not name:
        return {"success": False, "error": "Name is required"}

    session = db_session()
    act = session.exec(
        select(ActivityType).where(
            ActivityType.id == activity_type_id,
            ActivityType.tenant_id == effective_tenant,
        )
    ).first()
    if not act:
        return {"success": False, "error": "Activity type not found"}

    conflict = session.exec(
        select(ActivityType).where(
            ActivityType.tenant_id == act.tenant_id,
            func.lower(ActivityType.name) == name.lower(),
            ActivityType.id != activity_type_id,
        )
    ).first()
    if conflict:
        return {"success": False, "error": f"Another activity named '{name}' already exists"}

    act.name = name
    act.points = float(points)
    act.is_limited = bool(is_limited)
    act.description = description.strip() if description else None
    act.is_active = bool(is_active)
    session.add(act)
    session.commit()
    session.refresh(act)
    return {"success": True, "activity_type": act}


def delete_activity_type(activity_type_id: int, tenant_id: Optional[int] = None) -> dict:
    """Delete an activity type (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    act = session.exec(
        select(ActivityType).where(
            ActivityType.id == activity_type_id,
            ActivityType.tenant_id == effective_tenant,
        )
    ).first()
    if not act:
        return {"success": False, "error": "Activity type not found"}

    session.delete(act)
    session.commit()
    return {"success": True}


def get_all_rank_quotas(tenant_id: Optional[int] = None) -> list:
    """Return all RankQuota objects for a tenant, sorted by quota points descending."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    return session.exec(
        select(RankQuota)
        .where(RankQuota.tenant_id == effective_tenant)
        .order_by(RankQuota.required_points.desc(), RankQuota.rank_name)
    ).all()


def create_rank_quota(
    rank_name: str,
    required_points: float,
    tenant_id: Optional[int] = None,
) -> dict:
    """Create a new rank quota requirement."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    rank_name = (rank_name or "").strip()
    if not rank_name:
        return {"success": False, "error": "Rank name is required"}

    session = db_session()
    existing = session.exec(
        select(RankQuota).where(
            RankQuota.tenant_id == effective_tenant,
            func.lower(RankQuota.rank_name) == rank_name.lower(),
        )
    ).first()
    if existing:
        return {"success": False, "error": f"Quota for rank '{rank_name}' already exists"}

    new_quota = RankQuota(
        tenant_id=effective_tenant,
        rank_name=rank_name,
        required_points=float(required_points),
    )
    session.add(new_quota)
    session.commit()
    session.refresh(new_quota)
    return {"success": True, "quota": new_quota}


def update_rank_quota(
    quota_id: int,
    rank_name: str,
    required_points: float,
    tenant_id: Optional[int] = None,
) -> dict:
    """Update an existing rank quota requirement (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    rank_name = (rank_name or "").strip()
    if not rank_name:
        return {"success": False, "error": "Rank name is required"}

    session = db_session()
    quota = session.exec(
        select(RankQuota).where(
            RankQuota.id == quota_id,
            RankQuota.tenant_id == effective_tenant,
        )
    ).first()
    if not quota:
        return {"success": False, "error": "Rank quota not found"}

    conflict = session.exec(
        select(RankQuota).where(
            RankQuota.tenant_id == quota.tenant_id,
            func.lower(RankQuota.rank_name) == rank_name.lower(),
            RankQuota.id != quota_id,
        )
    ).first()
    if conflict:
        return {"success": False, "error": f"Another quota for rank '{rank_name}' already exists"}

    quota.rank_name = rank_name
    quota.required_points = float(required_points)
    quota.updated_at = datetime.utcnow()
    session.add(quota)
    session.commit()
    session.refresh(quota)
    return {"success": True, "quota": quota}


def delete_rank_quota(quota_id: int, tenant_id: Optional[int] = None) -> dict:
    """Delete a rank quota requirement (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    quota = session.exec(
        select(RankQuota).where(
            RankQuota.id == quota_id,
            RankQuota.tenant_id == effective_tenant,
        )
    ).first()
    if not quota:
        return {"success": False, "error": "Rank quota not found"}

    session.delete(quota)
    session.commit()
    return {"success": True}


# -- Dynamic Titles & Accolades Management -----------------------------------

def get_all_titles(tenant_id: Optional[int] = None, include_inactive: bool = True) -> list:
    """Return all Title objects for a tenant, sorted by name."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    stmt = select(Title).where(Title.tenant_id == effective_tenant)
    if not include_inactive:
        stmt = stmt.where(Title.is_active == True)
    return session.exec(stmt.order_by(Title.period_type.desc(), Title.name)).all()


def create_title(
    name: str,
    activity_required: str,
    quantity_required: int = 5,
    description: str = "",
    period_type: str = "monthly",
    tenant_id: Optional[int] = None,
) -> dict:
    """Create a new title reward definition."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    name = (name or "").strip()
    activity_required = (activity_required or "").strip()
    if not name:
        return {"success": False, "error": "Title name is required"}
    if not activity_required:
        return {"success": False, "error": "Activity requirement is required"}

    try:
        qty = int(quantity_required)
        if qty < 1:
            qty = 1
    except (ValueError, TypeError):
        qty = 5

    session = db_session()
    existing = session.exec(
        select(Title).where(
            Title.tenant_id == effective_tenant,
            func.lower(Title.name) == name.lower(),
        )
    ).first()
    if existing:
        return {"success": False, "error": f"Title '{name}' already exists in this sector"}

    new_title = Title(
        tenant_id=effective_tenant,
        name=name,
        description=description.strip() if description else None,
        activity_required=activity_required,
        quantity_required=qty,
        period_type=period_type if period_type in ["monthly", "cycle"] else "monthly",
        is_active=True,
    )
    session.add(new_title)
    session.commit()
    session.refresh(new_title)
    return {"success": True, "title": new_title}


def update_title(
    title_id: int,
    name: str,
    activity_required: str,
    quantity_required: int,
    description: str = "",
    period_type: str = "monthly",
    is_active: bool = True,
    tenant_id: Optional[int] = None,
) -> dict:
    """Update an existing title reward definition (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    name = (name or "").strip()
    activity_required = (activity_required or "").strip()
    if not name:
        return {"success": False, "error": "Title name is required"}
    if not activity_required:
        return {"success": False, "error": "Activity requirement is required"}

    try:
        qty = int(quantity_required)
        if qty < 1:
            qty = 1
    except (ValueError, TypeError):
        qty = 5

    session = db_session()
    title = session.exec(
        select(Title).where(
            Title.id == title_id,
            Title.tenant_id == effective_tenant,
        )
    ).first()
    if not title:
        return {"success": False, "error": "Title not found"}

    conflict = session.exec(
        select(Title).where(
            Title.tenant_id == title.tenant_id,
            func.lower(Title.name) == name.lower(),
            Title.id != title_id,
        )
    ).first()
    if conflict:
        return {"success": False, "error": f"Another title named '{name}' already exists in this sector"}

    title.name = name
    title.description = description.strip() if description else None
    title.activity_required = activity_required
    title.quantity_required = qty
    title.period_type = period_type if period_type in ["monthly", "cycle"] else "monthly"
    title.is_active = bool(is_active)
    title.updated_at = datetime.utcnow()

    session.add(title)
    session.commit()
    session.refresh(title)
    return {"success": True, "title": title}


def delete_title(title_id: int, tenant_id: Optional[int] = None) -> dict:
    """Delete a title definition (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    title = session.exec(
        select(Title).where(
            Title.id == title_id,
            Title.tenant_id == effective_tenant,
        )
    ).first()
    if not title:
        return {"success": False, "error": "Title not found"}

    session.delete(title)
    session.commit()
    return {"success": True}




# Hardcoded rank order for AC tables: lower number = displayed first (top of table)
RANK_ORDER = {
    'prospect':      1,
    'commander':     2,
    'marshal':       3,
    'general':       4,
    'chief general': 5,
}


def _rank_sort_key(rank_str):
    """Return a numeric sort key for a rank string (case-insensitive). Unknown ranks go last."""
    return RANK_ORDER.get((rank_str or '').lower(), 99)


def get_active_period():
    """Return the latest active AC period (ordered newest start_date first), or None."""
    return db_session().exec(
        select(ACPeriod)
        .filter_by(is_active=True)
        .order_by(ACPeriod.start_date.desc(), ACPeriod.id.desc())
    ).first()


def members_with_quota_query(tenant_id: Optional[int] = None):
    """Return a query for active members that have an AC quota (excludes top ranks)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    quotas = get_rank_quotas_map(effective_tenant)
    allowed = [
        r.lower()
        for r, q in quotas.items()
        if q and q > 0
    ]
    return db_session().query(Member).filter(
        Member.tenant_id == effective_tenant,
        Member.is_active == True,
        func.lower(Member.current_rank).in_(allowed),
    ).order_by(Member.discord_username)


def get_members_with_quota(tenant_id: Optional[int] = None):
    """Return all active members subject to AC quotas."""
    return members_with_quota_query(tenant_id=tenant_id).all()


def get_activity_stats(period):
    """Aggregate activity counts and points by type for a period."""
    rows = db_session().query(
        ActivityEntry.activity_type,
        func.count(ActivityEntry.id).label('count'),
        func.sum(ActivityEntry.points).label('total_points'),
    ).filter_by(ac_period_id=period.id).group_by(ActivityEntry.activity_type).all()

    return {
        activity_type: {
            'count': count,
            'total_points': float(total_points or 0),
        }
        for activity_type, count, total_points in rows
    }


def build_member_progress(period):
    """
    Build per-member AC progress for a period.
    Used by the HCT dashboard and public AC progress page.
    """
    member_progress = []

    for member in get_members_with_quota():
        quota = get_member_quota(member.current_rank) or 0
        if not quota:
            continue

        member_activities = db_session().query(
            ActivityEntry.activity_type,
            func.count(ActivityEntry.id),
            func.sum(ActivityEntry.points),
        ).filter_by(
            member_id=member.id,
            ac_period_id=period.id,
        ).group_by(ActivityEntry.activity_type).all()

        activity_summary = {
            activity_type: {'count': count, 'points': float(points or 0)}
            for activity_type, count, points in member_activities
        }

        total_points = sum(stat['points'] for stat in activity_summary.values())

        ia_notice = db_session().query(InactivityNotice).filter_by(
            member_id=member.id,
            ac_period_id=period.id,
        ).first()

        exemption = db_session().query(ACExemption).filter_by(
            member_id=member.id,
            ac_period_id=period.id,
        ).first()

        if exemption:
            status = 'Exempt'
            pct = 100.0
        elif ia_notice:
            status = 'Protected (IA)'
            pct = 100.0
        elif total_points >= quota:
            status = 'Passed'
            pct = min(100.0, (total_points / quota) * 100.0) if quota > 0 else 0.0
        else:
            status = 'In Progress'
            pct = min(100.0, (total_points / quota) * 100.0) if quota > 0 else 0.0

        member_progress.append({
            'member': member,
            'quota': quota,
            'points': total_points,
            'percentage': pct,
            'status': status,
            'is_protected': bool(ia_notice),
            'is_exempt': bool(exemption),
            'activity_summary': activity_summary,
        })

    member_progress.sort(
        key=lambda x: (
            _rank_sort_key(x['member'].current_rank),
            x['member'].discord_username.lower(),
        )
    )
    return member_progress


def _matches_activity_requirement(entry_act_type: str, req: str) -> bool:
    """Case-insensitive matcher for title activity requirements including exact presets."""
    t = (entry_act_type or "").strip().lower()
    r = (req or "").strip().lower()
    if r in ("all", "all activities", "all activities (combined)", "any"):
        return True
    if r in (
        "events",
        "all events",
        "events (training + raid + patrol)",
        "training + raid + patrol",
    ):
        return t in ("training", "raid", "patrol")
    if r in ("raids + patrols", "raid + patrol"):
        return t in ("raid", "patrol")
    return t == r


def _month_date_bounds(month_key: str):
    """Return (start_dt, next_month_start_dt) for a 'YYYY-MM' string."""
    year_s, month_s = month_key.split("-")
    year, month = int(year_s), int(month_s)
    start_dt = datetime(year, month, 1)
    if month == 12:
        end_dt = datetime(year + 1, 1, 1)
    else:
        end_dt = datetime(year, month + 1, 1)
    return start_dt, end_dt


def get_available_title_months(tenant_id: Optional[int] = None, current_period=None) -> list:
    """Return distinct 'YYYY-MM' keys (newest first) from monthly entries, awards, and periods."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    months = set()

    # Always include current calendar month and active period start month
    months.add(get_month_key(datetime.utcnow()))
    if current_period and getattr(current_period, "start_date", None):
        months.add(get_month_key(current_period.start_date))

    # Distinct months from MonthlyActivityEntry
    m_rows = session.exec(
        select(MonthlyActivityEntry.month_key, MonthlyActivityEntry.activity_date).where(
            MonthlyActivityEntry.tenant_id == effective_tenant
        )
    ).all()
    for mk, ad in m_rows:
        if mk:
            months.add(mk)
        elif ad:
            months.add(get_month_key(ad))

    # Distinct months from TitleAward
    a_rows = session.exec(
        select(TitleAward.month_key).where(TitleAward.tenant_id == effective_tenant)
    ).all()
    for mk in a_rows:
        if mk:
            months.add(mk)

    # Distinct months from ACPeriod
    p_rows = session.exec(
        select(ACPeriod.start_date).where(ACPeriod.tenant_id == effective_tenant)
    ).all()
    for sd in p_rows:
        if sd:
            months.add(get_month_key(sd))

    return sorted(months, reverse=True)


def get_latest_title_month(tenant_id: Optional[int] = None, current_period=None) -> str:
    """Return the newest (TOP 1) calendar month key 'YYYY-MM' ordered by date descending."""
    months = get_available_title_months(tenant_id=tenant_id, current_period=current_period)
    return months[0] if months else get_month_key(datetime.utcnow())


def ensure_default_titles_for_tenant(tenant_id: int, session: Optional[Session] = None):
    """Seed standard sector titles for tenant 1 if no titles exist yet."""
    if session is None:
        session = db_session()
    existing = session.exec(select(Title).where(Title.tenant_id == tenant_id)).first()
    if not existing and tenant_id == 1:
        default_titles = [
            Title(
                tenant_id=1,
                name="Host with the Most",
                activity_required="Events (Training + Raid + Patrol)",
                quantity_required=5,
                period_type="cycle",
                description="5+ events hosted (Training + Raid + Patrol)",
                is_active=True,
            ),
            Title(
                tenant_id=1,
                name="Legionnaire",
                activity_required="Raids + Patrols",
                quantity_required=5,
                period_type="monthly",
                description="5+ raids and patrols hosted across month",
                is_active=True,
            ),
            Title(
                tenant_id=1,
                name="Scout",
                activity_required="Tryout",
                quantity_required=5,
                period_type="monthly",
                description="5+ tryouts hosted across month",
                is_active=True,
            ),
            Title(
                tenant_id=1,
                name="Taskmaster",
                activity_required="Mission",
                quantity_required=5,
                period_type="monthly",
                description="5+ missions posted across month",
                is_active=True,
            ),
        ]
        session.add_all(default_titles)
        session.commit()


def calculate_title_rewards(
    all_activities=None,
    period=None,
    *,
    month_key: Optional[str] = None,
    tenant_id: Optional[int] = None,
    top_n: int = 5,
):
    """
    Calculate title reward standings, ties, top-N leaderboards, and persisted awards
    using calendar YYYY-MM monthly buckets (multi-tenant safe).
    """
    titles = {}
    session = db_session()
    effective_tenant = _resolve_tenant_id(tenant_id or (getattr(period, "tenant_id", None) if period else None))

    # Ensure default titles exist in DB for Taskforce (Tenant 1)
    ensure_default_titles_for_tenant(effective_tenant, session)

    title_defs = session.exec(
        select(Title)
        .where(Title.tenant_id == effective_tenant, Title.is_active == True)
        .order_by(Title.period_type.desc(), Title.name)
    ).all()

    if not title_defs:
        return titles

    target_month = month_key or get_latest_title_month(tenant_id=effective_tenant, current_period=period)
    m_start, m_end = _month_date_bounds(target_month)

    # Batch-load all active members for this tenant once (excludes inactive members & avoids N+1)
    active_members = session.exec(
        select(Member).where(Member.tenant_id == effective_tenant, Member.is_active == True)
    ).all()
    active_member_map = {m.id: m for m in active_members}

    # Batch-load monthly entries for target_month (matching month_key OR legacy rows by activity_date)
    all_tenant_monthly = session.exec(
        select(MonthlyActivityEntry).where(MonthlyActivityEntry.tenant_id == effective_tenant)
    ).all()
    monthly_entries = [
        e for e in all_tenant_monthly
        if (e.month_key == target_month)
        or (not e.month_key and e.activity_date and m_start <= e.activity_date < m_end)
    ]

    # Batch-load cycle entries for the active/selected period
    cycle_entries = []
    if period:
        cycle_entries = session.exec(
            select(ActivityEntry).where(
                ActivityEntry.tenant_id == effective_tenant,
                ActivityEntry.ac_period_id == period.id,
            )
        ).all()
        if not cycle_entries:
            cycle_entries = [e for e in all_tenant_monthly if e.ac_period_id == period.id]

    # Batch-load active TitleAward records for this month (or period)
    existing_awards = session.exec(
        select(TitleAward).where(
            TitleAward.tenant_id == effective_tenant,
            TitleAward.month_key == target_month,
            TitleAward.revoked_at == None,
        )
    ).all()
    awards_by_title = {}
    for aw in existing_awards:
        awards_by_title.setdefault(aw.title_id, []).append(aw)

    for title_def in title_defs:
        is_monthly = (title_def.period_type == "monthly")
        entries = monthly_entries if is_monthly else cycle_entries

        # Tally counts per active member matching criteria
        member_counts = {}
        for e in entries:
            if e.member_id not in active_member_map:
                continue
            if _matches_activity_requirement(e.activity_type, title_def.activity_required):
                member_counts[e.member_id] = member_counts.get(e.member_id, 0) + 1

        # Build deterministic sorted leaderboard (count desc, username asc)
        ranked = sorted(
            member_counts.items(),
            key=lambda kv: (
                -kv[1],
                (active_member_map[kv[0]].discord_username or active_member_map[kv[0]].roblox_username or "").lower(),
            ),
        )

        leaderboard = []
        for idx, (m_id, cnt) in enumerate(ranked[:top_n], start=1):
            mem = active_member_map[m_id]
            display = mem.discord_username or mem.roblox_username or f"Member #{m_id}"
            leaderboard.append({
                "position": idx,
                "member_id": m_id,
                "member_name": display,
                "rank": mem.current_rank,
                "count": cnt,
                "qualified": cnt >= title_def.quantity_required,
                "pct": min(100, int(round((cnt / title_def.quantity_required) * 100))) if title_def.quantity_required > 0 else 100,
            })

        max_count = ranked[0][1] if ranked else 0
        tied_leaders = [
            {
                "member_id": m_id,
                "member_name": active_member_map[m_id].discord_username or active_member_map[m_id].roblox_username or f"Member #{m_id}",
                "rank": active_member_map[m_id].current_rank,
                "count": cnt,
            }
            for m_id, cnt in ranked
            if cnt == max_count and max_count > 0
        ]

        is_qualified = max_count >= title_def.quantity_required and max_count > 0
        if tied_leaders:
            winner_name = ", ".join(l["member_name"] for l in tied_leaders)
            top_member_id = tied_leaders[0]["member_id"]
        else:
            winner_name = "No participants"
            top_member_id = None

        req_label = f"{title_def.quantity_required}+ {title_def.activity_required}"
        if title_def.description:
            req_label += f" ({title_def.description})"
        if is_monthly:
            req_label += f" [{target_month}]"

        title_awards_list = awards_by_title.get(title_def.id, [])
        if not is_monthly and period:
            title_awards_list = [a for a in title_awards_list if a.ac_period_id == period.id]

        awarded_member_ids = {a.member_id for a in title_awards_list}

        titles[title_def.name] = {
            "title_id": title_def.id,
            "winner": winner_name,
            "winner_member_id": top_member_id,
            "tied_leaders": tied_leaders,
            "is_tie": len(tied_leaders) > 1,
            "leaderboard": leaderboard,
            "count": max_count,
            "requirement": req_label,
            "period_award": not is_monthly,
            "is_monthly": is_monthly,
            "month_key": target_month,
            "qualified": is_qualified,
            "has_participants": max_count > 0,
            "quantity_required": title_def.quantity_required,
            "activity_required": title_def.activity_required,
            "description": title_def.description or "",
            "progress_pct": min(100, int(round((max_count / title_def.quantity_required) * 100))) if title_def.quantity_required > 0 else 100,
            "is_awarded": bool(title_awards_list),
            "awarded_member_ids": list(awarded_member_ids),
            "awards": [a.to_dict() for a in title_awards_list],
        }

    return titles


def award_title(
    title_id: int,
    member_id: int,
    month_key: str,
    achieved_count: int = 0,
    *,
    awarded_by: str = "HC Team",
    ac_period_id: Optional[int] = None,
    notes: Optional[str] = None,
    tenant_id: Optional[int] = None,
) -> dict:
    """Persist an awarded title to TitleAward (idempotent per member/title/month)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()

    title_def = session.exec(
        select(Title).where(Title.id == title_id, Title.tenant_id == effective_tenant)
    ).first()
    if not title_def:
        return {"success": False, "error": "Title definition not found"}

    member = session.exec(
        select(Member).where(Member.id == member_id, Member.tenant_id == effective_tenant)
    ).first()
    if not member:
        return {"success": False, "error": "Member not found"}

    stmt = select(TitleAward).where(
        TitleAward.tenant_id == effective_tenant,
        TitleAward.title_id == title_def.id,
        TitleAward.member_id == member.id,
        TitleAward.month_key == month_key,
        TitleAward.revoked_at == None,
    )
    if title_def.period_type == "cycle" and ac_period_id:
        stmt = stmt.where(TitleAward.ac_period_id == ac_period_id)
    existing = session.exec(stmt).first()
    if existing:
        return {"success": True, "already_awarded": True, "award": existing}

    member_name = member.discord_username or member.roblox_username or f"Member #{member.id}"
    award = TitleAward(
        tenant_id=effective_tenant,
        title_id=title_def.id,
        title_name=title_def.name,
        member_id=member.id,
        member_name=member_name,
        period_type=title_def.period_type,
        month_key=month_key,
        ac_period_id=ac_period_id if title_def.period_type == "cycle" else ac_period_id,
        achieved_count=int(achieved_count or 0),
        awarded_by=awarded_by or "HC Team",
        notes=notes.strip() if notes else None,
    )
    session.add(award)
    session.commit()
    session.refresh(award)
    return {"success": True, "already_awarded": False, "award": award}


def award_all_eligible_titles(
    period=None,
    month_key: Optional[str] = None,
    awarded_by: str = "HC Team",
    tenant_id: Optional[int] = None,
) -> dict:
    """Award every currently qualified leader (including tied leaders) for the month/cycle."""
    effective_tenant = _resolve_tenant_id(tenant_id or (getattr(period, "tenant_id", None) if period else None))
    target_month = month_key or get_latest_title_month(tenant_id=effective_tenant, current_period=period)
    standings = calculate_title_rewards(period=period, month_key=target_month, tenant_id=effective_tenant)
    created = 0
    skipped = 0

    for _, info in standings.items():
        if not info.get("qualified"):
            continue
        for leader in info.get("tied_leaders", []):
            res = award_title(
                title_id=info["title_id"],
                member_id=leader["member_id"],
                month_key=target_month,
                achieved_count=leader["count"],
                awarded_by=awarded_by,
                ac_period_id=period.id if period else None,
                tenant_id=effective_tenant,
            )
            if res.get("success"):
                if res.get("already_awarded"):
                    skipped += 1
                else:
                    created += 1

    return {"success": True, "awarded": created, "skipped": skipped, "month_key": target_month}


def revoke_title_award(award_id: int, tenant_id: Optional[int] = None) -> dict:
    """Revoke a previously persisted TitleAward (tenant-scoped soft revoke)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    award = session.exec(
        select(TitleAward).where(TitleAward.id == award_id, TitleAward.tenant_id == effective_tenant)
    ).first()
    if not award:
        return {"success": False, "error": "Title award not found"}
    award.revoked_at = datetime.utcnow()
    session.add(award)
    session.commit()
    return {"success": True, "award": award}


def get_title_awards(
    month_key: Optional[str] = None,
    include_revoked: bool = False,
    tenant_id: Optional[int] = None,
    limit: int = 100,
) -> list:
    """Fetch persisted title awards for a tenant, optionally filtered by month_key."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    stmt = select(TitleAward).where(TitleAward.tenant_id == effective_tenant)
    if month_key:
        stmt = stmt.where(TitleAward.month_key == month_key)
    if not include_revoked:
        stmt = stmt.where(TitleAward.revoked_at == None)
    stmt = stmt.order_by(TitleAward.awarded_at.desc()).limit(limit)
    return session.exec(stmt).all()


def get_member_title_awards(member_id: int, tenant_id: Optional[int] = None) -> list:
    """Fetch all active earned title awards for a specific member."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    return session.exec(
        select(TitleAward)
        .where(
            TitleAward.tenant_id == effective_tenant,
            TitleAward.member_id == member_id,
            TitleAward.revoked_at == None,
        )
        .order_by(TitleAward.month_key.desc(), TitleAward.awarded_at.desc())
    ).all()


def clear_monthly_entries_for_month(month_key: str, tenant_id: Optional[int] = None) -> int:
    """Delete MonthlyActivityEntry rows ONLY for a specific YYYY-MM month (preserves other months)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    m_start, m_end = _month_date_bounds(month_key)
    session = db_session()
    rows = session.exec(
        select(MonthlyActivityEntry).where(MonthlyActivityEntry.tenant_id == effective_tenant)
    ).all()
    to_delete = [
        r for r in rows
        if (r.month_key == month_key)
        or (not r.month_key and r.activity_date and m_start <= r.activity_date < m_end)
    ]
    for r in to_delete:
        session.delete(r)
    session.commit()
    return len(to_delete)


def export_titles_csv(titles: dict, month_key: str, awards: list) -> str:
    """Export current standings & persisted title awards as CSV text."""
    import csv
    from io import StringIO

    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Month", "Title", "Cadence", "Requirement", "Position", "Member", "Count", "Qualified", "Awarded By", "Awarded At"])

    for title_name, info in titles.items():
        cadence = "Monthly" if info.get("is_monthly") else "Cycle"
        lb = info.get("leaderboard") or []
        if lb:
            for row in lb:
                writer.writerow([
                    "Standings",
                    month_key,
                    title_name,
                    cadence,
                    info.get("requirement", ""),
                    f"#{row['position']}",
                    row["member_name"],
                    row["count"],
                    "Yes" if row["qualified"] else "No",
                    "",
                    "",
                ])
        else:
            writer.writerow([
                "Standings", month_key, title_name, cadence, info.get("requirement", ""),
                "-", "No participants", 0, "No", "", "",
            ])

    for aw in awards:
        writer.writerow([
            "Awarded",
            aw.month_key,
            aw.title_name,
            "Monthly" if aw.period_type == "monthly" else "Cycle",
            "",
            "Winner",
            aw.member_name,
            aw.achieved_count,
            "Yes",
            aw.awarded_by,
            aw.awarded_at.strftime("%Y-%m-%d %H:%M") if aw.awarded_at else "",
        ])

    return buf.getvalue()


def generate_title_discord_message(titles, period=None, month_key: Optional[str] = None, sector_name: Optional[str] = None):
    """Generate Discord announcement text for qualified title winners."""
    qualified_titles = {k: v for k, v in titles.items() if v.get("qualified", False)}

    if not qualified_titles:
        return "No title winners qualified for this tracking window (minimum requirements not met)."

    header_scope = month_key or (period.period_name if period else "Current Period")
    prefix = f"[{sector_name}] " if sector_name else ""
    message = f"🏆 **{prefix}Title Accolades — {header_scope}** 🏆\n\n"
    for title, info in qualified_titles.items():
        cadence_tag = "📅 Monthly Accolade" if info.get("is_monthly") else "⏱️ Cycle Accolade"
        tie_note = " *(Tie)*" if info.get("is_tie") else ""
        message += f"**{title}** ({cadence_tag})\n"
        message += f"👑 Winner{tie_note}: **{info['winner']}** — `{info['count']}` logged\n"
        message += f"📋 Criteria: {info['requirement']}\n\n"

    return message.strip()


def get_member_period_points(member_id, period_id):
    """Total AC points for a member in a period."""
    entries = db_session().query(ActivityEntry).filter_by(
        member_id=member_id,
        ac_period_id=period_id,
    ).all()
    return sum(entry.points for entry in entries)


def get_quota_progress(member, period):
    """Return total points, quota, and completion percentage for a member."""
    total_points = get_member_period_points(member.id, period.id)
    member_quota = get_member_quota(member.current_rank) or 0
    percentage = (total_points / member_quota * 100) if member_quota > 0 else 0
    return {
        'total_points': total_points,
        'quota': member_quota,
        'percentage': round(percentage, 2),
    }


def log_activity(
    member_id,
    activity_type,
    *,
    activity_date=None,
    description=None,
    logged_by='HC Team',
    quantity=1,
    mark_limited=False,
    period=None,
    validate_activity_type=True,
):
    """
    Log one or more AC activity entries for a member.

    Returns a dict with ``success``, optional ``error``, and result fields on success.
    """
    valid_types = get_activity_types_map()
    if validate_activity_type and activity_type not in valid_types:
        return {
            'success': False,
            'error': 'invalid_activity_type',
            'message': f'Invalid activity type "{activity_type}"',
            'valid_types': list(valid_types.keys()),
        }

    member = db_session().exec(select(Member).filter_by(id=member_id, is_active=True)).first()
    if not member:
        return {
            'success': False,
            'error': 'member_not_found',
            'message': f'Member with ID {member_id} not found',
        }

    current_period = period or get_active_period()
    if not current_period:
        return {
            'success': False,
            'error': 'no_active_period',
            'message': 'No active AC period. Please create one first.',
        }

    if activity_date is None:
        activity_date = datetime.utcnow()
    elif isinstance(activity_date, str):
        activity_date = datetime.strptime(activity_date, '%Y-%m-%d')

    points = get_activity_points(activity_type)

    quantity = int(quantity)
    if is_limited_activity(activity_type):
        quantity = 1
    quantity = max(1, min(999, quantity))

    if is_limited_activity(activity_type):
        existing = db_session().query(ActivityEntry).filter_by(
            member_id=member_id,
            ac_period_id=current_period.id,
            activity_type=activity_type,
        ).first()
        if existing:
            return {
                'success': False,
                'error': 'limited_activity_exists',
                'message': 'Limited activity already logged for this period',
            }

    is_limited = is_limited_activity(activity_type)

    tenant_id = getattr(current_period, "tenant_id", 1) or 1

    # Build all ActivityEntry objects at once, then bulk-insert for efficiency.
    activity_entries = [
        ActivityEntry(
            tenant_id=tenant_id,
            member_id=member_id,
            ac_period_id=current_period.id,
            activity_type=activity_type,
            points=points,
            description=description,
            activity_date=activity_date,
            logged_by=logged_by,
            is_limited_activity=is_limited if mark_limited else False,
        )
        for _ in range(quantity)
    ]
    session = db_session()
    for entry in activity_entries:
        session.add(entry)
    session.flush()

    # Collect the generated IDs (flush populates them).
    created_ids = [e.id for e in activity_entries]
    entry_month_key = get_month_key(activity_date)

    # Bulk-insert linked MonthlyActivityEntry rows (linked to ActivityEntry.id so mistaken redactions stay in sync)
    monthly_entries = [
        MonthlyActivityEntry(
            tenant_id=tenant_id,
            member_id=member_id,
            ac_period_id=current_period.id,
            activity_entry_id=entry.id,
            month_key=entry_month_key,
            activity_type=activity_type,
            points=points,
            description=description,
            activity_date=activity_date,
            logged_by=logged_by,
        )
        for entry in activity_entries
    ]
    session.add_all(monthly_entries)
    session.commit()

    quota_progress = get_quota_progress(member, current_period)

    return {
        'success': True,
        'activity_ids': created_ids,
        'count': quantity,
        'points': points,
        'member': member,
        'period': current_period,
        'activity_date': activity_date,
        'quota_progress': quota_progress,
    }


def toggle_ia_status(member_id, *, reason='Quick log IA', approved_by='HC Team', period=None):
    """Toggle inactivity notice for a member. Returns ``is_ia`` and a message."""
    current_period = period or get_active_period()
    if not current_period:
        return {'success': False, 'error': 'no_active_period', 'message': 'No active AC period'}

    ia_notice = db_session().query(InactivityNotice).filter_by(
        member_id=member_id,
        ac_period_id=current_period.id,
    ).first()

    if ia_notice:
        db_session().delete(ia_notice)
        db_session().commit()
        return {'success': True, 'is_ia': False, 'message': 'IA removed'}

    ia_notice = InactivityNotice(
        member_id=member_id,
        ac_period_id=current_period.id,
        start_date=current_period.start_date,
        end_date=current_period.end_date,
        reason=reason,
        approved_by=approved_by,
        protects_ac=True,
    )
    db_session().add(ia_notice)
    db_session().commit()
    return {'success': True, 'is_ia': True, 'message': 'IA set'}


def toggle_exempt_status(member_id, *, reason='Quick log exemption', approved_by='HC Team', period=None):
    """Toggle AC exemption for a member. Returns ``is_exempt`` and a message."""
    current_period = period or get_active_period()
    if not current_period:
        return {'success': False, 'error': 'no_active_period', 'message': 'No active AC period'}

    exemption = db_session().query(ACExemption).filter_by(
        member_id=member_id,
        ac_period_id=current_period.id,
    ).first()

    if exemption:
        db_session().delete(exemption)
        db_session().commit()
        return {'success': True, 'is_exempt': False, 'message': 'Exemption removed'}

    exemption = ACExemption(
        member_id=member_id,
        ac_period_id=current_period.id,
        reason=reason,
        approved_by=approved_by,
    )
    db_session().add(exemption)
    db_session().commit()
    return {'success': True, 'is_exempt': True, 'message': 'Exemption set'}


def _delete_linked_monthly_entry(session, entry: ActivityEntry) -> None:
    """Remove the matching MonthlyActivityEntry when an ActivityEntry is redacted."""
    linked = session.exec(
        select(MonthlyActivityEntry).where(
            MonthlyActivityEntry.tenant_id == entry.tenant_id,
            MonthlyActivityEntry.activity_entry_id == entry.id,
        )
    ).first()
    if linked:
        session.delete(linked)
        return
    # Legacy fallback for rows logged before activity_entry_id existed
    legacy = session.exec(
        select(MonthlyActivityEntry)
        .where(
            MonthlyActivityEntry.tenant_id == entry.tenant_id,
            MonthlyActivityEntry.member_id == entry.member_id,
            MonthlyActivityEntry.ac_period_id == entry.ac_period_id,
            MonthlyActivityEntry.activity_type == entry.activity_type,
            MonthlyActivityEntry.activity_entry_id == None,
        )
        .order_by(MonthlyActivityEntry.id.desc())
    ).first()
    if legacy:
        session.delete(legacy)


def delete_activity_entry(activity_id):
    """Delete an activity entry and synchronize its linked MonthlyActivityEntry."""
    session = db_session()
    effective_tenant = _resolve_tenant_id()
    activity = session.exec(
        select(ActivityEntry).where(
            ActivityEntry.id == activity_id,
            ActivityEntry.tenant_id == effective_tenant,
        )
    ).first()
    if not activity:
        return {
            'success': False,
            'error': 'activity_not_found',
            'message': f'Activity with ID {activity_id} not found',
        }

    member = session.exec(
        select(Member).where(Member.id == activity.member_id, Member.tenant_id == effective_tenant)
    ).first()
    activity_type = activity.activity_type
    points = activity.points
    ac_period_id = activity.ac_period_id

    _delete_linked_monthly_entry(session, activity)
    session.delete(activity)
    session.commit()

    current_period = session.exec(
        select(ACPeriod).where(ACPeriod.id == ac_period_id, ACPeriod.tenant_id == effective_tenant)
    ).first()
    if current_period and member:
        quota_progress = get_quota_progress(member, current_period)
    else:
        quota_progress = {'total_points': 0, 'quota': 0, 'percentage': 0}

    return {
        'success': True,
        'activity_id': activity_id,
        'activity_type': activity_type,
        'points': points,
        'member': member,
        'period': current_period,
        'quota_progress': quota_progress,
    }


def create_period(period_name, start_date, end_date, tenant_id: int = None):
    """Deactivate any current period for this sector and create a new AC period."""
    effective_tenant = tenant_id or get_tenant_id() or 1
    session = db_session()
    
    # Deactivate only active periods belonging to THIS sector
    active_periods = session.exec(
        select(ACPeriod).where(ACPeriod.tenant_id == effective_tenant, ACPeriod.is_active == True)
    ).all()
    for p in active_periods:
        p.is_active = False
        session.add(p)

    new_period = ACPeriod(
        tenant_id=effective_tenant,
        period_name=period_name,
        start_date=start_date,
        end_date=end_date,
        is_active=True
    )
    session.add(new_period)
    session.commit()
    session.refresh(new_period)
    return new_period


def update_period_name(period_id, period_name, tenant_id: Optional[int] = None):
    """Update the name of an AC period (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    period = db_session().exec(
        select(ACPeriod).where(ACPeriod.id == period_id, ACPeriod.tenant_id == effective_tenant)
    ).first()
    if period:
        period.period_name = period_name
        db_session().commit()
        return True
    return False


def clear_all_activities(period_id, tenant_id: Optional[int] = None):
    """Delete all activity entries for a period (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    deleted_count = (
        db_session()
        .query(ActivityEntry)
        .filter(
            ActivityEntry.ac_period_id == period_id,
            ActivityEntry.tenant_id == effective_tenant,
        )
        .delete(synchronize_session=False)
    )
    db_session().commit()
    return deleted_count


def clear_titles(period_id=None, tenant_id: Optional[int] = None):
    """Delete title tracking data (monthly activity entries). If period_id is provided, deletes for that period, otherwise for the whole tenant."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    query = db_session().query(MonthlyActivityEntry).filter(MonthlyActivityEntry.tenant_id == effective_tenant)
    if period_id is not None:
        query = query.filter(MonthlyActivityEntry.ac_period_id == period_id)
    deleted_count = query.delete(synchronize_session=False)
    db_session().commit()
    return deleted_count


def clear_all_monthly_entries(tenant_id: Optional[int] = None) -> int:
    """Delete all monthly activity entries for a tenant so they don't accumulate indefinitely."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    deleted_count = db_session().query(MonthlyActivityEntry).filter(
        MonthlyActivityEntry.tenant_id == effective_tenant
    ).delete(synchronize_session=False)
    db_session().commit()
    return deleted_count


def get_period_activities(period_id):
    """Get all activity entries for a period."""
    return db_session().exec(select(ActivityEntry).filter_by(ac_period_id=period_id)).all()


def get_quick_log_data(period_id):
    """Get activities, counts, and statuses for quick logging."""
    members_with_quota = sorted(
        get_members_with_quota(),
        key=lambda m: (_rank_sort_key(m.current_rank), m.discord_username.lower()),
    )
    member_activities = {}
    member_activity_counts = {}
    member_ia_status = {}
    member_exempt_status = {}

    for member in members_with_quota:
        recent = db_session().query(ActivityEntry).filter_by(
            member_id=member.id,
            ac_period_id=period_id
        ).order_by(ActivityEntry.activity_date.desc()).limit(3).all()
        member_activities[member.id] = recent

        counts = db_session().query(
            ActivityEntry.activity_type,
            func.count(ActivityEntry.id)
        ).filter_by(
            member_id=member.id,
            ac_period_id=period_id
        ).group_by(ActivityEntry.activity_type).all()
        member_activity_counts[member.id] = dict(counts)

        ia_notice = db_session().query(InactivityNotice).filter_by(
            member_id=member.id,
            ac_period_id=period_id
        ).first()
        member_ia_status[member.id] = bool(ia_notice)

        exemption = db_session().query(ACExemption).filter_by(
            member_id=member.id,
            ac_period_id=period_id
        ).first()
        member_exempt_status[member.id] = bool(exemption)

    return {
        'members': members_with_quota,
        'member_activities': member_activities,
        'member_activity_counts': member_activity_counts,
        'member_ia_status': member_ia_status,
        'member_exempt_status': member_exempt_status
    }


def get_member_ac_detail(member_id, period_id, tenant_id: Optional[int] = None):
    """Fetch details and aggregates of activities for a member in a period (tenant-scoped)."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    member = db_session().exec(
        select(Member).where(Member.id == member_id, Member.tenant_id == effective_tenant)
    ).first()
    if not member:
        return None

    activities = db_session().query(ActivityEntry).filter_by(
        member_id=member_id,
        ac_period_id=period_id
    ).order_by(ActivityEntry.activity_date.desc()).all()

    agg = {}
    for a in activities:
        key = (a.activity_type, a.points)
        if key not in agg:
            agg[key] = {'count': 0, 'last_date': a.activity_date}
        agg[key]['count'] += 1
        if a.activity_date and a.activity_date > agg[key]['last_date']:
            agg[key]['last_date'] = a.activity_date

    aggregated_activities = sorted(
        (
            {
                'activity_type': k[0],
                'points': k[1],
                'count': v['count'],
                'activity_date': v['last_date']
            }
            for k, v in agg.items()
        ),
        key=lambda x: x['activity_date'] or datetime.min,
        reverse=True
    )

    quota = get_member_quota(member.current_rank)
    total_points = sum(a.points for a in activities)

    return {
        'member': member,
        'activities': activities,
        'aggregated_activities': aggregated_activities,
        'quota': quota,
        'total_points': total_points
    }


def clear_member_activities(member_id, period_id=None, tenant_id: Optional[int] = None):
    """Clear all activity entries for a member and sync linked MonthlyActivityEntry rows."""
    effective_tenant = _resolve_tenant_id(tenant_id)
    session = db_session()
    stmt = select(ActivityEntry).where(
        ActivityEntry.member_id == member_id,
        ActivityEntry.tenant_id == effective_tenant,
    )
    if period_id:
        stmt = stmt.where(ActivityEntry.ac_period_id == period_id)
    entries = session.exec(stmt).all()
    for entry in entries:
        _delete_linked_monthly_entry(session, entry)
        session.delete(entry)
    session.commit()
    return len(entries)


def get_member_activities(member_id, limit=500):
    """Return recent ActivityEntry records for a member, newest first.

    The default limit is intentionally large (500) so that the Discord bot can
    search across a member's full recent history when looking up activities to
    remove.  Callers that only need a short preview should pass a smaller limit.
    """
    return (
        db_session().query(ActivityEntry)
        .filter_by(member_id=member_id)
        .order_by(ActivityEntry.activity_date.desc())
        .limit(limit)
        .all()
    )


def count_activities_by_type(member_id, activity_type=None, period_id=None):
    """Return the count of activity entries for a member.

    Args:
        member_id:      The member to query.
        activity_type:  If given, restrict to this activity type.
        period_id:      If given, restrict to a specific AC period.

    Returns:
        int if activity_type is specified, else dict mapping type → count.
    """
    query = (
        db_session().query(
            ActivityEntry.activity_type,
            func.count(ActivityEntry.id).label('cnt'),
        )
        .filter(ActivityEntry.member_id == member_id)
    )
    if period_id is not None:
        query = query.filter(ActivityEntry.ac_period_id == period_id)
    if activity_type is not None:
        query = query.filter(ActivityEntry.activity_type == activity_type)
    query = query.group_by(ActivityEntry.activity_type)

    rows = query.all()
    if activity_type is not None:
        return rows[0].cnt if rows else 0
    return {row.activity_type: row.cnt for row in rows}


def delete_activities_by_type(member_id, activity_type, quantity=1, period_id=None):
    """Delete the ``quantity`` most-recent ActivityEntry rows of ``activity_type``
    for ``member_id``.

    Args:
        member_id:      The member whose activities should be removed.
        activity_type:  The activity type to delete.
        quantity:       How many entries to delete (newest first). Use 0 or a
                        very large number to delete all of that type.
        period_id:      If given, restrict deletion to a specific AC period.

    Returns:
        dict with ``success``, ``deleted`` count, ``member``, and
        ``quota_progress`` (if a current period exists).
    """
    member = db_session().exec(select(Member).filter_by(id=member_id, is_active=True)).first()
    if not member:
        return {
            'success': False,
            'error': 'member_not_found',
            'message': f'Member with ID {member_id} not found',
        }

    # Fetch the target rows ordered newest-first so we delete the most recent.
    target_query = (
        db_session().query(ActivityEntry)
        .filter(
            ActivityEntry.member_id == member_id,
            ActivityEntry.activity_type == activity_type,
        )
    )
    if period_id is not None:
        target_query = target_query.filter(ActivityEntry.ac_period_id == period_id)

    target_query = target_query.order_by(ActivityEntry.activity_date.desc())

    # Count how many entries actually exist (before applying the limit).
    total_available = target_query.count()

    if total_available == 0:
        return {
            'success': False,
            'error': 'no_activities_found',
            'message': f'No "{activity_type}" activities found for member {member_id}',
        }

    # Guard: don't allow removing more entries than the member actually has.
    if quantity and quantity > 0 and quantity > total_available:
        return {
            'success': False,
            'error': 'not_enough_activities',
            'message': (
                f'You can\'t subtract more activity entries than the ones you have for this activity! '
                f'**{member.discord_username}** only has **{total_available}** '
                f'"{activity_type}" entr{"y" if total_available == 1 else "ies"}.'
            ),
            'available': total_available,
        }

    if quantity and quantity > 0:
        target_query = target_query.limit(quantity)

    entries_to_delete = target_query.all()
    deleted_count = len(entries_to_delete)

    session = db_session()
    for entry in entries_to_delete:
        _delete_linked_monthly_entry(session, entry)
        session.delete(entry)
    session.commit()

    # Compute updated quota progress.
    current_period = get_active_period()
    if current_period:
        quota_progress = get_quota_progress(member, current_period)
    else:
        quota_progress = {'total_points': 0, 'quota': 0, 'percentage': 0}

    return {
        'success': True,
        'deleted': deleted_count,
        'activity_type': activity_type,
        'member': member,
        'quota_progress': quota_progress,
    }
