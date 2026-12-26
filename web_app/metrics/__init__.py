import flask
import logging

from flask import render_template, Blueprint
from typing import * # type: ignore
from datetime import datetime

from web_app.auth import cur_user, from_req
from web_app.blueprint_registration import register_app_name, require_login_blueprint
from web_app.users import User as User
from web_app.metrics.app_data import Metric, DataPoint, MetricInputError
from web_app.metrics.data_interface import DataInterface
from web_app.metrics.visualiser import plot_metric, sparkline
from web_app.logging_utils import log_event
from web_app.config import ConfigManager
from web_app.dates import day_label


metrics_api = Blueprint(
    'metrics_api', 
    __name__, 
    template_folder='templates',
    static_folder='static',
    url_prefix='/metrics')


require_login_blueprint(metrics_api)
register_app_name(metrics_api, 'Metrics')

def get_default_redirect():
    return flask.redirect(flask.url_for('.get_metrics'))

@metrics_api.route('/', methods=['GET'])
def get_metrics():
    tld = DataInterface().load_data(cur_user())
    metrics = list(tld.metrics.values())
    # Sort by last_modified (most recent first), similar to todoist
    metrics.sort(key=lambda x: x.last_modified.timestamp(), reverse=True)

    return render_template('metrics_page.html', metrics=metrics, config=ConfigManager(),
                           sparkline=sparkline, day_label=day_label)

@metrics_api.route('/new', methods=['POST'])
def new_metric():
    name = from_req('name')
    unit = from_req('units')
    description = from_req('description')

    if not name:
        log_event(
            "metrics",
            "metric.create_rejected",
            level=logging.WARNING,
            reason="empty_name",
        )
        flask.flash('Metric name cannot be empty', category='error')
        return get_default_redirect()

    with DataInterface().edit_data(cur_user()) as tld:
        metric_id = 0 if not tld.metrics else max(tld.metrics.keys()) + 1
        tld.metrics[metric_id] = Metric(id=metric_id,
                                        name=name,
                                        data=[],
                                        unit=unit,
                                        description=description,
                                        creation_date=datetime.now())

    log_event("metrics", "metric.created", metric_id=metric_id)
    return get_default_redirect()

@metrics_api.route('/delete', methods=['POST'])
def delete_metric():
    metric_id = int(from_req('metric_id'))
    with DataInterface().edit_data(cur_user()) as tld:
        tld.metrics.pop(metric_id)

    log_event("metrics", "metric.deleted", metric_id=metric_id)
    return get_default_redirect()

def _reject(event: str, reason: str, message: str, **fields: Any):
    log_event("metrics", event, level=logging.WARNING, reason=reason, **fields)
    flask.flash(message, category='error')
    return get_default_redirect()


@metrics_api.route('/edit', methods=['POST'])
def edit_metric():
    metric_id = int(from_req('metric_id'))
    name = from_req('name')
    if not name:
        return _reject("metric.update_rejected", "empty_name", "Metric name cannot be empty", metric_id=metric_id)

    form = flask.request.form
    subplot_rows = list(zip(form.getlist('subplot_original'),
                            [name.strip() for name in form.getlist('subplot_name')]))
    deleted_subplots = set(form.getlist('subplot_delete'))
    try:
        with DataInterface().edit_data(cur_user()) as tld:
            metric = tld.metrics[metric_id]
            metric.name = name
            metric.unit = from_req('units')
            metric.description = from_req('description')
            metric.update_subplots(subplot_rows, deleted_subplots,
                                   ConfigManager().metrics_subplot_name_max_length)
            metric.last_modified = datetime.now()
    except MetricInputError as e:
        return _reject("metric.update_rejected", e.reason, str(e), metric_id=metric_id)

    log_event("metrics", "metric.updated", metric_id=metric_id,
              subplot_count=len(metric.subplots), deleted_subplot_count=len(deleted_subplots))
    return get_default_redirect()


def _read_data_point_fields() -> Tuple[float, str, str]:
    """Value, subplot and note shared by the log and edit-data-point forms."""
    try:
        value = float(from_req('value'))
    except ValueError:
        raise MetricInputError("invalid_value", "Value must be a number")

    note = flask.request.form.get('note', '').strip()
    if len(note) > ConfigManager().metrics_note_max_length:
        raise MetricInputError("note_too_long", "Note is too long")
    return value, flask.request.form.get('subplot', ''), note


def _read_date() -> datetime:
    try:
        return datetime.fromisoformat(from_req('date'))
    except ValueError:
        raise MetricInputError("invalid_date", "Date is not valid")


def _check_subplot(metric: Metric, subplot: str) -> None:
    if subplot and subplot not in metric.subplots:
        raise MetricInputError("unknown_subplot", "That subplot no longer exists; please try again")


def _find_data_point(metric: Metric, index: int, original_date: str) -> DataPoint:
    """The point at `index`, unless the data changed since the page was rendered."""
    if 0 <= index < len(metric.data) and metric.data[index].date.isoformat() == original_date:
        return metric.data[index]
    raise MetricInputError("stale_data_point", "That data point changed; please try again")


@metrics_api.route('/log', methods=['POST'])
def log_metric():
    metric_id = int(from_req('metric_id'))
    try:
        value, subplot, note = _read_data_point_fields()
        date = _read_date() if flask.request.form.get('date') else datetime.now()
        with DataInterface().edit_data(cur_user()) as tld:
            metric = tld.metrics[metric_id]
            _check_subplot(metric, subplot)
            metric.data.append(DataPoint(date=date, value=value, subplot=subplot, note=note))
            metric.last_modified = datetime.now()
    except MetricInputError as e:
        return _reject("metric.log_rejected", e.reason, str(e), metric_id=metric_id)

    log_event("metrics", "metric.logged", metric_id=metric_id, has_subplot=bool(subplot), has_note=bool(note))
    return get_default_redirect()

@metrics_api.route('/data/edit', methods=['POST'])
def edit_data_point():
    metric_id = int(from_req('metric_id'))
    index = int(from_req('index'))
    try:
        value, subplot, note = _read_data_point_fields()
        date = _read_date()
        with DataInterface().edit_data(cur_user()) as tld:
            metric = tld.metrics[metric_id]
            _check_subplot(metric, subplot)
            point = _find_data_point(metric, index, from_req('original_date'))
            point.value, point.date, point.subplot, point.note = value, date, subplot, note
            metric.last_modified = datetime.now()
    except MetricInputError as e:
        return _reject("metric.data_point_update_rejected", e.reason, str(e), metric_id=metric_id, index=index)

    log_event("metrics", "metric.data_point_updated", metric_id=metric_id, index=index)
    return get_default_redirect()

@metrics_api.route('/data/delete', methods=['POST'])
def delete_data_point():
    metric_id = int(from_req('metric_id'))
    index = int(from_req('index'))
    try:
        with DataInterface().edit_data(cur_user()) as tld:
            metric = tld.metrics[metric_id]
            _find_data_point(metric, index, from_req('original_date'))
            metric.data.pop(index)
            metric.last_modified = datetime.now()
    except MetricInputError as e:
        return _reject("metric.data_point_delete_rejected", e.reason, str(e), metric_id=metric_id, index=index)

    log_event("metrics", "metric.data_point_deleted", metric_id=metric_id, index=index)
    return get_default_redirect()

@metrics_api.route('/visualise/<int:metric_id>', methods=['GET'])
def visualise_metric(metric_id: int):
    tld = DataInterface().load_data(cur_user())
    metric = tld.metrics[metric_id]

    try:
        embeddable_plotly_html = plot_metric(metric)

        return render_template('metric_plot.html', metric=metric, plot=embeddable_plotly_html)
    except Exception as e:
        log_event(
            "metrics",
            "metric.visualisation_failed",
            level=logging.ERROR,
            metric_id=metric_id,
            exc_info=e,
            error_type=type(e).__name__,
        )
        flask.flash('Failed to visualise metric', category='error')

        return get_default_redirect()
