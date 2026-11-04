// Copyright 2026 Columnar Technologies Inc.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

package helpers;

import helpers.BenchmarkHelpers.DriverInfo;
import helpers.BenchmarkHelpers.OperationResult;

import java.nio.channels.FileChannel;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.HashMap;
import java.util.Map;
import org.apache.arrow.adbc.core.AdbcConnection;
import org.apache.arrow.adbc.core.AdbcException;
import org.apache.arrow.adbc.core.AdbcInfoCode;
import org.apache.arrow.adbc.core.AdbcStatement;
import org.apache.arrow.adbc.core.AdbcStatusCode;
import org.apache.arrow.adbc.core.TypedKey;
import org.apache.arrow.memory.BufferAllocator;
import org.apache.arrow.vector.VectorSchemaRoot;
import org.apache.arrow.vector.ipc.ArrowReader;
import org.apache.arrow.vector.ipc.ArrowStreamReader;

public final class AdbcHelpers {
    private static final TypedKey<String> INGEST_TABLE =
            new TypedKey<>("adbc.ingest.target_table", String.class);
    private static final TypedKey<String> INGEST_MODE =
            new TypedKey<>("adbc.ingest.mode", String.class);

    private AdbcHelpers() {}

    public static DriverInfo getDriverInfo(AdbcConnection connection) throws Exception {
        Map<Integer, String> info = new HashMap<>();
        AdbcInfoCode[] codes = {
            AdbcInfoCode.DRIVER_NAME,
            AdbcInfoCode.DRIVER_VERSION,
            AdbcInfoCode.VENDOR_NAME,
            AdbcInfoCode.VENDOR_VERSION
        };
        try (ArrowReader reader = connection.getInfo(codes)) {
            while (reader.loadNextBatch()) {
                VectorSchemaRoot root = reader.getVectorSchemaRoot();
                for (int row = 0; row < root.getRowCount(); row++) {
                    int code = ((Number) root.getVector(0).getObject(row)).intValue();
                    Object value = root.getVector(1).getObject(row);
                    if (value != null) {
                        info.put(code, value.toString());
                    }
                }
            }
        } catch (AdbcException exception) {
            if (exception.getStatus() != AdbcStatusCode.NOT_IMPLEMENTED) {
                throw exception;
            }
        }
        return new DriverInfo(
                info.getOrDefault(AdbcInfoCode.DRIVER_NAME.getValue(), "unknown"),
                info.getOrDefault(AdbcInfoCode.DRIVER_VERSION.getValue(), "unknown"),
                info.getOrDefault(AdbcInfoCode.VENDOR_NAME.getValue(), "unknown"),
                info.getOrDefault(AdbcInfoCode.VENDOR_VERSION.getValue(), "unknown"));
    }

    public static OperationResult ingestArrowFile(
            AdbcConnection connection, BufferAllocator allocator, Path filePath, String tableName)
            throws Exception {
        try (FileChannel input = FileChannel.open(filePath, StandardOpenOption.READ);
                ArrowStreamReader reader = new ArrowStreamReader(input, allocator);
                AdbcStatement statement = connection.createStatement()) {
            // Initialize the schema without reading any record batches, as in Python ADBC.
            reader.getVectorSchemaRoot();

            long start = System.nanoTime();
            statement.setOption(INGEST_TABLE, tableName);
            statement.setOption(INGEST_MODE, "adbc.ingest.mode.append");
            statement.bind(reader);
            long rowCount = statement.executeUpdate().getAffectedRows();
            return new OperationResult(elapsedSeconds(start), rowCount);
        }
    }

    public static OperationResult queryAllRows(AdbcConnection connection, String query)
            throws Exception {
        try (AdbcStatement statement = connection.createStatement()) {
            long start = System.nanoTime();
            statement.setSqlQuery(query);
            try (AdbcStatement.QueryResult result = statement.executeQuery()) {
                ArrowReader reader = result.getReader();
                long rowCount = 0;
                while (reader.loadNextBatch()) {
                    rowCount += reader.getVectorSchemaRoot().getRowCount();
                }
                return new OperationResult(elapsedSeconds(start), rowCount);
            }
        }
    }

    private static double elapsedSeconds(long startNanos) {
        return (System.nanoTime() - startNanos) / 1_000_000_000.0;
    }
}
