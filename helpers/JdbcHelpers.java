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

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DatabaseMetaData;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.Calendar;
import java.util.Iterator;
import java.util.Map;
import java.util.TimeZone;
import org.apache.arrow.adapter.jdbc.ArrowVectorIterator;
import org.apache.arrow.adapter.jdbc.JdbcToArrow;
import org.apache.arrow.adapter.jdbc.JdbcToArrowConfig;
import org.apache.arrow.adapter.jdbc.JdbcToArrowConfigBuilder;
import org.apache.arrow.memory.BufferAllocator;
import org.apache.arrow.memory.RootAllocator;
import org.apache.arrow.vector.FieldVector;
import org.apache.arrow.vector.VectorSchemaRoot;
import org.apache.arrow.vector.ipc.ArrowStreamReader;
import org.apache.arrow.vector.util.Text;

public final class JdbcHelpers {
    private JdbcHelpers() {}

    public record OperationResult(double durationSeconds, long rowCount) {}

    public record DriverInfo(
            String driverName,
            String driverVersion,
            String databaseName,
            String databaseVersion) {}

    public static DriverInfo getDriverInfo(Connection connection) throws SQLException {
        DatabaseMetaData metadata = connection.getMetaData();
        return new DriverInfo(
                metadata.getDriverName(),
                metadata.getDriverVersion(),
                metadata.getDatabaseProductName(),
                metadata.getDatabaseProductVersion());
    }

    public static OperationResult ingestArrowFile(
            Connection connection,
            Path filePath,
            String truncateSql,
            String insertSql,
            int batchSize)
            throws IOException, SQLException {
        if (batchSize < 1) {
            throw new IllegalArgumentException("batchSize must be positive");
        }

        try (Statement statement = connection.createStatement()) {
            statement.execute(truncateSql);
        }

        long rowCount = 0;
        int pendingRows = 0;

        try (BufferAllocator allocator = new RootAllocator();
                InputStream input = Files.newInputStream(filePath);
                ArrowStreamReader reader = new ArrowStreamReader(input, allocator);
                PreparedStatement statement = connection.prepareStatement(insertSql)) {
            // Initialize the schema before timing; batch reading remains timed.
            VectorSchemaRoot root = reader.getVectorSchemaRoot();
            long start = System.nanoTime();
            while (reader.loadNextBatch()) {
                for (int row = 0; row < root.getRowCount(); row++) {
                    bindArrowRow(statement, root, row);
                    statement.addBatch();
                    pendingRows++;
                    rowCount++;

                    if (pendingRows == batchSize) {
                        statement.executeBatch();
                        pendingRows = 0;
                    }
                }
            }

            if (pendingRows > 0) {
                statement.executeBatch();
            }

            return new OperationResult(elapsedSeconds(start), rowCount);
        }
    }

    private static void bindArrowRow(
            PreparedStatement statement, VectorSchemaRoot root, int rowIndex) throws SQLException {
        for (int column = 0; column < root.getFieldVectors().size(); column++) {
            FieldVector vector = root.getVector(column);
            Object value = vector.isNull(rowIndex) ? null : vector.getObject(rowIndex);
            if (value instanceof Text text) {
                value = text.toString();
            }
            statement.setObject(column + 1, value);
        }
    }

    public static OperationResult queryAllRowsAsArrow(
            Connection connection, String query, int fetchSize) throws IOException, SQLException {
        if (fetchSize < 1) {
            throw new IllegalArgumentException("fetchSize must be positive");
        }

        long rowCount = 0;

        try (BufferAllocator allocator = new RootAllocator();
                Statement statement = connection.createStatement()) {
            statement.setFetchSize(fetchSize);
            Calendar utc = Calendar.getInstance(TimeZone.getTimeZone("UTC"));
            JdbcToArrowConfig config =
                    new JdbcToArrowConfigBuilder(allocator, utc)
                            .setTargetBatchSize(fetchSize)
                            .setReuseVectorSchemaRoot(true)
                            .build();

            long start = System.nanoTime();
            try (ResultSet resultSet = statement.executeQuery(query);
                    ArrowVectorIterator batches =
                            JdbcToArrow.sqlToArrowVectorIterator(resultSet, config)) {
                while (batches.hasNext()) {
                    rowCount += batches.next().getRowCount();
                }
                return new OperationResult(elapsedSeconds(start), rowCount);
            }
        }
    }

    public static String getEnvOrDefault(String name, String defaultValue) {
        String value = System.getenv(name);
        return value == null || value.isEmpty() ? defaultValue : value;
    }

    public static String requireEnv(String name) {
        String value = System.getenv(name);
        if (value == null || value.isEmpty()) {
            throw new IllegalArgumentException(name + " environment variable must be set");
        }
        return value;
    }

    public static String toJson(Object value) {
        if (value == null) {
            return "null";
        }
        if (value instanceof String string) {
            return jsonString(string);
        }
        if (value instanceof Number || value instanceof Boolean) {
            return value.toString();
        }
        if (value instanceof Map<?, ?> map) {
            StringBuilder json = new StringBuilder("{");
            Iterator<? extends Map.Entry<?, ?>> entries = map.entrySet().iterator();
            while (entries.hasNext()) {
                Map.Entry<?, ?> entry = entries.next();
                json.append(jsonString(String.valueOf(entry.getKey())))
                        .append(':')
                        .append(toJson(entry.getValue()));
                if (entries.hasNext()) {
                    json.append(',');
                }
            }
            return json.append('}').toString();
        }
        if (value instanceof Iterable<?> iterable) {
            StringBuilder json = new StringBuilder("[");
            Iterator<?> values = iterable.iterator();
            while (values.hasNext()) {
                json.append(toJson(values.next()));
                if (values.hasNext()) {
                    json.append(',');
                }
            }
            return json.append(']').toString();
        }
        throw new IllegalArgumentException("Unsupported JSON value: " + value.getClass());
    }

    private static double elapsedSeconds(long startNanos) {
        return (System.nanoTime() - startNanos) / 1_000_000_000.0;
    }

    private static String jsonString(String value) {
        StringBuilder json = new StringBuilder("\"");
        for (int index = 0; index < value.length(); index++) {
            char character = value.charAt(index);
            switch (character) {
                case '"' -> json.append("\\\"");
                case '\\' -> json.append("\\\\");
                case '\b' -> json.append("\\b");
                case '\f' -> json.append("\\f");
                case '\n' -> json.append("\\n");
                case '\r' -> json.append("\\r");
                case '\t' -> json.append("\\t");
                default -> {
                    if (character < 0x20) {
                        json.append(String.format("\\u%04x", (int) character));
                    } else {
                        json.append(character);
                    }
                }
            }
        }
        return json.append('"').toString();
    }
}
