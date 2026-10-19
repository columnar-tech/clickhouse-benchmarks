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
import java.util.TimeZone;
import org.apache.arrow.adapter.jdbc.ArrowVectorIterator;
import org.apache.arrow.adapter.jdbc.JdbcParameterBinder;
import org.apache.arrow.adapter.jdbc.JdbcToArrow;
import org.apache.arrow.adapter.jdbc.JdbcToArrowConfig;
import org.apache.arrow.adapter.jdbc.JdbcToArrowConfigBuilder;
import org.apache.arrow.memory.BufferAllocator;
import org.apache.arrow.memory.RootAllocator;
import org.apache.arrow.vector.VectorSchemaRoot;
import org.apache.arrow.vector.ipc.ArrowStreamReader;

public final class JdbcHelpers {
    private JdbcHelpers() {}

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
            JdbcParameterBinder binder =
                    JdbcParameterBinder.builder(statement, root).bindAll().build();
            while (reader.loadNextBatch()) {
                binder.reset();
                while (binder.next()) {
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

    private static double elapsedSeconds(long startNanos) {
        return (System.nanoTime() - startNanos) / 1_000_000_000.0;
    }
}
