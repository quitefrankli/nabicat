"""Shared Honeydew styling for Plotly time charts."""

from flask import render_template
from pandas import DateOffset, Timestamp
from plotly import graph_objects

from web_app.config import ConfigManager


def render_time_chart(fig: graph_objects.Figure) -> str:
    """Theme a figure with a date x-axis and render it as embeddable HTML."""
    config = ConfigManager()
    end = Timestamp.now().normalize() + DateOffset(days=1)
    start = end - DateOffset(months=config.chart_default_months)
    fig.update_xaxes(range=[start, end], showgrid=False)
    fig.update_yaxes(gridcolor=config.chart_grid_color, zeroline=False, fixedrange=True, automargin=True)
    fig.update_layout(
        colorway=config.chart_colors,
        font=dict(family="Nunito, sans-serif", size=13, color=config.chart_text_color),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=8, r=16, t=16, b=8),
        showlegend=len(fig.data) > 1,
        legend=dict(orientation="h", x=0, y=-0.12, yanchor="top"),
        dragmode="pan",
    )
    return render_template(
        "time_chart.html",
        plot=fig.to_html(full_html=False, config={"displayModeBar": False, "responsive": True}),
        ranges=config.chart_range_months,
        default_months=config.chart_default_months,
    )
