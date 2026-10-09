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

import os


def quoted_identifier(parts, quote_char='"'):
    return ".".join(
        f"{quote_char}{part}{quote_char}" for part in parts if part is not None
    )


def get_git_sha():
    """Get the current git commit SHA for reproducibility from environment variable.

    Returns:
        str: Git commit SHA from BENCHMARK_GIT_SHA env var, or None if not set
    """
    return os.getenv("BENCHMARK_GIT_SHA")
