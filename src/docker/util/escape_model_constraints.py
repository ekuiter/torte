#!/usr/bin/env python3
"""Encode variable names in model constraints without removing constraints.

Model readers can merge or reject names containing punctuation. Each name gets
a V_ prefix, and every non-ASCII-alphanumeric UTF-8 byte becomes _HH, including
underscores. Thus be@latin becomes V_be_40latin, while be_40latin becomes
V_be_5F40latin. The encoding is reversible and consistent across model files.

Constraint structure, operators, comments and blank lines are preserved. The
bare <unsupported> placeholder becomes a named Boolean variable, matching its
interpretation in Clausy. Unexpected constraint syntax fails explicitly.

Encoded models are cached separately from raw inputs. Each pass exports tables
for its requested models while retaining other cached models for later passes.
"""

import argparse
from contextlib import contextmanager
import csv
import hashlib
import json
from pathlib import Path
import re
import tempfile


COUNT_FIELDS = [
    "model_constraints_before", "model_constraints_after",
    "model_constraints_removed", "model_variables_renamed",
]
UNSAFE_CHARACTER = re.compile(r"[^A-Za-z0-9]")
CACHE_DIRECTORY = ".escape-cache"
# increment when the encoding or constraint interpretation changes
ENCODING_VERSION = 1


def encode_variable_name(name):
    """Encode a name injectively using only ASCII letters, digits and underscores."""
    # escape underscores too, so original names cannot impersonate escape sequences
    return "V_" + UNSAFE_CHARACTER.sub(
        lambda match: "".join(f"_{byte:02X}" for byte in match[0].encode("utf-8")), name,
    )


def constraint_variables(line):
    """Read balanced variables as (start, end, name), including bare placeholders."""
    variables = []
    index = 0
    depth = 0
    need_operand = True
    while index < len(line):
        if line[index].isspace():
            index += 1
            continue
        if line.startswith("def(", index):
            if not need_operand:
                raise ValueError("missing operator before def(...)")
            start = index + 4
            end = line.find(")", start)
            if end < 0:
                raise ValueError("unclosed def(...) variable")
            if "(" in line[start:end]:
                end = start
                name_depth = 1
                while end < len(line) and name_depth:
                    if line[end] == "(":
                        name_depth += 1
                    elif line[end] == ")":
                        name_depth -= 1
                    end += 1
                if name_depth:
                    raise ValueError("unclosed def(...) variable")
            else:
                end += 1
            name = line[start:end - 1]
            if not name:
                raise ValueError("empty def(...) variable")
            variables.append((index, end, name))
            index = end
            need_operand = False
        elif line.startswith("<unsupported>", index):
            if not need_operand:
                raise ValueError("missing operator before <unsupported>")
            end = index + len("<unsupported>")
            variables.append((index, end, "<unsupported>"))
            index = end
            need_operand = False
        elif line[index] in "!(":
            if not need_operand:
                raise ValueError("missing operator before expression")
            depth += line[index] == "("
            index += 1
        elif line[index] == ")":
            if need_operand or not depth:
                raise ValueError("unexpected closing parenthesis")
            depth -= 1
            index += 1
        elif line[index] in "&|":
            if need_operand:
                raise ValueError("missing operand")
            need_operand = True
            index += 1
        else:
            raise ValueError(f"unexpected token at column {index + 1}")
    if need_operand or depth:
        raise ValueError("incomplete constraint")
    return variables


def escape_model(source, destination, model_file, map_writer, *, encodings=None):
    """Stream a model, changing only variable names and recording their mapping."""
    encodings = {} if encodings is None else encodings
    constraints = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open(newline="") as stream, destination.open("w", newline="") as output:
        for number, line in enumerate(stream, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                output.write(line)
                continue
            try:
                variables = constraint_variables(line)
            except ValueError as error:
                raise ValueError(f"{model_file}:{number}: {error}") from error
            pieces = []
            previous_end = 0
            for start, end, name in variables:
                if name not in encodings:
                    encodings[name] = encode_variable_name(name)
                    map_writer.writerow([model_file, name, encodings[name]])
                pieces.extend((line[previous_end:start], "def(", encodings[name], ")"))
                previous_end = end
            pieces.append(line[previous_end:])
            output.write("".join(pieces))
            constraints += 1
    if not constraints:
        raise ValueError(f"{model_file}: model has no constraints")
    return [constraints, constraints, 0, len(encodings)]


def file_hash(path):
    """Hash file contents without loading the complete model into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def atomic_path(destination):
    """Publish a file only after its complete replacement has been written."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".escape-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        yield temporary
        temporary.chmod(0o644)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def escape_cached_model(source, destination, cache_file, model_file, map_writer):
    """Reuse a complete encoded model only while its input and output match."""
    source_hash = file_hash(source)
    cache = None
    try:
        candidate = json.loads(cache_file.read_text())
        counts = candidate["counts"]
        encodings = candidate["encodings"]
        if (
            candidate["version"] == ENCODING_VERSION
            and candidate["source_hash"] == source_hash
            and len(counts) == 4
            and all(isinstance(value, int) for value in counts)
            and counts[0] == counts[1] > 0
            and counts[2] == 0
            and counts[3] == len(encodings)
            and all(encoded == encode_variable_name(name) for name, encoded in encodings.items())
            and destination.is_file()
            and candidate["output_hash"] == file_hash(destination)
        ):
            cache = candidate
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if cache is not None:
        for name, encoded in cache["encodings"].items():
            map_writer.writerow([model_file, name, encoded])
        return cache["counts"], True

    encodings = {}
    with atomic_path(destination) as temporary:
        counts = escape_model(source, temporary, model_file, map_writer, encodings=encodings)
        cache = {
            "version": ENCODING_VERSION,
            "source_hash": source_hash,
            "output_hash": file_hash(temporary),
            "counts": counts,
            "encodings": encodings,
        }
    with atomic_path(cache_file) as temporary:
        temporary.write_text(json.dumps(cache, ensure_ascii=False))
    return counts, False


def escape_stage(input_directory, output_directory):
    """Encode requested models, retaining reusable files from previous passes."""
    input_directory = Path(input_directory)
    output_directory = Path(output_directory)
    if input_directory.resolve() == output_directory.resolve():
        raise ValueError("input and output directories must differ")
    with (input_directory / "output.csv").open(newline="") as stream:
        reader = csv.DictReader(stream, quoting=csv.QUOTE_NONE)
        fields = reader.fieldnames
        if not fields or "model_file" not in fields:
            raise ValueError("input table has no model_file column")
        rows = list(reader)
    output_directory.mkdir(parents=True, exist_ok=True)
    results = {}
    with atomic_path(output_directory / "output.variable-name-map.csv") as temporary, temporary.open("w", newline="") as stream:
        map_writer = csv.writer(stream, lineterminator="\n")
        map_writer.writerow(["model_file", "original_name", "encoded_name"])
        for row in rows:
            model_file = row["model_file"]
            if not model_file or model_file == "NA" or model_file.endswith("/NA"):
                continue
            path = Path(model_file)
            if path.is_absolute() or ".." in path.parts or path.suffix != ".model":
                raise ValueError(f"expected a relative .model path: {model_file}")
            if model_file not in results:
                results[model_file], reused = escape_cached_model(
                    input_directory / path,
                    output_directory / path,
                    output_directory / CACHE_DIRECTORY / path.with_suffix(".json"),
                    model_file,
                    map_writer,
                )
                constraints, _, _, variables = results[model_file]
                action = "reused" if reused else "encoded"
                print(f"{model_file}: {action} {variables} variables in {constraints} constraints", flush=True)
    with atomic_path(output_directory / "output.csv") as temporary, temporary.open("w", newline="") as stream:
        # torte tables use literal comma-separated fields, including literal quotes
        writer = csv.DictWriter(
            stream, fieldnames=fields + [field for field in COUNT_FIELDS if field not in fields],
            quoting=csv.QUOTE_NONE, quotechar=None, lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            row.update(zip(COUNT_FIELDS, results.get(row["model_file"], [""] * len(COUNT_FIELDS))))
            writer.writerow(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    escape_stage(arguments.input, arguments.output)


if __name__ == "__main__":
    main()
