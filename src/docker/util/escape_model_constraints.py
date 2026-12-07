#!/usr/bin/env python3
"""Escape model atoms for Chapter 3b without removing constraints.

The CNF input readers disagree on atom names: punctuation replacement merges
distinct names in axTLS and L4Re; parentheses and @ cause rejected constraints
in EmbToolkit and Crosstool-ng; ==CONFIG_ triggers a Boolean-equivalence rewrite
in Barebox; quoted values fail in TizenRT. The <unsupported> placeholder also
fails KConfigReader after FeatureIDE serialization. These are parsing issues.

Encode complete atom names before passing the same formula to every CNF tool.
Each name gets a V_ prefix; every non-ASCII-alphanumeric UTF-8 byte becomes _HH,
including underscores. Thus be@latin becomes V_be_40latin, while be_40latin
becomes V_be_5F40latin. The encoding is reversible and cannot merge names or
trigger the readers' special rewrites. The prefix also avoids reserved names
such as FeatureIDE's synthetic Root. Bare <unsupported> becomes a named atom,
matching clausy's propositional interpretation of that placeholder.

Only atom spellings change. Every constraint, operator, repeated occurrence,
comment and blank line remains. Encoding names preserves the propositional
formula up to a bijective variable renaming, rather than weakening it by
discarding whole constraints. Unexpected syntax fails explicitly.
"""

import argparse
import csv
from pathlib import Path
import re


COUNT_FIELDS = [
    "model_constraints_before", "model_constraints_after",
    "model_constraints_removed", "model_atoms_renamed",
]
UNSAFE_CHARACTER = re.compile(r"[^A-Za-z0-9]")


def encode_atom(name):
    """Encode a name injectively using only ASCII letters, digits and underscores."""
    # escape underscores too, so original names cannot impersonate escape sequences
    return "V_" + UNSAFE_CHARACTER.sub(
        lambda match: "".join(f"_{byte:02X}" for byte in match[0].encode("utf-8")), name,
    )


def constraint_atoms(line):
    """Read balanced atoms as (start, end, name), including bare placeholders."""
    atoms = []
    index = 0
    depth = 0
    need_atom = True
    while index < len(line):
        if line[index].isspace():
            index += 1
            continue
        if line.startswith("def(", index):
            if not need_atom:
                raise ValueError("missing operator before def(...)")
            start = index + 4
            end = line.find(")", start)
            if end < 0:
                raise ValueError("unclosed def(...) atom")
            if "(" in line[start:end]:
                end = start
                atom_depth = 1
                while end < len(line) and atom_depth:
                    if line[end] == "(":
                        atom_depth += 1
                    elif line[end] == ")":
                        atom_depth -= 1
                    end += 1
                if atom_depth:
                    raise ValueError("unclosed def(...) atom")
            else:
                end += 1
            name = line[start:end - 1]
            if not name:
                raise ValueError("empty def(...) atom")
            atoms.append((index, end, name))
            index = end
            need_atom = False
        elif line.startswith("<unsupported>", index):
            if not need_atom:
                raise ValueError("missing operator before <unsupported>")
            end = index + len("<unsupported>")
            atoms.append((index, end, "<unsupported>"))
            index = end
            need_atom = False
        elif line[index] in "!(":
            if not need_atom:
                raise ValueError("missing operator before expression")
            depth += line[index] == "("
            index += 1
        elif line[index] == ")":
            if need_atom or not depth:
                raise ValueError("unexpected closing parenthesis")
            depth -= 1
            index += 1
        elif line[index] in "&|":
            if need_atom:
                raise ValueError("missing operand")
            need_atom = True
            index += 1
        else:
            raise ValueError(f"unexpected token at column {index + 1}")
    if need_atom or depth:
        raise ValueError("incomplete constraint")
    return atoms


def escape_model(source, destination, model_file, map_writer):
    """Stream a model, changing only atom names and recording their mapping."""
    encodings = {}
    constraints = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open(newline="") as stream, destination.open("w", newline="") as output:
        for number, line in enumerate(stream, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                output.write(line)
                continue
            try:
                atoms = constraint_atoms(line)
            except ValueError as error:
                raise ValueError(f"{model_file}:{number}: {error}") from error
            pieces = []
            previous_end = 0
            for start, end, name in atoms:
                if name not in encodings:
                    encodings[name] = encode_atom(name)
                    map_writer.writerow([model_file, name, encodings[name]])
                pieces.extend((line[previous_end:start], "def(", encodings[name], ")"))
                previous_end = end
            pieces.append(line[previous_end:])
            output.write("".join(pieces))
            constraints += 1
    if not constraints:
        raise ValueError(f"{model_file}: model has no constraints")
    return [constraints, constraints, 0, len(encodings)]


def escape_stage(input_directory, output_directory):
    """Copy prepared models with their original paths and extraction metadata."""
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
    with (output_directory / "output.variable-name-map.csv").open("w", newline="") as stream:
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
                results[model_file] = escape_model(
                    input_directory / path, output_directory / path, model_file, map_writer,
                )
                constraints, _, _, atoms = results[model_file]
                print(f"{model_file}: encoded {atoms} atoms in {constraints} constraints", flush=True)
    with (output_directory / "output.csv").open("w", newline="") as stream:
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
