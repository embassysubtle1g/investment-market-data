from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from investment_market_data.models import ExchangeRate

FX_QUANTUM = Decimal("0.000000000001")


def _parse_csv_codes(raw: str) -> list[str]:
    return [part.strip().upper() for part in raw.split(",") if part.strip()]


def _parse_csv_ints(raw: str) -> list[int]:
    result: list[int] = []
    for part in raw.split(","):
        s = part.strip()
        if not s:
            continue
        result.append(int(s))
    return result


def _get_direct_rate_on_or_before(
    db: Session,
    base_currency: str,
    quote_currency: str,
    as_of_date: date,
) -> tuple[Decimal, date] | None:
    end_dt = datetime.combine(as_of_date, time.max, tzinfo=timezone.utc)
    row = db.execute(
        select(ExchangeRate.rate, ExchangeRate.recorded_at)
        .where(
            ExchangeRate.base_currency == base_currency,
            ExchangeRate.quote_currency == quote_currency,
            ExchangeRate.rate_type == "mid",
            ExchangeRate.frequency == "daily",
            ExchangeRate.recorded_at <= end_dt,
        )
        .order_by(ExchangeRate.recorded_at.desc())
        .limit(1)
    ).first()

    if row is None:
        return None
    rate_val, recorded_at = row
    return Decimal(rate_val), recorded_at.date()


def resolve_fx_rate_on_or_before(
    db: Session,
    from_currency: str,
    to_currency: str,
    as_of_date: date,
) -> tuple[Decimal, date] | None:
    """查詢截至指定日期的匯率（支援同幣別、直接匯率、反向匯率及 USD 中轉交叉匯率）。"""

    src = from_currency.strip().upper()
    dst = to_currency.strip().upper()
    if src == dst:
        return Decimal("1"), as_of_date

    direct = _get_direct_rate_on_or_before(db, src, dst, as_of_date)
    if direct is not None:
        return direct

    inverse = _get_direct_rate_on_or_before(db, dst, src, as_of_date)
    if inverse is not None and inverse[0] > 0:
        inv_rate = (Decimal("1") / inverse[0]).quantize(
            FX_QUANTUM, rounding=ROUND_HALF_UP
        )
        return inv_rate, inverse[1]

    if src != "USD" and dst != "USD":
        leg1 = resolve_fx_rate_on_or_before(db, src, "USD", as_of_date)
        leg2 = resolve_fx_rate_on_or_before(db, "USD", dst, as_of_date)
        if leg1 is not None and leg2 is not None:
            cross = (leg1[0] * leg2[0]).quantize(FX_QUANTUM, rounding=ROUND_HALF_UP)
            return cross, min(leg1[1], leg2[1])

    return None


def get_fx_series_to_currency(
    db: Session,
    from_currencies: list[str],
    to_currency: str,
    end_date: date,
    start_date: date | None = None,
) -> dict[str, list[dict[str, str]]]:
    """批次查詢多幣別對目標幣別於指定區間的歷史匯率序列。"""

    target = to_currency.strip().upper()
    cleaned = [c.strip().upper() for c in from_currencies if c.strip()]
    result: dict[str, list[dict[str, str]]] = {}

    need_query: list[str] = []
    for ccy in cleaned:
        if ccy == target:
            result[ccy] = [{"trade_date": end_date.isoformat(), "rate": "1"}]
        elif ccy not in need_query:
            need_query.append(ccy)

    if not need_query:
        return result

    end_dt = datetime.combine(end_date, time.max, tzinfo=timezone.utc)
    stmt = select(
        ExchangeRate.base_currency,
        ExchangeRate.quote_currency,
        ExchangeRate.recorded_at,
        ExchangeRate.rate,
    ).where(
        ExchangeRate.rate_type == "mid",
        ExchangeRate.frequency == "daily",
        ExchangeRate.recorded_at <= end_dt,
        (
            (ExchangeRate.base_currency.in_(need_query) & (ExchangeRate.quote_currency == target))
            | ((ExchangeRate.base_currency == target) & ExchangeRate.quote_currency.in_(need_query))
        ),
    )
    if start_date is not None:
        start_dt = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(ExchangeRate.recorded_at >= start_dt)

    rows = db.execute(stmt.order_by(ExchangeRate.recorded_at.asc())).all()

    by_ccy: dict[str, dict[date, Decimal]] = {c: {} for c in need_query}
    for base, quote, recorded_at, rate_val in rows:
        d = recorded_at.date()
        r = Decimal(rate_val)
        if quote == target and base in by_ccy:
            by_ccy[base][d] = r
        elif base == target and quote in by_ccy and r > 0 and d not in by_ccy[quote]:
            by_ccy[quote][d] = (Decimal("1") / r).quantize(
                FX_QUANTUM, rounding=ROUND_HALF_UP
            )

    for ccy, date_map in by_ccy.items():
        result[ccy] = [
            {"trade_date": d.isoformat(), "rate": str(date_map[d])}
            for d in sorted(date_map.keys())
        ]

    return result
