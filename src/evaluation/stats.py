import numpy as np

def estimate_group(group):
    """Print a LaTeX group heading used by the trend-estimation tables."""
    print("\\hspace{2mm} " + group + " \\\\")

def estimate_trend(fig, color=None, color_value=None, xs=None, key=lambda x: x.timestamp()):
    """Return daily/weekly/monthly/yearly OLS slope and predictions for xs."""
    import pandas as pd
    import plotly.express as px

    xs = [] if xs is None else xs
    results = px.get_trendline_results(fig)
    if color is not None and color_value is not None:
        idx = [i for i, r in enumerate(results.iloc) if r[color] == color_value][0]
    else:
        idx = 0
    intercept = results.iloc[idx]["px_fit_results"].params[0]
    slope = results.iloc[idx]["px_fit_results"].params[1]
    daily = slope * pd.to_timedelta(1, unit="D").total_seconds()
    weekly = slope * pd.to_timedelta(7, unit="D").total_seconds()
    monthly = daily * 30.437
    yearly = daily * 365.25
    return daily, weekly, monthly, yearly, [intercept + slope * key(x) for x in xs]

def effect_size_mannwhitneyu(d1, d2):
    """Compute a signed, normalized Mann-Whitney U effect size for two samples."""
    import scipy.stats

    u = scipy.stats.mannwhitneyu(d1, d2).statistic
    n1, n2 = len(d1), len(d2)
    n = n1 + n2
    mean_u = n1 * n2 / 2
    std_u = np.sqrt(n1 * n2 * (n + 1) / 12)
    z = (u - mean_u) / std_u
    return z / np.sqrt(n)

def wilcoxon_test(df, column_a, column_b):
    """Return p-value and rank effect size for paired dataframe columns."""
    import scipy.stats

    a = df[column_a][~df[column_a].isna()]
    b = df[column_b][~df[column_b].isna()]
    d = a - b
    results = scipy.stats.wilcoxon(d, method="approx")
    p = results.pvalue
    r = np.abs(results.zstatistic / np.sqrt(len(d) * 2))
    return p, r

