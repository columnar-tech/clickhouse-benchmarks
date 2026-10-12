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

import time

import pyarrow as pa


def query_all_rows(cursor, table_name, batch_size=100000):
    """Query all rows from table and return duration and row count.

    Args:
        cursor: pyodbc cursor
        table_name: Table to query
        batch_size: Rows to fetch per batch (default 100000)

    Returns:
        tuple: (query_time, row_count)
    """
    # Configure batch fetching before timing query execution.
    cursor.arraysize = batch_size

    start_time = time.monotonic()
    cursor.execute(f"SELECT * FROM {table_name}")

    # Get column names
    column_names = [desc[0] for desc in cursor.description]

    # Fetch in batches and convert to Arrow
    total_rows = 0
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break

        # Convert batch to Arrow to materialize the data
        data_dict = {
            col: [row[i] for row in rows] for i, col in enumerate(column_names)
        }
        batch = pa.RecordBatch.from_pydict(data_dict)
        total_rows += batch.num_rows

    query_time = time.monotonic() - start_time
    return query_time, total_rows
