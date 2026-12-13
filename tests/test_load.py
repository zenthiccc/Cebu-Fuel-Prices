import duckdb
import pytest

from ingest import load


@pytest.mark.parametrize("damage", ["missing", "truncated", "extra"])
def test_bad_csv_preserves_warehouse(tmp_path, monkeypatch, damage):
    manifest = tmp_path / "manifest.csv"
    parsed = tmp_path / "parsed"
    parsed.mkdir()
    db = tmp_path / "warehouse.duckdb"
    monkeypatch.setattr(load, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(load, "PARSED_DIR", parsed)
    key = "a" * 64
    manifest.write_text(f"file_id,parse_status,cebu_cells\n{key},ok,2\n")
    path = parsed / f"{key}.csv"
    header = ",".join(load.CELL_COLUMNS) + "\n"
    row = "1,Cebu,Cebu City,Cebu City,001,DIESEL,SHELL,70,70,70\n"
    path.write_text(header + row * 2)
    assert load.load(db)["price_cells"] == 2
    if damage == "missing":
        path.unlink()
    elif damage == "truncated":
        path.write_text(header + row)
    else:
        (parsed / ("b" * 64 + ".csv")).write_text(header + row)
    with pytest.raises(ValueError, match="manifest"):
        load.load(db)
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("select count(*) from raw.price_cells").fetchone() == (2,)
