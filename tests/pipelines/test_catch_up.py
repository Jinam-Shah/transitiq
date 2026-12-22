"""Daily ingest fills gaps after a break instead of only fetching its short window (D-031)."""

from datetime import date

from transitiq_pipelines import cli


def test_no_gap_keeps_the_window():
    parts = {"2026-12-20": {}, "2026-12-21": {}}
    assert cli.catch_up_start(parts, date(2026, 12, 15), date(2026, 12, 21)) == date(2026, 12, 15)


def test_gap_starts_from_newest_day_in_bronze():
    parts = {"2026-11-30": {}, "2026-12-02": {}, "2026-11-01": {}}
    assert cli.catch_up_start(parts, date(2026, 12, 15), date(2026, 12, 21)) == date(2026, 12, 2)


def test_month_partitions_and_junk_keys():
    parts = {"2026-10": {}, "2026-11": {}, "all": {}}
    assert cli.catch_up_start(parts, date(2026, 12, 8), date(2026, 12, 21)) == date(2026, 11, 1)


def test_nothing_ingested_and_floor():
    assert cli.catch_up_start({}, date(2026, 12, 15), date(2026, 12, 21)) == date(2026, 12, 15)
    old = {"2020-01-01": {}}
    got = cli.catch_up_start(old, date(2026, 12, 15), date(2026, 12, 21))
    assert (date(2026, 12, 21) - got).days == cli.MAX_CATCH_UP_DAYS


def test_flag_parses_for_lamp_and_weather():
    p = cli.build_parser()
    assert p.parse_args(["lamp-subway", "--days", "7", "--catch-up"]).catch_up
    assert p.parse_args(["weather", "--catch-up"]).catch_up
    assert not p.parse_args(["lamp-subway"]).catch_up
