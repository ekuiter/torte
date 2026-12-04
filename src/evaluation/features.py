import pandas as pd


def discard_incomplete_feature_statistics(data):
    """Mark per-model feature counts unavailable when their backbone data is missing."""
    missing = data["#feature_variables"].isna()
    dependent_columns = [
        "extracted_features_jaccard",
        "all_variables_jaccard",
        "variables_jaccard",
        "feature_variables_jaccard",
        "undead_feature_variables_jaccard",
        "all_feature_variables_jaccard",
        "features_jaccard",
        "#core_feature_variables",
        "#dead_feature_variables",
        "#constrained_feature_variables",
        "#undead_feature_variables",
        "#all_feature_variables",
        "#ALL_feature_variables",
        "#features",
        "#core_features",
        "#constrained_features",
        "#added_features",
        "#removed_features",
    ]
    data.loc[missing, [column for column in dependent_columns if column in data]] = pd.NA

    # retain revision totals computed from the available architecture feature sets
    return data


def load_feature_data(models, output_dir=None, *, systems=None):
    """Load feature statistics for all or selected systems and join their models."""
    def read(file):
        return select_systems(read_dataframe(
            "compute_feature_statistics", file=file, output_directory=output_dir,
            committer_dates=False,
        ), systems)

    feature_statistics = normalize_tool_columns(normalize_architectures(read("output")))
    discard_incomplete_feature_statistics(feature_statistics)
    df_extractor_comparison = read("output.extractor-comparison")
    df_configs_configurable = read("output.configs-configurable")
    df_config_types_statistics = read("output.feature-type-statistics")
    potential_misses_grep = read("output.potential-misses-grep")
    potential_misses_kclause = read("output.potential-misses-kclause")

    df_configs_configurable["configurable"] = (
        df_configs_configurable["configurable"].astype(str).str.lower() == "true"
    )
    df_config_types_total = df_config_types_statistics.loc[
        df_config_types_statistics["variable"] == "config"
    ].copy()

    models = normalize_tool_columns(normalize_architectures(select_systems(models, systems)))
    model_keys = ["system", "revision", "architecture", "extractor"]
    if "model_file" in feature_statistics:
        model_keys.append("model_file")
    elif feature_statistics.duplicated(model_keys).any():
        raise ValueError(
            "Feature statistics have repeated model keys without model_file; "
            "rerun compute-feature-statistics to distinguish the model contexts."
        )
    df_features = models.merge(feature_statistics, on=model_keys, how="left", validate="many_to_one")
    if "committer_date" in df_features:
        df_features = df_features.sort_values("committer_date")
    return {
        "feature_statistics": feature_statistics,
        "df_features": df_features,
        "df_extractor_comparison": df_extractor_comparison,
        "df_configs_configurable": df_configs_configurable,
        "df_config_types_statistics": df_config_types_statistics,
        "df_config_types_total": df_config_types_total,
        "potential_misses_grep": potential_misses_grep,
        "potential_misses_kclause": potential_misses_kclause,
    }


def report_potential_misses(potential_misses_grep, potential_misses_kclause):
    """Report system-scoped misses, excluding Linux tests and missing models."""
    def details(misses):
        keys = ["system", "revision", "kconfig_file", "config"]
        configs = df_configs[keys].drop_duplicates().merge(
            misses[["system", "config"]].drop_duplicates(), on=["system", "config"],
        )
        return configs.merge(df_config_types[keys + ["type"]].drop_duplicates(), on=keys, how="left")

    grep = details(potential_misses_grep)
    kclause = details(potential_misses_kclause)
    linux = kclause["system"].eq("linux")
    linux_tests = linux & kclause["kconfig_file"].str.startswith(("Documentation/", "scripts/"), na=False)
    kclause = kclause.loc[~linux_tests].copy()
    kclause["architecture"] = ""
    linux = kclause["system"].eq("linux")
    kclause.loc[linux, "architecture"] = kclause.loc[linux, "kconfig_file"].str.extract(
        r"^arch/([^/]+)/", expand=False,
    ).fillna("")

    missing_models = df_features.loc[
        df_features["extractor"].eq("KClause") & df_features["#extracted_features"].isna(),
        ["system", "revision", "architecture"],
    ].drop_duplicates()
    kclause = kclause.merge(missing_models, on=["system", "revision", "architecture"], how="left", indicator=True)
    kclause = kclause.loc[kclause["_merge"].eq("left_only")].drop(columns=["architecture", "_merge"])
    for name, data in [("grep", grep), ("kclause", kclause)]:
        print(f"#potential misses ({name}): {len(data[['system', 'config']].drop_duplicates())}")
        print(data.drop_duplicates())
        print()
    return {"grep": grep, "kclause": kclause}
