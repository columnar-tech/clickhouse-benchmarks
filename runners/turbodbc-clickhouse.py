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
from pathlib import Path

import clickhouse_connect
import pyarrow.ipc as ipc
import turbodbc

sys.path.append(str(Path(__file__).parent / "../helpers"))
import common_helpers
import turbodbc_helpers as helpers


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
    # ClickHouse ODBC cannot prepare turbodbc's parameter-array insert and
    # reports its bound parameters as unsupported nullable unknown types.
    if benchmark_mode in ("all", "ingest"):
        raise NotImplementedError(
            "The ClickHouse ODBC driver does not support parameter-array ingest; "
            "run this benchmark with --mode query"
        )
    if benchmark_mode != "query":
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
    dataset_size = seed_table(file_path, table_name)

    results_json = {
        "benchmark_run": {
            "language": "python",
            "driver_name": os.getenv("CLICKHOUSE_ODBC_DRIVER_NAME"),
            "driver_version": os.getenv("CLICKHOUSE_ODBC_DRIVER_VERSION"),
            "driver_manager_name": "turbodbc",
            "driver_manager_version": turbodbc.__version__,
            "db_name": "ClickHouse",
            "db_engine_version": "unknown",
            "dataset_name": f"tpch_sf{scale_factor}",
            "dataset_format": "arrow",
            "run_type": os.getenv("BENCHMARK_RUN_TYPE", "local"),
            "run_metadata": {"git_sha": common_helpers.get_git_sha()},
            "db_config": None,
            "dataset_size": dataset_size,
        },
        "measurements": [],
    }

    with helpers.create_optimized_connection(
        connection_string=connection_string
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version()")
            results_json["benchmark_run"]["db_engine_version"] = cursor.fetchone()[0]

            if benchmark_mode in ("all", "query"):
                for _ in range(iterations):
                    query_time, row_count = helpers.query_all_rows(
                        cursor, table_name, quote_char="`"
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

    print(json.dumps(results_json))


if __name__ == "__main__":
    main()
