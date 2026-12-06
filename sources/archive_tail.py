"""
sources/archive_tail.py
=======================
Опашката от ценовия архив (СОРТР1Й Р1, 06.12.2026, по „Do Р1 now“ на Ц.).

Защо: FRED DEXJPUS идва от седмичното издание H.10 на Фед (понеделник вечер),
затова в съботния ход курсът е поне 8 дни назад (отчетът
C:\\Projects\\_orchestration\\krag\\SORTR1Y-OTCHET.md). Блокът „Икономиките“ в
data-core вече чете USDJPY от ценовия архив; без опашката таблото и блокът
показват две различни йени.

Правилото: FRED остава за историята и печели до последната си дата; архивът
дописва САМО датите след нея. Когато FRED навакса, неговата стойност заменя
архивната за същата дата (FRED е каноничен там, където го има).

Четенето е същото като в блока (`build_ikonomiki.usdjpy`): `value_tr`, иначе
`close`; по-късен запис за същата дата печели; `provisional` барове не се взимат.

Корен на архива: `config.PRICE_ARCHIVE_ROOT` (env PRICE_ARCHIVE_ROOT; в CI е
sparse checkout на частното репо price-archive). Липсващ корен или файлове =
серията остава само от FRED и редът го казва на глас, ходът не пада.

Шевът: барът на yfinance с дата D+1 стои по-близо до обедния NY курс на FRED
за D (медиана 0,156 срещу 0,383 йени, 472 дни, отчетът т.5). Датите на архива
се пазят както са, за да съвпадат с блока „Икономиките“.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

TAIL_YEARS = 2   # опашката е дни-седмици; две години стигат и за прехода на годината


def read_archive_series(root: Path, series_id: str, last_years: int = TAIL_YEARS,
                        today: pd.Timestamp | None = None) -> pd.Series:
    """Дневните точки на `series_id` от последните `last_years`+1 годишни файла."""
    folder = Path(root) / "archive" / series_id
    year = (today or pd.Timestamp.today()).year
    pts: dict[str, float] = {}
    for y in range(year - last_years, year + 1):
        f = folder / f"{y}.jsonl"
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("provisional"):
                continue
            v = r.get("value_tr") if r.get("value_tr") is not None else r.get("close")
            if v is not None:
                pts[r["as_of"][:10]] = float(v)
    if not pts:
        return pd.Series(dtype=float)
    s = pd.Series(pts, dtype=float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def splice_tail(base: pd.Series, tail: pd.Series) -> tuple[pd.Series, dict]:
    """base до последната си дата + tail само СЛЕД нея. Връща серията и бележка."""
    base = base.dropna()
    tail = tail.dropna()
    if base.empty:
        return base, {"added": 0, "reason": "няма база"}
    last = base.index.max()
    extra = tail[tail.index > last]
    if extra.empty:
        return base, {"added": 0, "base_last": str(last.date())}
    out = pd.concat([base, extra]).sort_index()
    return out, {
        "added": int(len(extra)),
        "base_last": str(last.date()),
        "tail_from": str(extra.index.min().date()),
        "tail_to": str(extra.index.max().date()),
    }


def apply_archive_tails(snapshot: dict, catalog: dict, root: Path,
                        today: pd.Timestamp | None = None) -> tuple[dict, dict]:
    """За всяка серия с `archive_tail` в каталога дописва опашката от архива."""
    out = dict(snapshot)
    report: dict[str, dict] = {}
    for key, spec in catalog.items():
        sid = spec.get("archive_tail")
        if not sid:
            continue
        base = out.get(key)
        if base is None or base.dropna().empty:
            report[key] = {"added": 0, "reason": "няма база от основния източник"}
            logger.warning("%s: няма база, опашката от %s не се лепи", key, sid)
            continue
        tail = read_archive_series(root, sid, today=today)
        if tail.empty:
            report[key] = {"added": 0, "reason": f"няма архив {sid} в {root}"}
            logger.warning("%s: няма ценови архив %s в %s, серията остава само от %s",
                           key, sid, root, spec.get("id"))
            continue
        out[key], note = splice_tail(base, tail)
        note["archive"] = sid
        report[key] = note
    return out, report
