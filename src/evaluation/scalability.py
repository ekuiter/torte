"""Evaluation helpers intended only for the PhD thesis chapter 5 notebooks (5a/5b)."""


def load_time_travel_sat_chapter_data(*, systems=None):
    """Load chapter 5's SAT time-travel data from the current scalability pass."""
    df2, df2_sat, df2_dimacs = prepare_time_travel_sat_data(systems=systems)

    data = {"df2": df2, "df2_sat": df2_sat, "df2_dimacs": df2_dimacs}
    globals().update(data)
    print("unexpectedly unsatisfiable instances: " + str(len(df2[df2["sat"] == False])))
    return data

def get_year(d):
    try:
        return 2000 + int(d.split("-")[0])
    except Exception:
        if d == "IsaSAT" or d == "MergeSat":
            return 2023
        return int(d.split("-")[-1])

def scope_to(df, source_descriptor):
    if "extra" not in source_descriptor:
        df = df[df["source-analyzer"] != "extra"]
    if "extra" in source_descriptor and not source_descriptor.endswith("+timeout"):
        df = df[
            ~df["sat"].isna()
            | (
                ~df["dimacs_solver"].str.contains("unitwalk")
                & ~df["dimacs_solver"].str.contains("adaptg2wsat2011")
            )
        ]
    if source_descriptor.endswith("+timeout"):
        source_descriptor = source_descriptor[: -len("+timeout")]
    if source_descriptor.endswith("==2024"):
        df = df[df["year-analyzer"] == 2024]
        source_descriptor = source_descriptor[: -len("==2024")]
    if source_descriptor.endswith("!=2024"):
        df = df[df["year-analyzer"] != 2024]
        source_descriptor = source_descriptor[: -len("!=2024")]
    if source_descriptor.endswith("==2023"):
        df = df[df["year-analyzer"] == 2023]
        source_descriptor = source_descriptor[: -len("==2023")]
    if source_descriptor.endswith("!=2023"):
        df = df[df["year-analyzer"] != 2023]
        source_descriptor = source_descriptor[: -len("!=2023")]
    if len(source_descriptor) > 0:
        if source_descriptor == "sat-museum+competition":
            return df[
                (df["source-analyzer"] == "sat-museum")
                | ((df["source-analyzer"] == "sat-competition") & (df["year-analyzer"] >= 2023))
            ]
        df = df[df["source-analyzer"] == source_descriptor]
    return df

SAT_BEST_RUNTIME_GROUP_COLS = [
    "system",
    "year",
    "committer_date",
    "revision",
    "architecture",
    "extractor",
    "dimacs_transformer",
]

SAT_QUERY_SUM_GROUP_COLS = [
    "system",
    "year",
    "year-analyzer",
    "dimacs_solver",
    "source-analyzer",
    "committer_date",
    "revision",
    "architecture",
    "extractor",
    "dimacs_transformer",
]

def fastest_sat_rows(df, *, historical_only=False, group_cols=None, time_col="dimacs_solver_time"):
    group_cols = group_cols or SAT_BEST_RUNTIME_GROUP_COLS
    work = df.copy()
    if historical_only:
        work = work[work["year-analyzer"] <= work["year"]]
    return work.loc[work.groupby(group_cols)[time_col].idxmin()]

def print_sat_sloc_growth_statistics(df_kconfig):
    """Print the chapter 5 source-code growth correlation."""
    growth_data = df_kconfig.dropna(subset=["committer_date", "source_lines_of_code"])
    timestamps = growth_data["committer_date"].astype(int) // 10**9
    print(scipy.stats.pearsonr(timestamps, growth_data["source_lines_of_code"]))
    growth = scipy.stats.linregress(timestamps, growth_data["source_lines_of_code"])
    print(growth)
    print(growth.slope * 60 * 60 * 24 * 365.25)
    return growth

def print_basic_sat_runtime_statistics(df, source_descriptor="sat-competition"):
    data = scope_to(df, source_descriptor)
    print("median SAT solving time: " + str(nanoseconds_to_seconds(data["dimacs_solver_time"].median())))
    print(
        "percentage of SAT queries over one second: "
        + str(100 - scipy.stats.percentileofscore(nanoseconds_to_seconds(data["dimacs_solver_time"]), 1))
    )
    print(
        "percentage of SAT queries over half a second: "
        + str(100 - scipy.stats.percentileofscore(nanoseconds_to_seconds(data["dimacs_solver_time"]), 0.5))
    )
    print()
    print("median SAT solving per year:")
    for year in sorted(data["year"].dropna().unique()):
        print(f"{year}: " + str(nanoseconds_to_seconds(data[data["year"] == year]["dimacs_solver_time"].median())))
    return data

def plot_dimacs_transformer_effect_histogram(diagnostics, *, bin_width=0.05):
    df_current = diagnostics[diagnostics["significant"]]
    if df_current.empty:
        return None
    max_val = np.ceil(np.max(np.abs(df_current["effect_size"])) / bin_width) * bin_width
    start = -max_val - bin_width / 2
    end = max_val + bin_width / 2
    fig = px.histogram(
        df_current,
        x="effect_size",
        labels=PLOT_LABELS | {"effect_size": "Effect Size (Mann-Whitney U)"},
        color="extractor",
    )
    fig.update_traces(xbins=dict(start=start, end=end, size=bin_width))
    fig.update_layout(yaxis_title_text="#Extractor+Solver")
    show(fig, width=400, height=200)
    return fig

def normalize_sat_solver_columns(df):
    df = normalize_tool_columns(df)
    for column in ['context', 'architecture']:
        if column in df:
            df[column] = df[column].replace('i386', 'x86')
    return normalize_architectures(df) if "system" in df else df

def add_solver_year_and_source(df, source=None):
    df["year-analyzer"] = df["dimacs_solver"].apply(get_year)
    if source is None:
        df["source-analyzer"] = (
            df["dimacs_solver"].str.split("-", expand=True)[0].str.isdigit()
            .map({True: "sat-competition", False: "sat-museum"})
        )
        df.loc[df["dimacs_solver"].str.contains("Sat4j"), "source-analyzer"] = "FeatureIDE"
    else:
        df["source-analyzer"] = source
    return df

def prepare_time_travel_sat_data(*, systems=None):
    """Load and normalize SAT results from the current scalability pass."""
    df_sat = read_dataframe("solve_sat")
    df_dimacs = read_dataframe("transform_to_dimacs")
    df_dimacs = df_dimacs.loc[has_output_file(df_dimacs["dimacs_file"])].copy()

    df_sat = normalize_sat_solver_columns(df_sat)
    df_dimacs = normalize_sat_solver_columns(df_dimacs)
    df_sat["dimacs_query"] = "void"
    df_sat = add_solver_year_and_source(df_sat)
    df_dimacs["year"] = df_dimacs["committer_date"].apply(lambda date: int(date.year))

    df = df_sat.merge(df_dimacs, on=["dimacs_file"], how="inner", validate="many_to_one")
    df = select_systems(df, systems)
    df_dimacs = select_systems(df_dimacs, systems)
    return df, df_sat, df_dimacs

def generate_gradient():
    # retain chronological cohorts without repeating categorical colors across 25 years
    return (color_ramp(COLOR["black"], COLOR["gray"], 8)
            + color_ramp(COLOR["blue"], COLOR["sky_blue"], 10)
            + color_ramp(COLOR["vermillion"], COLOR["orange"], 7))

def lreplace(pattern, replacement, string):
    if string.startswith(pattern):
        return replacement + string[len(pattern) :]
    return string

def stats_table(df_stats, group_attributes=["color"]):
    f = lambda x: lreplace("0\\.", ".", x.replace("_", "\\_").replace("%", "\\%"))
    pf = lambda x: f(f"{x:.3f}")
    rf = lambda x: f(f"{x:.2f}")
    yf = lambda x: f(f"{x:.1%}")
    df = df_stats.copy()
    df = df.assign(noop="")
    if group_attributes is None:
        group_attributes = ["noop"]
    df = (
        df.groupby(group_attributes)
        .agg({"p": ["min", "median", "max"], "r": ["min", "median", "max"], "yearly": ["min", "median", "max"]})
        .reset_index()
    )
    latex_table = df.to_latex(index=False, formatters=[f, pf, pf, pf, rf, rf, rf, yf, yf, yf])
    print(latex_table)

def annotate_solvers(fig, df, ay=-15):
    fn1 = lambda prefix, label: "'" + str(label)[2:4]
    last_index = None
    last_value = None
    for idx, revision in enumerate(df["revision"].unique()):
        df_tmp = df[df["revision"] == revision]
        current_value = df_tmp["year-analyzer"].iat[0]
        height = 1 if idx % 2 == 0 or last_index < idx - 1 else 1.8
        if current_value != last_value:
            annotate_value(
                fig,
                "committer_date",
                "dimacs_solver_time",
                1,
                "",
                0,
                ay * height,
                "center",
                df_tmp,
                fn1,
                "year-analyzer",
                10,
                y_transform="log10_ns",
            )
            last_index = idx
        last_value = current_value

def plot_sat_runtime_history(
    df,
    x,
    legend_position=None,
    facet_col=None,
    facet_row=None,
    color=None,
    color_discrete_sequence=None,
    xshift=0,
    yshift=0,
    color_value=None,
    agg="median",
    remove_architecture=True,
    extractor_label="Extractor",
    extractor_labels=None,
    architecture_label="Architecture",
    architecture_labels=None,
    trend_statistics=True,
):
    extractor_labels = extractor_labels or EXTRACTOR_ORDER
    architecture_labels = architecture_labels or ["x86", "arm"]
    df_tmp = df.copy()
    df_tmp = (
        df_tmp.groupby(
            [column for column in [
                "system",
                "year",
                "year-analyzer",
                "committer_date",
                "revision",
                "architecture",
                "extractor",
                "dimacs_transformer",
                "dimacs_solver",
                "source-analyzer",
            ] if column in df_tmp]
        )
        .agg({"dimacs_solver_time": agg})
        .reset_index()
    )
    if remove_architecture:
        df_tmp = df_tmp[df_tmp["architecture"] == "x86"]
    df_tmp["facet"] = df_tmp["extractor"] + ", " + df_tmp["dimacs_transformer"]
    architecture_group = "architecture" if df_tmp["architecture"].ne("").any() else None

    df_stats = None
    if x == "committer_date" and trend_statistics:
        fig_ols = px.scatter(
            df_tmp,
            x=df_tmp[x],
            y=nanoseconds_to_seconds(df_tmp["dimacs_solver_time"]),
            facet_col=facet_col,
            facet_row=facet_row,
            color=color,
            symbol=architecture_group,
            log_y=True,
            trendline="ols",
            trendline_options=dict(log_y=True),
        )
        results = px.get_trendline_results(fig_ols)
        df_stats = []
        for i, r in enumerate(results.iloc):
            color_value = r[color] if color is not None else None
            facet_col_value = r[facet_col] if facet_col is not None else None
            facet_row_value = r[facet_row] if facet_row is not None else None
            symbol_value = r[architecture_group] if architecture_group else None
            fit = results.iloc[i]["px_fit_results"]
            if fit is None or len(fit.params) < 2:
                continue
            slope = fit.params[1]
            yearly = (10 ** (slope * pd.to_timedelta(1, unit="D").total_seconds() * 365.25)) - 1
            df_row = df_tmp
            if color_value is not None:
                df_row = df_row[df_row[color] == color_value]
            if facet_col_value is not None:
                df_row = df_row[df_row[facet_col] == facet_col_value]
            if facet_row_value is not None:
                df_row = df_row[df_row[facet_row] == facet_row_value]
            if symbol_value is not None:
                df_row = df_row[df_row["architecture"] == symbol_value]
            s = scipy.stats.pearsonr(
                df_row[x].astype(int) // 10**9,
                np.log10(nanoseconds_to_seconds(df_row["dimacs_solver_time"])),
            )
            df_stats.append(
                {
                    "yearly": yearly,
                    "r": s.statistic,
                    "p": s.pvalue,
                    "color": color_value,
                    "facet_col": facet_col_value,
                    "facet_row": facet_row_value,
                    "symbol": symbol_value,
                }
            )
        df_stats = pd.DataFrame(df_stats)

    fig = px.line(
        df_tmp,
        x=df_tmp[x],
        y=nanoseconds_to_seconds(df_tmp["dimacs_solver_time"]),
        labels=PLOT_LABELS | {
            "y": "SAT Runtime (log<sub>10</sub> s)",
            "facet": "Extractor, Transformation",
            "dimacs_solver": "SAT Solver",
            "architecture": architecture_label,
            "extractor": extractor_label,
            "dimacs_transformer": "Transformation",
            "year-analyzer": "Year of SAT Solver",
            "committer_date": "Year of Feature Model",
            "revision": "Revision",
        },
        hover_data=["revision", "dimacs_solver"],
        facet_col=facet_col,
        facet_row=facet_row,
        color=color,
        symbol=architecture_group,
        line_dash=architecture_group,
        symbol_sequence=["circle", "circle-open"],
        line_dash_sequence=["solid", "dot"],
        category_orders={
            "extractor": extractor_labels,
            "dimacs_transformer": ["KConfigReader", "Z3"],
            "architecture": architecture_labels,
            "facet": [
                "KConfigReader, KConfigReader",
                "KConfigReader, Z3",
                "KClause, KConfigReader",
                "KClause, Z3",
            ],
        },
        color_discrete_sequence=color_discrete_sequence,
        color_discrete_map=TRANSFORMER_COLOR_MAP if color == "dimacs_transformer" else EXTRACTOR_COLOR_MAP if color == "extractor" else None,
        log_y=True,
        markers=True,
    )

    runtime_y_axis(fig)
    fig.update_traces(line_width=1)
    style_scatter(fig, legend_position=legend_position, xshift=xshift, yshift=yshift)
    return fig, df_stats

def prepare_sat_iteration_effect_data(df, sources=("==2024", "!=2024")):
    frames = []
    for source in sources:
        work = scope_to(df.copy(), source)
        group_cols = ["system", "year", "revision", "architecture", "extractor", "dimacs_transformer", "dimacs_solver"]
        work["dimacs_solver_time_normalized"] = work[group_cols + ["dimacs_solver_time"]].groupby(group_cols).transform(
            lambda values: values / values.median()
        )
        work["dimacs_solver_time_z_score"] = work[group_cols + ["dimacs_solver_time"]].groupby(group_cols).transform(
            lambda values: (values - values.mean()) / values.std()
        )
        work["iteration-source"] = source
        frames.append(work)
    return pd.concat(frames, ignore_index=True)

def plot_sat_iteration_effect(data, *, y="dimacs_solver_time_normalized", output_name="factor-iteration", default_height=None, compact=False, width=100):
    default_height = default_height if default_height is not None else globals().get("default_height", 260)
    fig = px.box(
        data,
        facet_col="iteration-source",
        color="iteration-source",
        y=data[y],
        labels=PLOT_LABELS | {
            "dimacs_solver_time_normalized": "Relative Deviation (log<sub>10</sub>)",
            "dimacs_solver_time_z_score": "z-Score For SAT Solving Time",
            "architecture": "Architecture",
            "dimacs_solver": "SAT Solver",
        },
        category_orders={"iteration-source": ["==2024", "!=2024"]},
        hover_data=["revision", "dimacs_solver", "architecture", "dimacs_transformer", "extractor"],
        log_y=True,
    )
    fig.update_layout(boxmode="group", boxgap=0.2)
    fig.update_traces(width=0.02)
    style_box(fig, legend_position=None)
    if compact:
        compact_box_data(fig)
        facet_labels(fig, {"==2024": "2024 solvers", "!=2024": "Other solver years"})
    return show(fig, output_name, width=width, height=0.6 * default_height,
                margin=dict(l=0, r=0, t=25 if compact else 0, b=0), format="png", scale=4)

SAT_FACTOR_CATEGORY_ORDERS = {
    "architecture": ["x86", "arm"],
    "extractor": EXTRACTOR_ORDER,
    "dimacs_transformer": ["KConfigReader", "Z3"],
    "source-analyzer": ["sat-competition", "sat-museum"],
}

def prepare_sat_factor_data(df, factor):
    work = scope_to(df, "").dropna(subset=["dimacs_solver_time"])
    if factor == "source-analyzer":
        work = work[(work["source-analyzer"] == "sat-competition") | (work["source-analyzer"] == "sat-museum")]
        work = work[
            (work["year-analyzer"] != 2002)
            & (work["year-analyzer"] != 2003)
            & (work["year-analyzer"] != 2023)
            & (work["year-analyzer"] != 2024)
        ]
    return work

def plot_sat_factor_runtime(data, factor, *, output_name=None, default_height=None, compact=False, width=80):
    default_height = default_height if default_height is not None else globals().get("default_height", 260)
    output_name = f"factor-{factor}" if output_name is None else output_name
    fig = px.box(
        data,
        y=nanoseconds_to_seconds(data["dimacs_solver_time"]),
        facet_col=factor,
        color=factor,
        log_y=True,
        category_orders={factor: SAT_FACTOR_CATEGORY_ORDERS.get(factor)},
        labels=PLOT_LABELS | {"y": "SAT Runtime (log<sub>10</sub> s)"},
        boxmode="group",
        color_discrete_map=TRANSFORMER_COLOR_MAP if factor == "dimacs_transformer" else EXTRACTOR_COLOR_MAP if factor == "extractor" else None,
    )
    fig.update_layout(boxmode="group", boxgap=0.2)
    fig.update_traces(width=0.02)
    runtime_y_axis(fig)
    style_box(fig, legend_position=None)
    if compact:
        compact_box_data(fig)
    return show(fig, output_name, width=width, height=0.6 * default_height, margin=dict(l=40, r=0, t=20 if compact else 0, b=0), format="png", scale=4)

def sat_factor_statistics(data, factor):
    grouped = data.groupby(factor)["dimacs_solver_time"].apply(lambda values: values.values)
    u_result = scipy.stats.mannwhitneyu(*grouped)
    effect = effect_size_mannwhitneyu(*grouped)
    variance = data.groupby(factor)["dimacs_solver_time"].var()
    return u_result, effect, variance, (variance.iloc[0] / variance.iloc[1]) - 1

def print_sat_factor_diagnostics(data, factor):
    u_result, effect, variance, variance_ratio = sat_factor_statistics(data, factor)
    print(u_result)
    print(effect)
    diagnostics = pd.DataFrame()
    if factor == "dimacs_transformer":
        rows = []
        for extractor in data["extractor"].unique():
            for solver in data["dimacs_solver"].unique():
                sub = data[(data["dimacs_solver"] == solver) & (data["extractor"] == extractor)]
                grouped = sub.groupby(factor)["dimacs_solver_time"].apply(lambda values: values.values)
                if len(grouped) >= 2:
                    rows.append(
                        {
                            "extractor": extractor,
                            "dimacs_solver": solver,
                            "significant": scipy.stats.mannwhitneyu(*grouped).pvalue < 0.005,
                            "effect_size": effect_size_mannwhitneyu(*grouped),
                        }
                    )
            grouped = data[data["extractor"] == extractor].groupby(factor)["dimacs_solver_time"].apply(lambda values: values.values)
            if len(grouped) >= 2 and scipy.stats.mannwhitneyu(*grouped).pvalue < 0.005:
                print(str(extractor) + "u: " + str(effect_size_mannwhitneyu(*grouped)))
        diagnostics = pd.DataFrame(rows)
    if factor == "source-analyzer":
        for year in range(2004, 2023):
            grouped = data[data["year-analyzer"] == year].groupby("source-analyzer")["dimacs_solver_time"].apply(lambda values: values.values)
            if len(grouped) >= 2 and scipy.stats.mannwhitneyu(*grouped).pvalue < 0.005:
                print(str(year) + "u: " + str(effect_size_mannwhitneyu(*grouped)))
    print("variance comparison:")
    print(variance)
    print(variance_ratio)
    return diagnostics


def prepare_sat_system_timeline(models, dimacs, sat, *, source_descriptor="sat-competition"):
    """Classify SAT coverage per system and revision for the selected solvers."""
    keys = ["system", "revision"]
    state = models[keys + ["committer_date"]].drop_duplicates()
    transformed = dimacs.loc[has_output_file(dimacs["dimacs_file"]), keys].drop_duplicates()
    state = state.merge(transformed.assign(transformed=True), on=keys, how="left")
    selected = scope_to(sat, source_descriptor)
    coverage = selected.groupby(keys).agg(
        solved=("sat", lambda values: values.notna().any()),
        complete=("sat", lambda values: values.notna().all()),
        timed=("dimacs_solver_time", lambda values: values.notna().any()),
    ).reset_index()
    state = state.merge(coverage, on=keys, how="left")
    flags = ["transformed", "solved", "complete", "timed"]
    state[flags] = state[flags].fillna(False).astype(bool)
    state["state"] = np.select(
        [~state["transformed"], state["complete"], state["solved"], state["timed"]],
        ["CNF unavailable", "All recorded queries answered", "Some queries unanswered", "No query answered"],
        default="No runtime recorded",
    )
    return state


def plot_sat_system_timeline(data):
    """Build a system release timeline of SAT coverage."""
    order = data.groupby("system")["committer_date"].min().sort_values().index.tolist()
    fig = px.scatter(
        data, x="committer_date", y="system", color="state", symbol="state",
        hover_data=["revision"], category_orders={"system": order},
        labels=PLOT_LABELS | {"state": ""},
    )
    year_x_axis(fig)
    style_scatter(fig, legend_position="horizontal")
    show(fig, height=650, width=1000, margin=dict(l=0, r=0, t=80, b=0))
    return fig


def plot_system_sat_histories(data, system, *, source_descriptor="sat-competition"):
    """Build selected-solver histories and fastest-solver comparisons."""
    work = scope_to(data.loc[data["system"].eq(system)], source_descriptor)
    measured = work.loc[work["dimacs_solver_time"].notna()].copy()
    if measured.empty:
        print(f"{system}: no runtime measurements for {source_descriptor}")
        return {}
    figures = {}
    for x, name, color in [("committer_date", "Release history", "dimacs_solver"),
                            ("year-analyzer", "Solver history", "year")]:
        fig, _ = plot_sat_runtime_history(
            measured, x=x, facet_col="extractor", facet_row="dimacs_transformer", color=color,
            color_discrete_sequence=generate_gradient(), legend_position="right", remove_architecture=False,
            trend_statistics=False,
        )
        fig.update_layout(title=f"{system}: {name}")
        if x == "committer_date":
            year_x_axis(fig)
        show(fig, width=1100, height=650, margin=dict(l=0, r=0, t=45, b=0))
        figures[name] = fig

    # unanswered queries cannot supply the fastest successful solver
    answered = measured.loc[measured["sat"].notna()]
    selections = []
    for historical, name in [(True, "Available at release"), (False, "All solver years")]:
        selected = fastest_sat_rows(answered, historical_only=historical).copy()
        selected["selection"] = name
        selections.append(selected)
    fastest = pd.concat(selections, ignore_index=True)
    if not fastest.empty:
        fig = px.line(
            fastest.sort_values("committer_date"), x="committer_date",
            y=nanoseconds_to_seconds(fastest.sort_values("committer_date")["dimacs_solver_time"]),
            color="selection", facet_col="extractor", facet_row="dimacs_transformer",
            log_y=True, markers=True, hover_data=["revision", "dimacs_solver"],
            labels=PLOT_LABELS | {"y": "SAT Runtime (s)", "selection": "Solver availability"},
            title=f"{system}: Fastest successful solver",
        )
        runtime_y_axis(fig)
        year_x_axis(fig)
        style_scatter(fig, legend_position="horizontal")
        show(fig, width=900, height=500, margin=dict(l=0, r=0, t=100, b=0))
        figures["fastest"] = fig
    return figures


def compact_box_data(fig):
    """Retain exact box statistics without embedding every query in notebook output."""
    for trace in fig.data:
        if trace.type != "box" or trace.y is None:
            continue
        values = np.asarray(trace.y, dtype=float)
        values = values[np.isfinite(values)]
        if not len(values):
            continue
        q1, median, q3 = np.quantile(values, [0.25, 0.5, 0.75])
        iqr = q3 - q1
        lower = values[values >= q1 - 1.5 * iqr].min()
        upper = values[values <= q3 + 1.5 * iqr].max()
        trace.update(
            y=None, x=None, customdata=None, hovertemplate=None, boxpoints=False,
            q1=[q1], median=[median], q3=[q3], lowerfence=[lower], upperfence=[upper],
        )
    return fig
