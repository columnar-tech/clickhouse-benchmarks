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
import turbodbc
from turbodbc import Megabytes, make_options


def create_optimized_connection(
    driver=None,
    server=None,
    database=None,
    uid=None,
    pwd=None,
    port=None,
    connection_string=None,
    autocommit=True,
    **kwargs,
):
    """Create a turbodbc connection with optimized settings for bulk operations.

    Supports both DSN-based (connection_string) and driver-based connections.
    All performance optimizations are hardcoded for best results.

    Args:
        driver, server, database, uid, pwd, port: For driver-based connections
        connection_string: For DSN-based connections
        autocommit: Enable autocommit mode (default True)
        **kwargs: Additional turbodbc.connect() parameters
    """
    options = make_options(
        autocommit=autocommit,  # Enable autocommit (configurable)
        read_buffer_size=Megabytes(42),  # Optimal based on documentation
        use_async_io=True,  # Async I/O for better performance
        prefer_unicode=True,  # Unicode compatibility
        large_decimals_as_64_bit_types=True,  # Performance optimization for decimals
        parameter_sets_to_buffer=100000,  # Buffer many parameter sets for bulk inserts
    )

    if connection_string:
        return turbodbc.connect(
            connection_string=connection_string, turbodbc_options=options, **kwargs
        )
    else:
        return turbodbc.connect(
            driver=driver,
            server=server,
            **({"port": port} if port is not None else {}),
            database=database,
            uid=uid,
            pwd=pwd,
            turbodbc_options=options,
            **kwargs,
        )


def query_all_rows(cursor, table_name, quote_char='"', *, schema_name=None):
    """Query all rows from table and return duration and row count

    Args:
        cursor: turbodbc cursor
        table_name: Table to query
        quote_char: Character to quote identifiers (default: '"')

    Returns:
        tuple: (query_time, row_count)
    """
    identifier = common_helpers.quoted_identifier([schema_name, table_name], quote_char)
    start_time = time.monotonic()

    cursor.execute(f"SELECT * FROM {identifier}")
    batches = cursor.fetcharrowbatches()

    # Count total rows across all batches
    total_rows = 0
    for batch in batches:
        total_rows += len(batch)

    query_time = time.monotonic() - start_time
    return query_time, total_rows
