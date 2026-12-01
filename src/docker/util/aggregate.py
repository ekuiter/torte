#!/usr/bin/env python3

"""Aggregate Torte tables and move their stage files without per-row shell calls.

The Bash helper aggregate-helper invokes this script in the util container.
The tables command writes a merged table to stdout; the move command relocates
one input stage's regular files into the aggregate stage.
Source labels are computed by the Bash caller, which retains support for lambdas.

Torte tables contain literal comma-separated fields, without CSV quoting. Values
stay as strings, including empty cells, NA, leading zeros, and large integers.
The tables command holds only headers and the current row in memory and never
deduplicates rows.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys


def read_header(stream):
    """Read one header, retaining literal quotes and carriage returns."""
    return stream.readline().removesuffix("\n").split(",")


def aggregate(files, source_field="", source_values=(), file_fields=None,
              directory_field="", path_separator="/", output=None):
    """Project input rows onto their common fields and write one combined table.

    files is a nonempty sequence of paths. Common columns are sorted, while rows
    retain input order and multiplicity. A nonempty source_field appends a column
    whose value is constant per file; source_values must follow the files order.

    file_fields selects comma-separated column names to prefix with the original
    directory_field value and path_separator. Selected names absent from the
    output columns are ignored. An empty context
    produces just the separator before the value, including for empty values.

    file_fields=None performs table aggregation alone. An explicit string, even
    an empty one, also applies the stage path rewrite's whitespace handling.
    Input follows Bash read/cut conventions: outer spaces and tabs are stripped,
    short rows yield empty fields, and delimiter-free rows repeat their value
    in every common column. An unterminated final row is skipped. output
    defaults to stdout and must accept text writes.

    Raises ValueError for missing common fields, a source label count mismatch, or a
    missing context column used by a selected file field. File errors propagate
    to the caller.
    """
    output = sys.stdout if output is None else output
    if source_field and len(source_values) != len(files):
        raise ValueError("Expected one source value per input file.")

    headers = []
    for file in files:
        with open(file, newline="") as stream:
            headers.append(read_header(stream))
    common = set(headers[0])
    for header in headers[1:]:
        common.intersection_update(header)
    if not common or common == {""}:
        raise ValueError("Expected at least one common field.")
    fields = sorted(common)
    output_fields = fields + ([source_field] if source_field else [])
    mutated = [i for i, field in enumerate(output_fields)
               if field in (file_fields or "").split(",") and field]
    context_index = None
    if mutated and directory_field:
        if directory_field not in output_fields:
            raise ValueError(f"Table field {directory_field} does not exist.")
        context_index = output_fields.index(directory_field)

    output.write(",".join(output_fields) + "\n")
    for file_index, (file, header) in enumerate(zip(files, headers)):
        # resolve column positions once per file, rather than once per cell
        indices = [header.index(field) for field in fields]
        with open(file, newline="") as stream:
            next(stream, None)
            for line in stream:
                # match bash read's whitespace handling and newline requirement
                if not line.endswith("\n"):
                    continue
                values = line[:-1].strip(" \t").split(",")
                row = [values[i] if i < len(values) else "" for i in indices]
                # cut passes delimiter-free lines through for every selected field
                if len(values) == 1:
                    row = values * len(indices)
                if source_field:
                    row.append(source_values[file_index])
                if file_fields is not None:
                    # the stage's path rewrite also reads the projected row with bash read
                    row[0] = row[0].lstrip(" \t")
                    row[-1] = row[-1].rstrip(" \t")
                # every rewritten field uses the context before any fields are changed
                context = row[context_index] if context_index is not None else ""
                for i in mutated:
                    row[i] = context + path_separator + row[i]
                output.write(",".join(row) + "\n")


def move_files(source, output, prefix, path_separator, excluded):
    """Move regular files below source into output, retaining relative paths.

    A nonempty prefix adds a stage component before each relative path, joined
    with path_separator. excluded contains basenames to retain at any depth,
    normally the stage's started/done markers. Symlinks and special files stay
    in source. CSVs and logs move unchanged alongside the other stage files.

    mv performs the actual moves, preserving its ownership, metadata, collision,
    and cross-filesystem behavior. Files with the same destination parent are
    batched, with bounded argument counts and sizes. Renamed files and existing
    destination directories are handled individually, as in mv source destination.

    Empty source directories are removed on a best-effort basis; mount roots
    and directories retaining markers or symlinks remain. A failed mv raises
    CalledProcessError and prevents the stage from being marked complete.
    """
    source = Path(source)
    output = Path(output)
    directories = set()
    pending = []
    pending_parent = None
    pending_bytes = 0

    def flush():
        nonlocal pending_bytes
        if pending:
            subprocess.run(["mv", "--", *pending, str(pending_parent)], check=True)
            pending.clear()
            pending_bytes = 0

    def fail(error):
        raise error

    for root, _, files in os.walk(source, topdown=False, onerror=fail):
        for name in files:
            file = Path(root) / name
            # match find -type f without following symlinks
            if name in excluded or file.is_symlink() or not file.is_file():
                continue
            relative = str(file.relative_to(source))
            relative = prefix + path_separator + relative if prefix else relative
            destination = Path(str(output) + "/" + relative)
            parent = destination.parent
            if parent not in directories:
                parent.mkdir(parents=True, exist_ok=True)
                directories.add(parent)
            # retain explicit targets for renamed files and existing destination directories
            if destination.name != file.name or destination.is_dir():
                flush()
                subprocess.run(["mv", "--", str(file), str(destination)], check=True)
                continue
            size = len(os.fsencode(file)) + 1
            # leave ample room for the environment and destination below ARG_MAX
            if parent != pending_parent or len(pending) >= 128 or pending_bytes + size > 32768:
                flush()
            pending_parent = parent
            pending.append(str(file))
            pending_bytes += size
        flush()
        try:
            os.rmdir(root)
        except OSError:
            # match the best-effort find -empty -delete cleanup
            pass


def main():
    """Parse the table aggregation and stage file movement commands."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    table = commands.add_parser(
        "tables", help="stream common columns and all input rows to stdout",
        description="Combine tables, optionally adding source labels and prefixing file fields.",
        epilog="Example: tables --source-field iteration --source-value 1 --source-value 2 "
               "--file-fields model_file --directory-field iteration --files run-1.csv run-2.csv")
    table.add_argument("--source-field", default="",
                       help="name of the appended source column; omitted by default")
    table.add_argument("--source-value", action="append", default=[],
                       help="constant source label; repeat once per file, in --files order")
    table.add_argument("--file-fields",
                       help="comma-separated columns to prefix; also enables stage whitespace handling")
    table.add_argument("--directory-field", default="",
                       help="column supplying path prefixes; empty by default")
    table.add_argument("--path-separator", default="/",
                       help="separator between the context value and file value (default: /)")
    table.add_argument("--files", nargs="+", required=True,
                       help="input table paths, in output row order")
    move = commands.add_parser(
        "move", help="relocate one stage's regular files",
        description="Move files while retaining excluded markers and symlinks in the input stage.",
        epilog="Example: move --source /home/input/run-1 --output /home/output "
               "--prefix 1 --exclude .stage_started --exclude .stage_done")
    move.add_argument("--source", required=True, help="input stage directory")
    move.add_argument("--output", required=True, help="aggregate stage directory")
    move.add_argument("--prefix", default="", help="stage component prepended to relative paths")
    move.add_argument("--path-separator", default="/",
                      help="separator between prefix and relative path (default: /)")
    move.add_argument("--exclude", action="append", default=[],
                      help="basename to retain at any depth; may be repeated")
    args = parser.parse_args()
    if args.command == "tables":
        aggregate(args.files, args.source_field, args.source_value,
                  args.file_fields, args.directory_field, args.path_separator)
    else:
        move_files(args.source, args.output, args.prefix, args.path_separator, set(args.exclude))


if __name__ == "__main__":
    main()
