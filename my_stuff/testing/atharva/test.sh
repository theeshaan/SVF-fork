#!/usr/bin/env bash
# author : Atharva Joshi

# Exit immediately if a command exits with a non-zero status
set -e

# Validate arguments
if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <path_to_c_file>"
    exit 1
fi

# Extract the base name without the extension (.c)
# Example: "path/to/test.c" -> "test"
filename=$(basename "$1" .c)
# variable_name="$2"

# 1. Compile C source to LLVM bitcode (.bc)
./llvm-18.1.0.obj/bin/clang -g -Xclang -disable-O0-optnone -fno-discard-value-names -emit-llvm -c "./my_stuff/testing/atharva/c_codes/${filename}.c" -o "./my_stuff/testing/atharva/auxiliary_files/${filename}.bc"

# 2. (Optional/Place for PTA step)
# NOTE: Ensure your .pta file is generated here before running python.
# Example: opt -load-pass-plugin=... -passes=... "${filename}.bc" -o "${filename}.pta"
# callgraph is dumped in the pwd of the calling shell process
./Release-build/bin/wpa -ander -stat=false -print-all-pts -dump-callgraph ./my_stuff/testing/atharva/auxiliary_files/${filename}.bc > ./my_stuff/testing/atharva/auxiliary_files/${filename}.pta

# 3. Run the extractor script
# fis_extractor reads callgraph from the pwd of calling shell process
python3 ./my_stuff/fis_extractor.py "./my_stuff/testing/atharva/auxiliary_files/${filename}" # -q "${variable_name}"