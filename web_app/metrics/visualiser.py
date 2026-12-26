from typing import * # type: ignore
from plotly import graph_objects

from web_app.charts import render_time_chart
from web_app.config import ConfigManager

from web_app.metrics.app_data import Metric


def plot_metric(metric: Metric) -> str:
    if not metric.data:
        raise RuntimeError("No data to plot")

    fig = graph_objects.Figure()
    for subplot, points in metric.series().items():
        fig.add_trace(graph_objects.Scatter(
            x=[point.date for point in points],
            y=[point.value for point in points],
            text=[point.note for point in points],
            hovertemplate="%{x|%-d %b %Y %H:%M}<br>%{y}<br>%{text}<extra></extra>",
            mode='lines+markers',
            line=dict(width=2),
            marker=dict(size=8),
            cliponaxis=False,
            name=subplot or metric.name,
        ))
    return render_time_chart(fig)


def sparkline(metric: Metric) -> List[Dict[str, str]]:
    """SVG polylines (points and color) for each series' most recent values."""
    config = ConfigManager()
    recent = [points[-config.metrics_sparkline_points:] for points in metric.series().values()]
    if not any(len(points) > 1 for points in recent):
        return []

    times = [point.date.timestamp() for points in recent for point in points]
    values = [point.value for points in recent for point in points]
    first, low = min(times), min(values)
    duration, spread = max(times) - first, max(values) - low
    width, height = config.metrics_sparkline_width, config.metrics_sparkline_height

    def position(date: float, value: float) -> str:
        x = (date - first) / duration * width if duration else width / 2
        y = height - (value - low) / spread * height if spread else height / 2
        return f"{x:.1f},{y:.1f}"

    return [
        {"points": " ".join(position(point.date.timestamp(), point.value) for point in points),
         "color": config.chart_colors[index % len(config.chart_colors)]}
        for index, points in enumerate(recent)
    ]
