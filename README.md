# ClickHouse benchmarks

Client ingestion and query benchmarks for ClickHouse, extracted from Columnar's
benchmarking suite for independent review.

The suite covers the ClickHouse ADBC driver from Python and Java (through JNI),
`clickhouse-connect`, and the
official ClickHouse ODBC driver through pyodbc, turbodbc, and arrow-odbc, plus
the official ClickHouse JDBC driver. It uses the TPC-H `lineitem` dataset.

## Run

Install Docker with Compose, [uv](https://docs.astral.sh/uv/), and
[`tpchgen-cli`](https://github.com/clflushopt/tpchgen-rs). If you have Rust,
install the data generator with:

```sh
cargo install tpchgen-cli --version 3.0.0 --locked
```

From this directory, install the dependencies and activate the Python environment:

```sh
uv sync --frozen
source .venv/bin/activate
```

Run every client's query benchmark with pytest:

```sh
pytest -s --scale 1 --iterations 3 --mode query
```

For a small smoke run, use `--scale 0.0001`. The first run builds the Linux
amd64 runner image, including turbodbc. Apple Silicon uses Docker emulation.
Pytest generates the data, starts ClickHouse, creates the table, runs the
selected clients, and stops the containers when finished. The `-s` option displays
results as JSON on stdout; no result service or credentials are required.

To measure both ingestion and queries for clients that support ingestion:

```sh
pytest -s -k "not pyodbc and not turbodbc" --scale 1 --iterations 3 --mode all
```

To run arrow-odbc ingestion only:

```sh
pytest -s -k arrowodbc --scale 1 --iterations 3 --mode ingest
```

Select an individual client with `-k`, for example `-k turbodbc`, or select a
driver family with `-m adbc`, `-m odbc`, or `-m jdbc`. Combined ingestion and query
mode (`all`) is the default. Use `-k clickhouse_adbc_java` for Java ADBC only;
`-m adbc` selects both Python and Java ADBC.
`--driver-path /path/to/libadbc_driver_clickhouse.so` uses a locally built Linux
amd64 ADBC shared library instead of the registry driver.

## Benchmark scope

The table uses a MergeTree engine with `ORDER BY tuple()`. The data generator
uses portable integer, float, and string types matching `db-setup/create_lineitem.sql`.
Dataset generation, table creation, truncation, and version discovery happen
outside the timed operations. Each result includes the client and server
versions, dataset size, elapsed seconds, and processed row count.

The `clickhouse-connect` runner streams record batches through `raw_insert`
using the `ArrowStream` format with LZ4 IPC compression. Reading, serialization,
and insertion are timed; the reported row count comes from the insert response.

Both ADBC runners request LZ4 HTTP response compression at level 0 instead of the
server's default level 3. This matches the fast LZ4 level ClickHouse uses for
Arrow IPC query buffers requested by `clickhouse-connect`. In both cases, the
server compresses the results and the client decompresses them.

With ClickHouse ODBC 1.6.0, arrow-odbc supports ingestion and query benchmarks.
Ingestion streams Arrow batches through parameter arrays and reads the
server row count outside the timed operation. Query-only mode loads the table
through `clickhouse-connect` once before query timing, without recording an
ingest result. This avoids repeating arrow-odbc's slow parameter-array ingestion
when measuring query performance.

The pyodbc and turbodbc clients currently support query benchmarks only. Their
runners load the table through `clickhouse-connect` before query timing. Pytest
skips these clients with `--mode all` or `--mode ingest`; the runner comments
describe the driver failures that led to this restriction.

## Layout

- `runners/`: one executable per client, including its ClickHouse setup.
- `helpers/`: the Python and Java operations used by those runners.
- `tpch-data/generate_data.py`: data generation and conversion.
- `db-setup/`: table setup and cleanup SQL.
- `Dockerfile`, `compose.yaml`, `jdbc-arrow-pom.xml`: the runtime and Java dependencies.
- `test_clickhouse.py`, `conftest.py`: selection, setup, execution, and stdout output.

Python dependencies are pinned in `pyproject.toml` and `uv.lock`. The Compose
file exposes build arguments for the ODBC and JDBC driver versions, and the
Dockerfile specifies the Arrow Java version.
