#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
for sketch in HEATING RIG STIRRER PUMPS; do
  c++ -std=c++17 -Wall -Wextra -Werror -Ibench/tests/fakes "-DTEST_$sketch" \
    bench/tests/test_bench.cpp -o "$temp/$sketch"
  "$temp/$sketch"
  echo "$sketch passed"
done
for test in bench/tests/test_rigbench_ph.cpp firmware/test_command.cpp firmware/test_snapshot.cpp; do
  c++ -std=c++11 -Wall -Wextra -Werror -Ifirmware/libraries/WaterRigSnapshot/src "$test" -o "$temp/check"
  "$temp/check"
  echo "$test passed"
done
