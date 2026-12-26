from datetime import date, datetime, timedelta
from math import ceil
from typing import * # type: ignore

from pandas import Series
from plotly import graph_objects

from web_app.charts import render_time_chart
from web_app.config import ConfigManager
from web_app.todoist.data_interface import Goal


def get_completions_per_week(completions: List[date], today: date) -> Dict[date, int]:
    """Completions for each week, keyed by its Monday, from the first one up to this week."""
    def monday(day: date) -> date:
        return day - timedelta(days=day.weekday())

    weeks: Dict[date, int] = {}
    week = monday(min(completions))
    while week <= monday(max(today, *completions)):
        weeks[week] = 0
        week += timedelta(weeks=1)
    for day in completions:
        weeks[monday(day)] += 1
    return weeks


def plot_velocity(completed_goals: List[Goal]) -> str:
    config = ConfigManager()
    completions = [goal.closed_at.date() for goal in completed_goals]
    per_week = get_completions_per_week(completions, datetime.now().date())
    weeks, counts = list(per_week.keys()), list(per_week.values())
    average_weeks = config.todoist.velocity_average_weeks
    average = Series(counts).rolling(average_weeks, min_periods=1).mean()

    fig = graph_objects.Figure()
    fig.add_trace(graph_objects.Bar(
        x=weeks, y=counts, name="Goals completed per week",
        marker=dict(cornerradius=4, opacity=0.5), hovertemplate="Week of %{x|%-d %b %Y}<br>%{y} completed<extra></extra>",
    ))
    fig.add_trace(graph_objects.Scatter(
        x=weeks, y=average.tolist(), name=f"{average_weeks}-week average", mode="lines",
        hovertemplate="%{y:.1f} per week on average<extra></extra>",
    ))
    fig.update_layout(bargap=0.4, hovermode="x")
    fig.update_yaxes(rangemode="tozero", dtick=max(1, ceil(max(counts) / config.chart_max_count_ticks)))
    return render_time_chart(fig)
