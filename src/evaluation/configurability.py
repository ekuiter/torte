"""Evaluation helpers intended only for the PhD thesis chapter 4 notebooks (4a/4b)."""


def prepare_feature_jaccard_data(df_features):
    labels = {
        "extracted_features_jaccard": "F<sub>extracted</sub>",
        "all_variables_jaccard": "V<sub>all</sub>",
        "variables_jaccard": "V",
        "feature_variables_jaccard": "FV",
        "undead_feature_variables_jaccard": "FV<sub>undead</sub>",
        "all_feature_variables_jaccard": "F<sub>all</sub>",
        "features_jaccard": "F",
    }
    data = pd.melt(df_features, id_vars=["extractor"], value_vars=list(labels))
    data["variable"] = data["variable"].replace(labels)
    return data

def prepare_total_feature_series(df_features, df_kconfig):
    group_columns = [column for column in ["system", "extractor", "revision"] if column in df_features]
    # partial revisions retain the feature union of their available architectures
    total = df_features.groupby(group_columns).agg({"#total_features": "min"}).reset_index()
    merge_columns = [column for column in ["system", "committer_date", "revision"] if column in df_kconfig]
    return pd.merge(df_kconfig[merge_columns].drop_duplicates(), total)

def print_extractor_jaccard_summary(df_extractor_comparison):
    print("extractor comparison:")
    values = df_extractor_comparison["extractor_jaccard"]
    print("min=" + str(values.min()))
    print("median=" + str(values.median()))
    print("max=" + str(values.max()))

def prepare_feature_variable_share_data(df_features):
    labels = {
        "#dead_feature_variables": "FV<sub>dead</sub>",
        "#core_feature_variables": "FV<sub>core</sub>",
        "#constrained_feature_variables": "FV<sub>constrained</sub>",
        "#unconstrained_feature_variables": "F<sub>unconstrained</sub>",
    }
    work = df_features[~df_features["#features"].isna()].assign(
        **{
            "#dead_feature_variables": df_features["#dead_feature_variables"] / df_features["#ALL_feature_variables"],
            "#core_feature_variables": df_features["#core_feature_variables"] / df_features["#ALL_feature_variables"],
            "#constrained_feature_variables": df_features["#constrained_feature_variables"] / df_features["#ALL_feature_variables"],
            "#unconstrained_feature_variables": df_features["#unconstrained_feature_variables"] / df_features["#ALL_feature_variables"],
        }
    )
    data = pd.melt(work, id_vars=["extractor"], value_vars=list(labels))
    data["variable"] = data["variable"].replace(labels)
    return data

def prepare_unconstrained_model_counts(df_solve, df_features):
    model_keys = ["system", "revision", "architecture", "extractor"]
    if "model_file" in df_solve and "model_file" in df_features:
        model_keys.append("model_file")
    feature_counts = df_features[
        [*model_keys, "#features", "unconstrained_bools", "unconstrained_tristates"]
    ].drop_duplicates(model_keys)
    df_solve_unconstrained = df_solve.merge(feature_counts, on=model_keys, how="left", validate="many_to_one")
    df_solve_unconstrained["model_count_unconstrained"] = df_solve_unconstrained.apply(
        lambda row: (
            str(
                int(row["sharp_sat"])
                * (2 ** int(row["unconstrained_bools"]))
                * (3 ** int(row["unconstrained_tristates"]))
            )
            if pd.notna(row["sharp_sat"]) and row["sharp_sat"] != ""
            and pd.notna(row["unconstrained_bools"]) and pd.notna(row["unconstrained_tristates"])
            else pd.NA
        ),
        axis=1,
    )
    df_solve_unconstrained["model_count_unconstrained_log10"] = (
        df_solve_unconstrained["model_count_unconstrained"].fillna("").map(big_log10)
    )
    df_solve_unconstrained["similarity"] = df_solve_unconstrained.apply(
        lambda row: (
            int(row["sharp_sat"]) / int(row["model_count_unconstrained"])
            if pd.notna(row["model_count_unconstrained"]) and int(row["model_count_unconstrained"]) > 0
            else pd.NA
        ),
        axis=1,
    )

    pivot_index = [column for column in ["system", "revision", "architecture"] if column in df_solve_unconstrained]
    comparison_counts = (
        df_solve_unconstrained[
            [*pivot_index, "extractor", "model_count_unconstrained_log10"]
        ]
        .dropna()
        .groupby([*pivot_index, "extractor"], as_index=False)
        .agg(
            model_count_unconstrained_log10=(
                "model_count_unconstrained_log10",
                lambda values: values.iloc[0] if values.nunique() == 1 else pd.NA,
            )
        )
        .dropna()
    )
    extractor_comparison = pd.pivot(
        comparison_counts,
        index=pivot_index,
        columns="extractor",
        values="model_count_unconstrained_log10",
    ).reindex(columns=EXTRACTOR_ORDER).dropna()
    extractor_comparison = (
        extractor_comparison["KConfigReader"] / extractor_comparison["KClause"].replace(0, np.nan)
    )
    return df_solve_unconstrained, extractor_comparison

def print_extractor_model_count_comparison(extractor_comparison):
    print("extractor comparison:")
    print("min=" + str(extractor_comparison.min()))
    print("median=" + str(extractor_comparison.median()))
    print("max=" + str(extractor_comparison.max()))


def plot_feature_candidates(data, *, output_name=None, height=270):
    """Compare candidate feature sets with the computed features."""
    fig = extractor_box(
        prepare_feature_jaccard_data(data), x="variable", y="value", range_y=[0, 1],
        facet_col="extractor",
        labels={"value": "Jaccard Similarity to Features (F)", "variable": "Set of Candidate Features"},
        category_orders={"variable": ["F<sub>extracted</sub>", "V<sub>all</sub>", "V", "FV",
                                      "FV<sub>undead</sub>", "F<sub>all</sub>", "F"]},
    )
    fig.update_traces(width=0.5)
    percentage_y_axis(fig)
    show(fig, output_name, height=height, width=600, margin=dict(l=0, r=0, t=20, b=0))
    return fig


def plot_feature_variable_shares(data, *, output_name=None, height=270):
    """Show the core, dead, unconstrained, and constrained variable shares."""
    fig = extractor_box(
        prepare_feature_variable_share_data(data), x="variable", y="value", range_y=[0, 1],
        labels={"value": "Share of All Feature Variables (FV<sub>all</sub>)",
                "variable": "Level of Feature Configurability"},
        category_orders={"variable": ["FV<sub>core</sub>", "FV<sub>dead</sub>",
                                      "F<sub>unconstrained</sub>", "FV<sub>constrained</sub>"]},
    )
    percentage_y_axis(fig)
    style_box(fig, legend_position="topleft")
    show(fig, output_name, height=height, width=500)
    return fig


def plot_feature_types(data, *, output_name=None, range_y=None):
    """Show feature types for one system across its revisions and contexts."""
    fig = px.bar(
        data, x="type", y="value", range_y=range_y, color="variable", text="ratio", barmode="group",
        labels=PLOT_LABELS | {"type": "Feature Type", "value": "Total Number of Features",
                              "variable": "Configurability"},
    )
    fig.update_traces(textposition="outside", textangle=0, textfont_size=12, cliponaxis=False)
    fig.update_layout(uniformtext_minsize=12, uniformtext_mode="show")
    style_legend(fig, "topright")
    show(fig, output_name, width=500, height=200)
    return fig


def prepare_system_state_data(models, dimacs, backbone, solvers):
    """Classify each system revision using observed pipeline results."""
    keys = ["system", "revision"]
    state = models[keys + ["committer_date"]].drop_duplicates()
    for name, data, column in [
        ("transformed", dimacs, "dimacs_file"),
        ("backbone", backbone, "backbone.dimacs_file"),
        ("counted", solvers, "sharp_sat"),
    ]:
        success = has_output_file(data[column]) if name != "counted" else data[column].notna()
        flags = data.assign(success=success).pivot_table(
            index=keys, columns="extractor", values="success", aggfunc="any", fill_value=False,
        ).reindex(columns=EXTRACTOR_ORDER, fill_value=False)
        state = state.merge(flags.add_suffix(f"_{name}").reset_index(), on=keys, how="left")
    flags = [column for column in state if column.endswith(("_transformed", "_backbone", "_counted"))]
    state[flags] = state[flags].fillna(False).astype(bool)
    kcr, kcl = state["KConfigReader_counted"], state["KClause_counted"]
    both_transformed = state["KConfigReader_transformed"] & state["KClause_transformed"]
    both_backbone = state["KConfigReader_backbone"] & state["KClause_backbone"]
    # a missing backbone can also indicate a timeout, so do not infer unsatisfiability
    state["state"] = np.select(
        [kcr & kcl, kcl, kcr, ~both_transformed, ~both_backbone],
        ["Countable (Both)", "Countable (KClause)", "Countable (KConfigReader)",
         "CNF unavailable", "Backbone unavailable"],
        default="Uncountable (Both)",
    )
    state["size"] = state["state"].map({
        "Countable (Both)": 1, "Countable (KClause)": 1, "Countable (KConfigReader)": 1,
        "Uncountable (Both)": 0.1, "Backbone unavailable": 0.5, "CNF unavailable": 2.5,
    })
    return state


def plot_configurability_timeline(data, *, entity="system"):
    """Build a release timeline with one row per system or architecture."""
    first = data.groupby(entity)["committer_date"].min().sort_values()
    states = ["Countable (Both)", "Countable (KClause)", "Countable (KConfigReader)",
              "Uncountable (Both)", "Unsatisfiable (KConfigReader)", "Unextractable (Both)",
              "Backbone unavailable", "CNF unavailable"]
    symbols = ["circle-open", "circle-open", "diamond-open", "line-ew", "line-ns", "x-thin", "line-ns", "x-thin"]
    fig = px.scatter(
        data, x="committer_date", y=entity, color="state", symbol="state", size="size", size_max=6.5,
        hover_data=["revision"], labels=PLOT_LABELS | {"committer_date": "Year", "state": ""},
        category_orders={entity: list(first.index), "state": states},
        symbol_map=dict(zip(states, symbols)),
        color_discrete_map=dict(zip(states, [COLOR_ORDER[0], COLOR_ORDER[1], COLOR_ORDER[2],
                                             COLOR_ORDER[0], COLOR_ORDER[1], COLOR_ORDER[0],
                                             COLOR_ORDER[1], COLOR_ORDER[0]])),
    )
    for name, date in first.items():
        fig.add_annotation(x=date, y=name, text=name, showarrow=False, xshift=-5,
                           font_size=10, xanchor="right", font_color="black")
    fig.update_yaxes(showticklabels=False)
    fig.update_traces(line_color="rgba(0,0,0,1)")
    year_x_axis(fig)
    style_scatter(fig, marker_size=None, legend_position="bottomleft")
    return fig


def consistent_model_counts(data):
    """Keep one count per model only when successful solvers agree."""
    keys = ["system", "revision", "architecture", "extractor"]
    if "model_file" in data:
        keys.append("model_file")
    successful = data.loc[data["model_count_unconstrained"].notna()].copy()
    agreement = successful.groupby(keys)["model_count_unconstrained"].transform("nunique").eq(1)
    if (~agreement).any():
        print(f"Omitted {len(successful.loc[~agreement, keys].drop_duplicates())} models with conflicting counts")
    return successful.loc[agreement].drop_duplicates(keys)


def plot_system_configurability(features, counts, system):
    """Build separate feature and configuration histories for one system."""
    feature_data = features.loc[features["system"].eq(system)].sort_values("committer_date")
    count_data = counts.loc[counts["system"].eq(system)].sort_values("committer_date")
    figures = {}
    for name, data, column, label in [
        ("features", feature_data, "#features", "Number of Features"),
        ("configurations", count_data, "model_count_unconstrained_log10", "Number of Configurations"),
    ]:
        fig = px.scatter(
            data, x="committer_date", y=column, color="extractor", title=f"{system}: {name}",
            hover_data=["revision"], category_orders={"extractor": EXTRACTOR_ORDER},
            color_discrete_map=EXTRACTOR_COLOR_MAP, labels=PLOT_LABELS | {column: label},
        )
        if name == "configurations":
            log10_y_axis(fig)
        else:
            fig.update_yaxes(rangemode="tozero")
        style_scatter(fig, legend_position="topleft")
        year_x_axis(fig)
        show(fig, height=300, width=800, margin=dict(l=0, r=0, t=35, b=0))
        figures[name] = fig
    return figures


def plot_configurability_overviews(features, counts):
    """Show all systems over time, faceted by extractor with stable system colors."""
    systems = sorted(features["system"].unique())
    colors = dict(zip(systems, color_cycle(len(systems))))
    # distinguish systems sharing a hue with redundant markers and line patterns
    symbols = ["circle", "square", "diamond", "triangle-up"]
    dashes = ["solid", "dash", "dot", "dashdot"]
    symbol_map = {system: symbols[index // len(COLOR_ORDER) % len(symbols)] for index, system in enumerate(systems)}
    dash_map = {system: dashes[index // len(COLOR_ORDER) % len(dashes)] for index, system in enumerate(systems)}
    keys = ["system", "revision", "architecture", "extractor", "model_file"]
    configurations = features[keys + ["committer_date"]].merge(
        counts[keys + ["model_count_unconstrained_log10"]], on=keys, how="left", validate="one_to_one",
    )
    figures = {}
    for name, data, column, label in [
        ("features", features, "#features", "Number of Features"),
        ("configurations", configurations, "model_count_unconstrained_log10", "Number of Configurations"),
    ]:
        fig = px.line(
            data.sort_values("committer_date"), x="committer_date", y=column,
            color="system", facet_col="extractor", markers=True,
            symbol="system", symbol_map=symbol_map, line_dash="system", line_dash_map=dash_map,
            hover_data=["revision"], color_discrete_map=colors,
            category_orders={"system": systems, "extractor": EXTRACTOR_ORDER},
            labels=PLOT_LABELS | {column: label}, log_y=name == "features",
        )
        fig.update_traces(connectgaps=False, line_width=1)
        if name == "configurations":
            log10_y_axis(fig)
        year_x_axis(fig)
        style_scatter(fig, marker_size=3, legend_position="right")
        show(fig, width=1200, height=650, margin=dict(l=0, r=0, t=30, b=0))
        figures[name] = fig
    return figures
