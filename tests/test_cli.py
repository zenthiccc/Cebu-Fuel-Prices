import pytest

from ingest import cli, parse_all
from ingest.manifest import ManifestRow


def _row(status):
    return ManifestRow(
        file_id="x" * 64, source_url="u", index_label="November 24 to 30", index_year=2026,
        week_start="2026-11-24", week_end="2026-11-30", first_seen_at="", downloaded_at="",
        file_type="pdf", size_bytes=1, raw_path="r", parse_status=status,
        parse_note="layout: unknown header" if status == "failed" else "",
    )


@pytest.mark.parametrize("new,status,code", [
    (True, "failed", 1),   # a new report that doesn't parse is reported in the exit code
    (True, "ok", 0),
    (False, "failed", 0),  # a full re-parse always has old scans failing
])
def test_parse_exit_code(monkeypatch, capsys, new, status, code):
    monkeypatch.setattr(parse_all, "parse_manifest", lambda only_unparsed: [_row(status)])
    argv = ["parse"] + (["--new"] if new else [])
    assert cli.main(argv) == code
    if code:
        assert "NEW REPORT FAILED: week 2026-11-24" in capsys.readouterr().err
