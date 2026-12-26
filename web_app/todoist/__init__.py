import flask
import io
import logging

from flask import render_template, Blueprint, request, jsonify, abort, send_file
from uuid import UUID
from werkzeug.exceptions import RequestEntityTooLarge
from typing import * # type: ignore
from datetime import datetime, timedelta
from itertools import groupby

from web_app.config import ConfigManager
from web_app.dates import day_label
from web_app.auth import cur_user, limiter
from web_app.blueprint_registration import require_login_blueprint
from web_app.users import User
from web_app.todoist.data_interface import DataInterface, GoalState, Goal
from web_app.todoist.errors import TodoistRejection
from web_app.todoist.visualiser import plot_velocity
from web_app.todoist.goals import goals
from web_app.logging_utils import log_event


PAGE_SIZE = ConfigManager().todoist.default_page_size

todoist_api = Blueprint(
    'todoist_api',
    __name__,
    template_folder='templates',
    static_folder='static',
    url_prefix='/todoist')
todoist_api.register_blueprint(goals)

@todoist_api.context_processor
def inject_app_name():
    todoist_config = ConfigManager().todoist
    return dict(
        app_name='Todoist',
        day_label=day_label,
        image_limits={
            'count': todoist_config.images_per_request,
            'bytes': ConfigManager().request_max_bytes,
        },
        image_loading={
            'staggerMs': todoist_config.image_load_stagger_ms,
            'maxRetries': todoist_config.image_load_max_retries,
            'retryDelayMs': todoist_config.image_load_retry_delay_ms,
        },
        todoist_drag_config={
            'holdMs': todoist_config.goal_drag_hold_ms,
            'moveThresholdPx': todoist_config.goal_drag_move_threshold_px,
            'hoverExpandMs': todoist_config.goal_drag_hover_expand_ms,
        },
    )

require_login_blueprint(todoist_api)

@todoist_api.errorhandler(TodoistRejection)
def submission_rejected(error: TodoistRejection):
    log_event("todoist", error.event, level=logging.WARNING, reason=error.reason, status=error.status,
              **error.log_fields)
    return {"error": str(error)}, error.status

@todoist_api.errorhandler(RequestEntityTooLarge)
def submission_too_large(_error: RequestEntityTooLarge):
    log_event("todoist", "todoist.image_upload_rejected", level=logging.WARNING,
              reason="request_too_large", status=413)
    limit_mb = ConfigManager().request_max_bytes // (1024 * 1024)
    return {"error": f"Attach at most {limit_mb} MB of images at a time"}, 413

def get_default_redirect():
    return flask.redirect(flask.url_for('.summary_goals'))

def _last_activity(goal: Goal, all_goals: Dict[int, Goal]) -> datetime:
    """When the goal or any goal under it last changed."""
    return max([goal.last_modified, *(
        _last_activity(all_goals[child_id], all_goals)
        for child_id in goal.children if child_id in all_goals
    )])

def _get_filtered_summary_goals(user: User) -> Tuple[List[Goal], Dict[int, Goal]]:
    """Get filtered top-level summary goals and all goals dict."""
    now = datetime.now()
    all_goals = DataInterface().load_goals(user).goals

    def should_render(goal: Goal) -> bool:
        if goal.parent is not None:
            return False
        if goal.state == GoalState.BACKLOGGED:
            return True
        if goal.state not in (GoalState.ACTIVE, GoalState.COMPLETED):
            return False
        if goal.state == GoalState.COMPLETED and goal.completion_date and (now - goal.completion_date).days > 2:
            return False
        return True

    goals = [goal for goal in all_goals.values() if should_render(goal)]
    goals.sort(key=lambda goal: _last_activity(goal, all_goals), reverse=True)
    return goals, all_goals

def _goals_to_blocks(goals: List[Goal], date_of: Callable[[Goal], datetime]) -> List[Tuple[str, List[Goal]]]:
    """Group goals, sorted newest first by `date_of`, under Today, Yesterday or their month."""
    recent_days = [datetime.now().date() - timedelta(days=days) for days in (0, 1)]

    def label(goal: Goal) -> str:
        day = date_of(goal).date()
        return day_label(day) if day in recent_days else f"{day:%B %Y}"

    return [(name, list(group)) for name, group in groupby(goals, key=label)]

def _get_closed_goals(user: User) -> List[Goal]:
    """Get all completed and failed goals, most recently closed first."""
    goals = [goal for goal in DataInterface().load_goals(user).goals.values()
             if goal.state in (GoalState.COMPLETED, GoalState.FAILED)]
    goals.sort(key=lambda goal: goal.closed_at, reverse=True)
    return goals

@todoist_api.route('/')
def summary_goals():
    goals, all_goals = _get_filtered_summary_goals(cur_user())
    paginated_goals = goals[:PAGE_SIZE]
    dated_goal_blocks = _goals_to_blocks(paginated_goals, lambda goal: _last_activity(goal, all_goals))
    return render_template('summary_goals_page.html',
                           dated_goal_blocks=dated_goal_blocks,
                           all_goals=all_goals,
                           has_more=len(goals) > PAGE_SIZE)

@todoist_api.route('/completed_goals')
def completed_goals():
    goals = _get_closed_goals(cur_user())
    paginated_goals = goals[:PAGE_SIZE]
    goal_blocks = _goals_to_blocks(paginated_goals, lambda goal: goal.closed_at)
    return render_template('completed_goals_page.html', 
                           dated_goal_blocks=goal_blocks, 
                           has_more=len(goals) > PAGE_SIZE)

@todoist_api.route('/api/summary_goals_page', methods=['GET'])
def api_summary_goals_page():
    page = int(request.args.get('page', 0))
    goals, all_goals = _get_filtered_summary_goals(cur_user())
    paginated_goals = goals[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    goal_blocks = _goals_to_blocks(paginated_goals, lambda goal: _last_activity(goal, all_goals))
    has_more = (page + 1) * PAGE_SIZE < len(goals)

    html = render_template('summary_goals.html', dated_goal_blocks=goal_blocks, all_goals=all_goals)
    return jsonify({'html': html, 'has_more': has_more})

@todoist_api.route('/api/completed_goals_page', methods=['GET'])
def api_completed_goals_page():
    page = int(request.args.get('page', 0))
    goals = _get_closed_goals(cur_user())
    paginated_goals = goals[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    goal_blocks = _goals_to_blocks(paginated_goals, lambda goal: goal.closed_at)
    has_more = (page + 1) * PAGE_SIZE < len(goals)

    html = render_template('completed_goals.html', dated_goal_blocks=goal_blocks)
    return jsonify({'html': html, 'has_more': has_more})

@todoist_api.route('/images/<uuid:image_id>.webp')
@limiter.limit(lambda: ConfigManager().todoist.image_rate_limit)
def goal_image(image_id: UUID):
    image = DataInterface().read_image(cur_user(), str(image_id))
    if image is None:
        abort(404)
    return send_file(io.BytesIO(image), mimetype='image/webp')

@todoist_api.route('/visualise/goal_velocity', methods=['GET'])
def visualise_goal_velocity():
    tld = DataInterface().load_goals(cur_user())
    goals = [goal for goal in tld.goals.values() if goal.state == GoalState.COMPLETED]
    if not goals:
        flask.flash('Complete a goal to see your velocity', category='error')
        return get_default_redirect()
    
    try:
        embeddable_plotly_html = plot_velocity(goals)
    except Exception as e:
        log_event(
            "todoist", "todoist.velocity_plot_failed",
            level=logging.ERROR, exc_info=e, error_type=type(e).__name__,
        )
        flask.flash('Failed to plot velocity', category='error')
        return get_default_redirect()

    return render_template('goal_velocity.html', plot=embeddable_plotly_html)
