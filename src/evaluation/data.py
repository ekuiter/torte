from math import log10

import os

from pathlib import Path

import numpy as np

import pandas as pd

LABEL_REPLACEMENTS = {
    "extract-kconfig-models-with-kconfigreader": "KConfigReader",
    "extract-kconfig-models-with-kclause": "KClause",
    "kconfigreader": "KConfigReader",
    "kclause": "KClause",
    "kmax": "KClause",
}

def configure_evaluation(pass_name=None, stage_keys=None, *, output_directory=None, stage_directories=None):
    """Configure a pass, container mount names, and optional data-directory overrides."""
    default = Path("/home/input") if os.getenv("INSIDE_STAGE") else (
        Path(get_stages_directory(pass_name=pass_name)) if output_directory is None else None
    )
    directory = Path(output_directory).expanduser() if output_directory is not None else default
    globals().update(
        evaluation_pass_name=pass_name,
        output_directory=directory,
        _evaluation_default_directory=default,
        _evaluation_directory_is_explicit=output_directory is not None,
        stage_mount_keys=dict(stage_keys or {}),
        stage_input_map={stage: Path(path).expanduser() for stage, path in (stage_directories or {}).items()},
    )
    return directory


def _stage_directory_below(stage, directory, pass_name=None):
    """Find one logical stage below a pass directory or a multi-pass root."""
    directory = Path(directory).expanduser()
    if pass_name and (directory / pass_name).is_dir():
        directory = directory / pass_name
    stage = stage.replace("-", "_")
    for name in [stage, stage.replace("_", "-")]:
        direct = directory / name
        if direct.is_dir():
            return direct
    direct = directory / stage
    matches = sorted(path for path in directory.glob(f"*_{stage}") if path.is_dir())
    if len(matches) > 1:
        raise ValueError(f"Ambiguous stage {stage!r} in {directory}: {matches}")
    return matches[0] if matches else direct


def stage_directory_for_dataframe(stage, output_directory=None, *, pass_name=None, key=None):
    """Resolve explicit directories before configured paths or automatic stage mounts."""
    selected_pass = pass_name or globals().get("evaluation_pass_name")
    if output_directory is not None:
        return _stage_directory_below(stage, output_directory, selected_pass)
    inside = bool(os.getenv("INSIDE_STAGE"))
    if inside and key is not None:
        return Path("/home/input") / key
    mapping = globals().get("stage_input_map", {})
    if stage in mapping:
        return Path(mapping[stage]).expanduser()
    directory = globals().get("output_directory")
    default = globals().get("_evaluation_default_directory", Path("/home/input") if inside else None)
    custom_directory = directory is not None and (
        globals().get("_evaluation_directory_is_explicit", False)
        or default is None or Path(directory) != Path(default)
    )
    if custom_directory:
        return _stage_directory_below(stage, directory, selected_pass)
    if inside:
        mount = globals().get("stage_mount_keys", {}).get(stage, stage.replace("_", "-"))
        return Path("/home/input") / mount
    if directory is None or pass_name is not None:
        directory = get_stages_directory(pass_name=selected_pass)
    return _stage_directory_below(stage, directory, selected_pass)


def stage_csv(stage, file="output", output_directory=None, *, pass_name=None, key=None):
    """Return a stage CSV path with the same resolution as read_dataframe()."""
    return stage_directory_for_dataframe(stage, output_directory, pass_name=pass_name, key=key) / f"{file}.csv"


def read_dataframe(stage=None, dtype=None, usecols=None, file=None, output_directory=None, *,
                   path=None, pass_name=None, key=None, committer_dates=True, **kwargs):
    """Read a logical stage or an explicit CSV, with optional date parsing and pandas options."""
    if (stage is None) == (path is None):
        raise ValueError("read_dataframe needs exactly one of stage or path")
    csv_path = Path(path).expanduser() if path is not None else stage_csv(
        stage, file or "output", output_directory, pass_name=pass_name, key=key,
    )
    # revisions can be numeric tags or hashes; keep their identity across stage joins
    csv_dtype = {"revision": "string"} | (dtype or {}) if dtype is None or isinstance(dtype, dict) else dtype
    df = pd.read_csv(csv_path, dtype=csv_dtype, usecols=usecols, **kwargs)
    if committer_dates and "committer_date_unix" in df:
        df["committer_date"] = pd.to_datetime(pd.to_numeric(df["committer_date_unix"], errors="coerce"), unit="s")
    return df


def big_log10(value):
    """Compute log10 for positive integer strings; missing and zero counts yield NaN."""
    if pd.isna(value) or value == "":
        return np.nan
    count = int(value)
    return log10(count) if count else np.nan

def process_model_count(df_solve, count_column="sharp_sat", date_column="committer_date"):
    """Add log10 model count and year columns used by several evaluations."""
    df_solve[f"{count_column}_log10"] = df_solve[count_column].apply(big_log10)
    if date_column in df_solve:
        df_solve["year"] = pd.to_datetime(df_solve[date_column]).dt.year
    return df_solve

def select_systems(data, systems=None):
    """Keep all systems, or select one system name or a collection of names."""
    if systems is None:
        return data
    names = [systems] if isinstance(systems, str) else systems
    return data.loc[data["system"].isin(names)].copy()


def normalize_architectures(data):
    """Preserve explicit architectures; use extraction context only for Linux."""
    data = data.copy()
    data["architecture"] = data["architecture"].astype("string").fillna("") if "architecture" in data else ""
    if "context" in data:
        linux = data["system"].eq("linux") & data["architecture"].eq("")
        data.loc[linux, "architecture"] = data.loc[linux, "context"].fillna("")
    return data


def load_configurability_data(output_dir=None, *, systems=None, peek=False):
    """Load configurability stage tables for all or selected systems.

    Linux architecture metadata is optional. Returned tables retain system keys;
    directory overrides apply only to this call, without changing notebook state.
    """
    def read(stage, file=None, **kwargs):
        return select_systems(
            read_dataframe(stage, file=file, output_directory=output_dir, **kwargs), systems,
        )

    df_statistics = read("read_statistics")
    dates = df_statistics[["system", "revision", "committer_date"]].drop_duplicates()
    df_kconfig = normalize_architectures(read("extract_kconfig_models"))
    if "committer_date" not in df_kconfig:
        df_kconfig = df_kconfig.merge(dates, on=["system", "revision"], how="left", validate="many_to_one")
    df_kconfig["year"] = df_kconfig["committer_date"].dt.year

    configs = []
    for file in ["output", "output.types"]:
        data = read("read_configs", file=file)
        # user-mode Linux declarations are outside the extracted architecture models
        linux_um = data["system"].eq("linux") & data["kconfig_file"].str.contains(
            r"(?:^|/)arch/um/", na=False,
        )
        data = data.loc[~linux_um].copy()
        if "committer_date" not in data:
            data = data.merge(dates, on=["system", "revision"], how="left", validate="many_to_one")
        configs.append(data)
    df_configs, df_config_types = configs

    df_architectures = pd.DataFrame(columns=["system", "revision", "architecture", "committer_date", "year"])
    if df_kconfig["system"].eq("linux").any() and stage_csv(
        "read_linux_architectures", output_directory=output_dir,
    ).is_file():
        df_architectures = read("read_linux_architectures")
        df_architectures = df_architectures.loc[df_architectures["system"].eq("linux")].sort_values("committer_date")
        df_architectures["year"] = df_architectures["committer_date"].dt.year

    df_dimacs = normalize_architectures(read("transform_to_dimacs"))
    df_backbone_dimacs = normalize_architectures(read("transform_dimacs_to_backbone_dimacs"))
    df_solve = normalize_architectures(read("solve_sharp_sat", dtype={"sharp_sat": "string"}))
    process_model_count(df_solve)

    tables = {
        "df_statistics": df_statistics,
        "df_architectures": df_architectures,
        "df_configs": df_configs,
        "df_config_types": df_config_types,
        "df_kconfig": normalize_tool_columns(df_kconfig),
        "df_dimacs": normalize_tool_columns(df_dimacs),
        "df_backbone_dimacs": normalize_tool_columns(df_backbone_dimacs),
        "df_solve": normalize_tool_columns(df_solve),
    }
    if peek:
        for name, column, message, kind in [
            ("df_kconfig", "model_file", "model extraction", "str"),
            ("df_dimacs", "dimacs_file", "CNF transformation", "str"),
            ("df_backbone_dimacs", "backbone.dimacs_file", "backbone transformation", "str"),
            ("df_solve", "sharp_sat_log10", "model counting", "na"),
        ]:
            peek_dataframe(tables[name], column, message, kind)
    return tables


def peek_dataframe(df, column, message, type="str", filter=None):
    """Print a compact success/failure summary for a stage dataframe."""
    filter = [name for name in (filter or ["system", "revision", "architecture", "extractor"]) if name in df]
    if type == "str":
        successful = has_output_file(df[column])
    else:
        successful = df[column].notna()
    success = df.loc[successful, filter]
    failure = df.loc[~successful, filter]
    print(f"{message}: {len(success)} successes, {len(failure)} failures")
    return success, failure

TRANSFORM_LABELS = {
    "transform-to-dimacs-with-featureide": "FeatureIDE",
    "transform-to-dimacs-with-kconfigreader": "KConfigReader",
    "transform-to-dimacs-with-clausy": "clausy",
    "transform-smt-to-dimacs-with-z3": "Z3",
    "model_to_dimacs_kconfigreader": "KConfigReader",
    "smt_to_dimacs_z3": "Z3",
}
SOLVER_LABELS = {"SAT4J.210": "09-Sat4j 2.1.0", "SAT4J.231": "11-Sat4j 2.3.1", "SAT4J.235": "14-Sat4j 2.3.5"}


def normalize_transformer(value):
    """Normalize an exact transformer identifier without editing paths."""
    return TRANSFORM_LABELS.get(str(value), str(value))


def solver_short(value):
    """Normalize a solver basename and its literal script suffix."""
    if pd.isna(value):
        return value
    name = str(value).rsplit("/", 1)[-1].removesuffix(".sh")
    return SOLVER_LABELS.get(name, name)


def normalize_tool_columns(df):
    """Normalize tool identifier columns while leaving formula paths untouched."""
    df = df.copy()
    if "extractor" in df:
        df["extractor"] = df["extractor"].replace(LABEL_REPLACEMENTS)
    if "dimacs_transformer" in df:
        df["dimacs_transformer"] = df["dimacs_transformer"].map(normalize_transformer)
    for column in ["dimacs_solver", "backbone.dimacs_solver"]:
        if column in df:
            df[column] = df[column].map(solver_short)
    return df


def is_output_file(value):
    """Check one output path without interpreting missing values as strings."""
    return not pd.isna(value) and str(value) not in ("", "NA") and not str(value).endswith("/NA")


def has_output_file(values):
    """Identify usable output paths, excluding missing and NA sentinels."""
    text = values.astype("string")
    return (values.notna() & text.ne("") & text.ne("NA") & ~text.str.endswith("/NA", na=False)).fillna(False)


def nanoseconds_to_seconds(values):
    """Convert numeric runtime scalars or series from nanoseconds to seconds."""
    return values / 1e9


def split_path_spec(value):
    """Expand a CSV path list or a colon/semicolon-separated path specification."""
    import re
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [part for item in value for part in split_path_spec(item)]
    return [part for part in re.split(r"[:;]", str(value)) if part]


def expand_csv_paths(value):
    """Expand CSV globs deterministically without duplicating files."""
    from glob import glob as csv_glob
    return sorted({Path(match) for item in split_path_spec(value) for match in csv_glob(str(item))})


def read_csv_inputs(value, *, kind=None):
    """Combine string-preserving CSV inputs and retain their source filenames."""
    paths = expand_csv_paths(value)
    frames = [read_dataframe(path=path, dtype=str, committer_dates=False).assign(_source_csv=str(path)) for path in paths]
    return (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()), paths


def datetime_days(values):
    """Convert dates to days since the Unix epoch for time regressions."""
    return pd.to_datetime(values).to_numpy(dtype="datetime64[D]").astype(float)
