# Copyright 2026 Columnar Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import json
import os
import sys
from datetime import datetime, timezone
from importlib.metadata import version as get_version
from pathlib import Path

import arrow_odbc
import clickhouse_connect
import pyarrow.ipc as ipc

sys.path.append(str(Path(__file__).parent / "../helpers"))
import arrowodbc_helpers as helpers
import common_helpers


def seed_table(file_path, table_name):
    """Populate ClickHouse outside the timed ODBC query benchmark."""
    client = clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "clickhouse"),
        port=int(os.getenv("CLICKHOUSE_PORT", "8123")),
        username=os.getenv("CLICKHOUSE_USERNAME", "default"),
        password=os.getenv("CLICKHOUSE_PASSWORD", ""),
        database=os.getenv("CLICKHOUSE_DATABASE", "default"),
    )
    try:
        client.command(f"TRUNCATE TABLE `{table_name}`")
        with open(file_path, "rb") as file:
            table = ipc.open_stream(file).read_all()
        client.insert_arrow(table_name, table)
        return table.num_rows
    finally:
        client.close()


def main():
    iterations = int(os.getenv("BENCHMARK_ITERATIONS", "1"))
    benchmark_mode = os.getenv("BENCHMARK_MODE", "all").lower()
    if benchmark_mode not in ("all", "ingest", "query"):
        raise ValueError(f"Unsupported benchmark mode: {benchmark_mode}")

    connection_string = os.getenv("CLICKHOUSE_ODBC_CONNECTION_STRING")
    if not connection_string:
        raise RuntimeError(
            "CLICKHOUSE_ODBC_CONNECTION_STRING environment variable must be set"
        )

    scale_factor = os.getenv("BENCHMARK_SCALE_FACTOR")
    if not scale_factor:
        raise RuntimeError("BENCHMARK_SCALE_FACTOR environment variable must be set")

    file_path = (
        Path(__file__).resolve().parent.parent
        / "tpch-data"
        / "arrow"
        / f"sf{scale_factor}"
        / "lineitem.arrows"
    )
    if not file_path.exists():
        raise FileNotFoundError(f"Arrow file not found: {file_path}")
    table_name = file_path.stem
    connection = arrow_odbc.connect(connection_string=connection_string)

    version = "unknown"
    for batch in connection.read_arrow_batches("SELECT version()", max_text_size=64):
        if batch.num_rows:
            version = batch.column(0)[0].as_py()
            break

    results_json = {
        "benchmark_run": {
            "language": "python",
            "driver_name": os.getenv("CLICKHOUSE_ODBC_DRIVER_NAME"),
            "driver_version": os.getenv("CLICKHOUSE_ODBC_DRIVER_VERSION"),
            "driver_manager_name": "arrow-odbc",
            "driver_manager_version": get_version("arrow-odbc"),
            "db_name": "ClickHouse",
            "db_engine_version": version,
            "dataset_name": f"tpch_sf{scale_factor}",
            "dataset_format": "arrow",
            "run_type": os.getenv("BENCHMARK_RUN_TYPE", "local"),
            "run_metadata": {"git_sha": common_helpers.get_git_sha()},
            "db_config": None,
        },
        "measurements": [],
    }

    dataset_size = None
    if benchmark_mode == "query":
        dataset_size = seed_table(file_path, table_name)
    else:
        for _ in range(iterations):
            connection.execute(f"TRUNCATE TABLE `{table_name}`")
            ingest_time = helpers.ingest_arrow_file(
                connection, file_path, f"`{table_name}`"
            )
            # arrow-odbc has no affected-row count; retrieve it outside the timer.
            ingest_rows = sum(
                batch.column(0)[0].as_py()
                for batch in connection.read_arrow_batches(
                    f"SELECT count(*) FROM `{table_name}`"
                )
            )
            if dataset_size is None:
                dataset_size = ingest_rows
            results_json["measurements"].append(
                {
                    "measurement_name": "ingest",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "values": [
                        {"value": ingest_time, "unit": "seconds"},
                        {"value": ingest_rows, "unit": "rows"},
                    ],
                }
            )

    if benchmark_mode in ("all", "query"):
        for _ in range(iterations):
            query_time, row_count = helpers.query_all_rows(
                connection, table_name, quote_char="`"
            )
            results_json["measurements"].append(
                {
                    "measurement_name": "query",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "values": [
                        {"value": query_time, "unit": "seconds"},
                        {"value": row_count, "unit": "rows"},
                    ],
                }
            )

    results_json["benchmark_run"]["dataset_size"] = dataset_size
    print(json.dumps(results_json))


if __name__ == "__main__":
    main()
