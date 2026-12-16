from typing import * # type: ignore
from plotly import graph_objects
from pandas import DateOffset, Timestamp

from web_app.config import ConfigManager

from web_app.metrics.app_data import Metric


def plot_metric(metric: Metric) -> str:
    if not metric.data:
        raise RuntimeError("No data to plot")

    data = sorted(metric.data, key=lambda point: point.date)
    fig = graph_objects.Figure()
    for subplot in ["", *metric.subplots]:
        points = [point for point in data if point.subplot == subplot]
        if not points:
            continue
        fig.add_trace(graph_objects.Scatter(
            x=[point.date for point in points],
            y=[point.value for point in points],
            text=[point.note for point in points],
            hovertemplate="%{x}<br>%{y}<br>%{text}<extra></extra>",
            mode='lines+markers',
            name=subplot or metric.name,
        ))

    end = Timestamp.now().normalize() + DateOffset(days=1)
    start = end - DateOffset(months=ConfigManager().metrics_chart_default_months)
    fig.update_xaxes(title_text="Date", range=[start, end])
    fig.update_yaxes(title_text=metric.unit)
    fig.update_layout(title=metric.name, showlegend=len(fig.data) > 1)

    return fig.to_html(full_html=False)
