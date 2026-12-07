import os

from math import log10
from pathlib import Path

import pandas as pd

FONT_FAMILY = "Linux Biolinum"

RUNTIME_TICK_VALUES = [1e-3, 1e-2, 1e-1, 1, 10, 60]

RUNTIME_TICK_LABELS = ["1ms", "10ms", "0.1s", "1s", "10s", "1min"]

# okabe-ito colorblind-friendly palette (https://jfly.uni-koeln.de/color/)
COLOR = {
    "orange": "#E69F00",
    "sky_blue": "#56B4E9",
    "bluish_green": "#009E73",
    "yellow": "#F0E442",
    "blue": "#0072B2",
    "vermillion": "#D55E00",
    "reddish_purple": "#CC79A7",
    "black": "#000000",
    # additional neutral and status colors outside the original palette
    "white": "#FFFFFF",
    "gray": "#999999",
    "light_gray": "#DDDDDD",
    "timeout": "#D62728",
}

# category order uses the seven palette hues plus gray instead of black
COLOR_ORDER = [
    COLOR["blue"],
    COLOR["orange"],
    COLOR["bluish_green"],
    COLOR["vermillion"],
    COLOR["sky_blue"],
    COLOR["reddish_purple"],
    COLOR["yellow"],
    COLOR["gray"],
]

EXTRACTOR_ORDER = ["KConfigReader", "KClause"]

EXTRACTOR_COLOR_MAP = {
    extractor: COLOR_ORDER[index] for index, extractor in enumerate(EXTRACTOR_ORDER)
}

PLOT_LABELS = {
    "date": "Year",
    "committer_date": "Year",
    "system": "System",
    "revision": "Revision",
    "extractor": "Extractor",
    "model_literals": "Number of Model Literals",
    "extraction_time_seconds": "Extraction Time (s)",
    "architecture": "Architecture",
    "dimacs_transformer": "CNF Transformation",
    "dimacs_solver": "SAT Solver",
    "duration_s": "Runtime (s)",
}

def color_cycle(n):
    """Return ``n`` colors by cycling through the shared colorblind palette."""
    return [COLOR_ORDER[i % len(COLOR_ORDER)] for i in range(n)]

def color_ramp(start, end, count):
    """Interpolate palette anchors for ordered categories."""
    first = tuple(int(start[index:index + 2], 16) for index in (1, 3, 5))
    last = tuple(int(end[index:index + 2], 16) for index in (1, 3, 5))
    return ["#" + "".join(f"{round(a + (b - a) * index / max(count - 1, 1)):02X}"
                          for a, b in zip(first, last)) for index in range(count)]

def color_tint(color, white_share):
    """Mix a palette color with white."""
    channels = [int(color[index:index + 2], 16) for index in (1, 3, 5)]
    return "#" + "".join(f"{round(value + (255 - value) * white_share):02X}" for value in channels)

def configure_plotly(template_name="colorblind", base_template="plotly_white"):
    """Install and activate the shared thesis Plotly theme."""
    import plotly.graph_objects as go
    import plotly.io as pio

    pio.templates[template_name] = go.layout.Template(
        layout_colorway=COLOR_ORDER,
        layout_font_family=FONT_FAMILY,
        layout_font_color=COLOR["black"],
        layout_xaxis_gridcolor=COLOR["light_gray"],
        layout_yaxis_gridcolor=COLOR["light_gray"],
        layout_xaxis_zerolinecolor=COLOR["gray"],
        layout_yaxis_zerolinecolor=COLOR["gray"],
        layout_xaxis_linecolor=COLOR["gray"],
        layout_yaxis_linecolor=COLOR["gray"],
        layout_xaxis_tickcolor=COLOR["gray"],
        layout_yaxis_tickcolor=COLOR["gray"],
        layout_annotationdefaults=dict(arrowcolor=COLOR["black"], font=dict(color=COLOR["black"])),
    )
    pio.templates.default = f"{base_template}+{template_name}"
    return pio.templates.default

def committer_date_labels(labels=None):
    """Add the standard thesis label for a committer-date plot axis."""
    return {"committer_date": "Year<br><sup>First Release in Year</sup>"} | (labels or {})

def revision_labels(labels=None):
    """Add the standard thesis label for a revision plot axis."""
    return {"revision": "Year"} | (labels or {})

def committer_date_x_axis(fig, df=None, append_revision=True, step=1):
    """Label a Plotly date axis with yearly release and optional revision ticks."""
    df = df if df is not None else globals()["df_kconfig"]
    axis = df[["committer_date", "revision"]].drop_duplicates()
    axis["year"] = axis["committer_date"].apply(lambda d: str(d.year))
    axis = axis.sort_values(by="committer_date").groupby("year").nth(0).reset_index()
    fig.update_xaxes(
        ticktext=(
            axis["year"].str.cat("<br><sup>" + axis["revision"].str[1:] + "</sup>")[1::step]
            if append_revision
            else axis["year"][::step]
        ),
        tickvals=axis["year"][1::step],
    )
    return fig

def log10_y_axis(fig):
    """Render Plotly y-axis values as powers of ten."""
    fig.update_yaxes(tickprefix="10<sup>", ticksuffix="</sup>")
    return fig

def percentage_y_axis(fig):
    """Format a Plotly y-axis as whole percentages."""
    fig.layout.yaxis.tickformat = ",.0%"
    return fig

def style_legend(fig, position="topleft", xshift=0, yshift=0):
    """Apply a named standard legend placement to a Plotly figure."""
    if position == "topleft":
        fig.update_layout(legend=dict(yanchor="top", y=0.98 + yshift, xanchor="left", x=0.01 + xshift))
    elif position == "topright":
        fig.update_layout(legend=dict(yanchor="top", y=0.98 + yshift, xanchor="right", x=0.98 + xshift))
    elif position == "bottomright":
        fig.update_layout(legend=dict(yanchor="bottom", y=0.01 + yshift, xanchor="right", x=0.98 + xshift))
    elif position == "bottomleft":
        fig.update_layout(legend=dict(yanchor="bottom", y=0.01 + yshift, xanchor="left", x=0.01 + xshift))
    elif position == "horizontal":
        fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.10, xanchor="left", x=0, title_text=""))
    elif position == "right":
        return fig
    else:
        fig.update_layout(showlegend=False)
    return fig

def style_box(fig, legend_position="topleft", xshift=0, yshift=0):
    """Apply shared outline boxes, thin whiskers, and small outlier markers."""
    fig.update_traces(fillcolor="rgba(0,0,0,0)", line_width=1, marker_size=2,
                      selector=dict(type="box"))
    fig.update_layout(font_family=FONT_FAMILY)
    return style_legend(fig, legend_position, xshift, yshift)

def style_scatter(fig, marker_size=4, legend_position="topleft", xshift=0, yshift=0):
    """Apply the shared thesis styling to a Plotly scatter plot."""
    if marker_size:
        fig.update_traces(marker_size=marker_size)
    style_legend(fig, legend_position, xshift, yshift)
    fig.update_layout(font_family=FONT_FAMILY)
    return fig

def annotate_value(
    fig,
    x,
    y,
    subplot,
    prefix,
    ax,
    ay,
    xanchor,
    df,
    fn=None,
    label=None,
    size=None,
    y_transform=None,
):
    """Add one annotation from the first row of a dataframe slice."""
    if df.empty:
        return fig
    default_fn = fn is None
    if fn is None:
        fn = lambda prefix, label: prefix + ": " + label if label else prefix
    if isinstance(x, str):
        x = df[x].iat[0]
    if isinstance(y, str):
        y = df[y].iat[0]
    if pd.isna(x) or pd.isna(y):
        return fig
    if y_transform == "log10_ns":
        y = log10(nanoseconds_to_seconds(y))
    elif y_transform is not None:
        y = y_transform(y)
    if isinstance(label, str):
        label = df[label].iat[0]
    elif label is None:
        label = (format(round(y), ",") if y > 0 else None) if default_fn else y
    annotation = dict(
        xref="x" + str(subplot),
        yref="y" + str(subplot),
        x=x,
        y=y,
        ax=ax,
        ay=ay,
        xanchor=xanchor,
        text=fn(prefix, label),
    )
    if size is not None:
        annotation["font"] = dict(size=size)
    fig.add_annotation(**annotation)
    return fig

def get_figures_directory(figures_directory=None):
    """Use an existing custom directory or the notebook/stage default."""
    directory = os.getenv("FIGURES") or figures_directory or globals().get("FIGURES")
    if directory is not None:
        directory = Path(directory).expanduser()
        if directory.is_dir():
            return directory
    if os.getenv("INSIDE_STAGE"):
        return Path(os.getenv("DOCKER_OUTPUT_DIRECTORY", "/home/output")) / "figures"
    # notebook kernels run in the directory containing the notebook
    return Path("figures")


def show(fig, name=None, width=1000, height=500, margin=None, figures_directory=None, show=True, format="pdf", scale=1, return_figure=False):
    """Apply final layout, export named figures, and optionally display them."""
    fig.update_layout(width=width, height=height)
    fig.update_layout(margin=margin or dict(l=0, r=0, t=0, b=0))
    if name:
        from importlib.metadata import version

        destination = get_figures_directory(figures_directory) / f"{name}.{format}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        # html labels need no mathjax; exclude its startup messages from static images
        if int(version("kaleido").split(".")[0]) == 0:
            import plotly.io as pio

            pio.kaleido.scope.mathjax = None
            fig.write_image(destination, scale=scale)
        else:
            import kaleido

            kaleido.write_fig_sync(
                fig, path=destination, opts={"format": format, "scale": scale},
                kopts={"page_generator": kaleido.PageGenerator(mathjax=False)},
            )
    if show:
        fig.show()
    if return_figure or not show:
        return fig


TRANSFORMER_ORDER = ["FeatureIDE", "KConfigReader", "clausy", "Z3"]
TRANSFORMER_COLOR_MAP = {
    "FeatureIDE": COLOR["orange"],
    "KConfigReader": COLOR["blue"],
    "clausy": COLOR["bluish_green"],
    "Z3": COLOR["reddish_purple"],
}
EXTRACTOR_SHORT_LABELS = {"KConfigReader": "KCR", "KClause": "KCl"}


def facet_labels(fig, labels=None, prefix=""):
    """Format Plotly facet labels without changing grouping values."""
    labels = labels or {}
    for annotation in fig.layout.annotations or []:
        if "=" in annotation.text:
            value = annotation.text.split("=", 1)[1]
            annotation.text = prefix + labels.get(value, value)
    return fig


def year_x_axis(fig, start=None, end=None, step=2):
    """Use evenly spaced calendar-year ticks on date axes."""
    options = dict(tick0="2000-01-01", dtick=f"M{12 * step}", tickformat="%Y")
    if start is not None and end is not None:
        options["range"] = [start, end]
    fig.update_xaxes(**options)
    return fig


def runtime_y_axis(fig, timeout=None, row=None, col=None):
    """Apply logarithmic seconds ticks and an optional timeout threshold."""
    ticks = RUNTIME_TICK_VALUES + [300, 3600]
    labels = RUNTIME_TICK_LABELS + ["5min", "1h"]
    fig.update_yaxes(type="log", tickvals=ticks, ticktext=labels, row=row, col=col)
    if timeout is not None:
        fig.add_hline(y=timeout, line_color=COLOR["timeout"], line_dash="dash", line_width=1,
                      row=row if row is not None else "all", col=col if col is not None else "all")
    return fig


def extractor_box(data, y, x="extractor", labels=None, **kwargs):
    """Build a box plot with stable extractor colors and category order."""
    import plotly.express as px

    orders = {"extractor": EXTRACTOR_ORDER} | kwargs.pop("category_orders", {})
    colors = EXTRACTOR_COLOR_MAP | kwargs.pop("color_discrete_map", {})
    fig = px.box(data, x=x, y=y, color="extractor", labels=PLOT_LABELS | (labels or {}),
                 category_orders=orders, color_discrete_map=colors, **kwargs)
    return style_box(fig, legend_position=None)
