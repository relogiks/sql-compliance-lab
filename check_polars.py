"""Optional adapter experiment. Preserve bad inputs across the Arrow boundary."""

import duckdb
import polars as pl
import pyarrow

from lab import generate, load_cases, materialise, sql, verify


def check(key, relation, change):
    case = load_cases()[key]
    domain = case["domain"]
    with duckdb.connect() as con:
        generate(con)
        original = con.sql(f"SELECT * FROM {relation} ORDER BY id").pl()
        con.register("incoming", change(original))
        # Keep the declared table types even when the incoming frame is empty.
        con.execute(f"DELETE FROM {relation}")
        con.execute(f"INSERT INTO {relation} BY NAME SELECT * FROM incoming")
        con.unregister("incoming")
        plain = materialise(con, sql(f"{domain}/plain"))
        checked = materialise(con, sql(f"{domain}/checked"))
        verify(case, plain, checked)
        print(key, checked["status"])


if __name__ == "__main__":
    print(f"DuckDB {duckdb.__version__}, Polars {pl.__version__}, PyArrow {pyarrow.__version__}")
    id_col = pl.col("id")
    check("D01", "carrier.receipts", lambda frame: frame.reverse())
    check(
        "D03",
        "carrier.receipts",
        lambda frame: pl.concat([frame.filter(id_col != "P102"), frame.filter(id_col == "P101")]),
    )
    check(
        "D09",
        "carrier.receipts",
        lambda frame: frame.with_columns(
            pl.when(id_col == "P102")
            .then(None)
            .otherwise(pl.col("accepted_at"))
            .alias("accepted_at")
        ),
    )
    check(
        "S03",
        "stock.counts",
        lambda frame: frame.with_columns(
            pl.when(id_col == "A")
            .then(float("nan"))
            .otherwise(pl.col("measured"))
            .alias("measured")
        ),
    )
    check("B07", "billing.invoices", lambda frame: pl.concat([frame, frame.head(1)]))
