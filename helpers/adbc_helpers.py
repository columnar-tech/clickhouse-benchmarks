# Copyright 2025 Columnar Technologies Inc.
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

import time

import common_helpers
import pyarrow.ipc as ipc


def get_driver_info(conn):
    """Get driver and vendor info from an ADBC connection.

    Args:
        conn: ADBC dbapi connection

    Returns:
        dict with keys: driver_name, driver_version, db_name, db_engine_version
    """
    try:
        info = conn.adbc_get_info()
        return {
            "driver_name": info.get("driver_name", "unknown"),
            "driver_version": info.get("driver_version", "unknown"),
            "db_name": info.get("vendor_name", "unknown"),
            "db_engine_version": info.get("vendor_version", "unknown"),
        }
    except Exception:
        return {
            "driver_name": "unknown",
            "driver_version": "unknown",
            "db_name": "unknown",
            "db_engine_version": "unknown",
        }


def ingest_arrow_file(conn, file_path, table_name, mode="replace"):
    """Ingest Arrow file using ADBC's native Arrow support

    Args:
        conn: ADBC dbapi connection
        file_path: Path to Arrow file
        table_name: Target table name
        mode: ADBC ingest mode ("replace" or "append")

    Returns:
        tuple: (ingest_time, ingest_rows)
    """
    with conn.cursor() as cursor:
        with open(file_path, "rb") as f:
            reader = ipc.open_stream(f)

            start_time = time.monotonic()
            rows_ingested = cursor.adbc_ingest(table_name, reader, mode=mode)
            ingest_time = time.monotonic() - start_time

    return ingest_time, rows_ingested


def query_all_rows(conn, table_name, quote_char='"', *, schema_name=None):
    """Query all rows from table and return duration and row count

    Args:
        conn: ADBC dbapi connection
        table_name: Table to query
        quote_char: Character to quote identifiers

    Returns:
        tuple: (query_time, row_count)
    """
    identifier = common_helpers.quoted_identifier([schema_name, table_name], quote_char)
    with conn.cursor() as cursor:
        start_time = time.monotonic()
        cursor.execute(f"SELECT * FROM {identifier}")

        reader = cursor.fetch_record_batch()

        total_rows = 0
        for batch in reader:
            total_rows += batch.num_rows

        query_time = time.monotonic() - start_time

    return query_time, total_rows
