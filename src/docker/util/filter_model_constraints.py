#!/usr/bin/env python3
"""Prepare common input for Chapter 3b's CNF transformation comparison.

Deviations come from input parsing:

* axTLS and L4Re: replacing punctuation with underscores merges distinct names.
* EmbToolkit: FeatJAR drops 14 constraints with parentheses inside names;
  FeatureIDE drops 532, also rejecting names containing @. This explains
  clausy's 1/16 ratio to Z3 and FeatureIDE's 1.098419189453125 ratio.
* Crosstool-ng: FeatJAR drops 146 constraints with unsupported names, explaining
  clausy's approximately 8.88e-13 ratio to Z3.
* Barebox: def(OPTEE==CONFIG_ARM_SCMI_PROTOCOL) becomes a Boolean equivalence
  instead of remaining an atom.
* TizenRT: two constraints containing M25P_MANUFACTURER=="0x1c" are rejected.
* Local integration testing also found that the <unsupported> placeholder
  fails KConfigReader's parser after FeatureIDE serialization.

Remove entire constraints containing nested parentheses in names, names that
remain non-word characters after the Java readers' punctuation replacements,
the <unsupported> placeholder, or the special ==CONFIG_ rewrite. Also remove
every constraint mentioning either name in a model-wide normalization collision.
Ordinary non-Boolean value predicates remain when their names meet these rules.
Unexpected syntax fails explicitly; retained lines and comments are unchanged.

output.csv preserves extraction metadata and adds before/after/removal counts,
including overlapping counts per reason. Extraction-size columns still describe
the original model. output.removed-constraints.csv records each removed line,
its original model path and line number, and its reason(s).

This should only be used to evaluate and compare CNF transformations because
the resulting models are slightly less accurate than the original models.
"""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re


REASONS = (
    "nested_parentheses", "unsupported_name", "unsupported_placeholder",
    "equivalence_rewrite", "name_collision",
)
COUNT_FIELDS = ["model_constraints_before", "model_constraints_after", "model_constraints_removed"] + [
    f"model_constraints_removed_{reason}" for reason in REASONS
]
PUNCTUATION = str.maketrans({char: "_" for char in "=:. ,/\\-"})
WORD = re.compile(r"[A-Za-z0-9_]+\Z")
EQUIVALENCE = re.compile(r"[^()]*==CONFIG_")


def constraint_atoms(line):
    """Read balanced def(...) atoms and bare placeholders."""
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
            atoms.append(name)
            index = end
            need_atom = False
        elif line.startswith("<unsupported>", index):
            if not need_atom:
                raise ValueError("missing operator before <unsupported>")
            atoms.append("<unsupported>")
            index += len("<unsupported>")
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


def filter_model(source, destination, model_file, removed_writer):
    """Preserve retained lines verbatim and report every removed constraint."""
    names = set()
    # two passes avoid retaining the whole model in memory
    def read_lines():
        with source.open(newline="") as stream:
            for number, line in enumerate(stream, 1):
                if not line.strip() or line.lstrip().startswith("#"):
                    yield number, line, None
                    continue
                try:
                    yield number, line, constraint_atoms(line)
                except ValueError as error:
                    raise ValueError(f"{model_file}:{number}: {error}") from error

    for _, _, atoms in read_lines():
        names.update(atoms or [])

    # remove every occurrence of either name, not just constraints mentioning both
    normalized_names = defaultdict(set)
    for name in names:
        normalized_names[name.translate(PUNCTUATION)].add(name)
    collisions = {name for group in normalized_names.values() if len(group) > 1 for name in group}
    name_reasons = {}
    for name in names:
        reasons = set()
        if name == "<unsupported>":
            reasons.add("unsupported_placeholder")
        elif "(" in name or ")" in name:
            reasons.add("nested_parentheses")
        elif not WORD.fullmatch(name.translate(PUNCTUATION)):
            reasons.add("unsupported_name")
        if EQUIVALENCE.match(name):
            reasons.add("equivalence_rewrite")
        if name in collisions:
            reasons.add("name_collision")
        name_reasons[name] = reasons
    counts = Counter()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="") as output:
        for number, line, atoms in read_lines():
            if atoms is None:
                output.write(line)
                continue
            reasons = set()
            for name in atoms:
                reasons.update(name_reasons[name])
            counts["before"] += 1
            if reasons:
                counts["removed"] += 1
                counts.update(reasons)
                removed_writer.writerow([
                    model_file, number, ";".join(reason for reason in REASONS if reason in reasons),
                    line.rstrip("\r\n"),
                ])
            else:
                counts["after"] += 1
                output.write(line)
    if not counts["after"]:
        raise ValueError(f"{model_file}: filtering removed every constraint")
    return [counts[key] for key in ("before", "after", "removed", *REASONS)]


def filter_stage(input_directory, output_directory):
    """Copy filtered models with their original paths and extraction metadata."""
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
    with (output_directory / "output.removed-constraints.csv").open("w", newline="") as stream:
        removed_writer = csv.writer(stream, lineterminator="\n")
        removed_writer.writerow(["model_file", "line_number", "reasons", "constraint"])
        for row in rows:
            model_file = row["model_file"]
            if not model_file or model_file == "NA" or model_file.endswith("/NA"):
                continue
            path = Path(model_file)
            if path.is_absolute() or ".." in path.parts or path.suffix != ".model":
                raise ValueError(f"expected a relative .model path: {model_file}")
            if model_file not in results:
                results[model_file] = filter_model(
                    input_directory / path, output_directory / path, model_file, removed_writer,
                )
                print(f"{model_file}: removed {results[model_file][2]} of {results[model_file][0]} constraints", flush=True)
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
    filter_stage(arguments.input, arguments.output)


if __name__ == "__main__":
    main()
