"""СОРТР1Й Р1: опашката на USDJPY от ценовия архив след последната дата на FRED."""
import json

import pandas as pd

from catalog.series import SERIES_CATALOG
from sources.archive_tail import apply_archive_tails, read_archive_series, splice_tail

TODAY = pd.Timestamp("2026-12-06")


def _ser(d: dict) -> pd.Series:
    s = pd.Series(d, dtype=float)
    s.index = pd.to_datetime(s.index)
    return s


def _write_archive(root, sid, rows, year=2026):
    folder = root / "archive" / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{year}.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


FRED = _ser({"2026-11-20": 158.76, "2026-11-23": 159.28})
ARCH_ROWS = [
    {"as_of": "2026-11-23", "close": 158.931, "value_tr": 158.931, "provisional": False},
    {"as_of": "2026-12-03", "close": 160.578, "value_tr": 160.578, "provisional": False},
    {"as_of": "2026-12-04", "close": 160.935, "value_tr": 160.935, "provisional": False},
]


def test_tail_only_after_fred_last_date_and_fred_wins_overlap():
    out, note = splice_tail(FRED, _ser({"2026-11-23": 158.931, "2026-12-04": 160.935}))
    assert out["2026-11-23"] == 159.28          # FRED печели общата дата
    assert out.index.max() == pd.Timestamp("2026-12-04")
    assert note == {"added": 1, "base_last": "2026-11-23",
                    "tail_from": "2026-12-04", "tail_to": "2026-12-04"}


def test_fred_caught_up_means_no_tail():
    fred = _ser({"2026-12-03": 160.6, "2026-12-04": 160.9})
    out, note = splice_tail(fred, _ser({"2026-12-04": 160.935}))
    assert note["added"] == 0
    assert out["2026-12-04"] == 160.9


def test_reader_skips_provisional_prefers_value_tr_and_later_record(tmp_path):
    _write_archive(tmp_path, "px_x", [
        {"as_of": "2026-12-01", "close": 1.0, "value_tr": 1.5, "provisional": False},
        {"as_of": "2026-12-02", "close": 2.0, "provisional": False},
        {"as_of": "2026-12-02", "close": 2.2, "provisional": False},   # по-късен печели
        {"as_of": "2026-12-03", "close": 9.9, "provisional": True},    # не се взима
    ])
    s = read_archive_series(tmp_path, "px_x", today=TODAY)
    assert list(s.index.strftime("%Y-%m-%d")) == ["2026-12-01", "2026-12-02"]
    assert s["2026-12-01"] == 1.5 and s["2026-12-02"] == 2.2


def test_apply_extends_usdjpy_from_archive(tmp_path):
    _write_archive(tmp_path, "px_usdjpy_daily", ARCH_ROWS)
    snap = {"JP_USDJPY": FRED, "US_10Y": _ser({"2026-12-03": 5.08})}
    out, rep = apply_archive_tails(snap, SERIES_CATALOG, tmp_path, today=TODAY)
    assert out["JP_USDJPY"].index.max() == pd.Timestamp("2026-12-04")
    assert out["JP_USDJPY"]["2026-12-04"] == 160.935
    assert out["JP_USDJPY"]["2026-11-23"] == 159.28
    assert rep["JP_USDJPY"]["added"] == 2
    assert out["US_10Y"] is snap["US_10Y"]         # серия без archive_tail не се пипа
    assert snap["JP_USDJPY"].index.max() == pd.Timestamp("2026-11-23")  # входът не се мутира


def test_missing_archive_leaves_fred_and_says_why(tmp_path):
    out, rep = apply_archive_tails({"JP_USDJPY": FRED}, SERIES_CATALOG, tmp_path / "няма",
                                   today=TODAY)
    assert out["JP_USDJPY"].equals(FRED)
    assert rep["JP_USDJPY"]["added"] == 0 and "няма архив" in rep["JP_USDJPY"]["reason"]


def test_catalog_declares_the_tail():
    assert SERIES_CATALOG["JP_USDJPY"]["archive_tail"] == "px_usdjpy_daily"
    assert SERIES_CATALOG["JP_USDJPY"]["id"] == "DEXJPUS"   # FRED остава основата
