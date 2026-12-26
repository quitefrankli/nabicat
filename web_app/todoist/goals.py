import flask
import flask_login
import logging

from typing import * # type: ignore
from flask import request, Blueprint
from datetime import datetime

from web_app.auth import from_req, cur_user
from web_app.todoist.images import read_uploaded_images
from web_app.todoist.errors import TodoistRejection
from web_app.todoist.data_interface import DataInterface, GoalState, Goal, Goals
from web_app.logging_utils import log_event


goals = Blueprint('goals', __name__, url_prefix='/goal')


@goals.before_request
@flask_login.login_required
def require_login():
    pass

def _default_redirect():
    return flask.redirect(flask.url_for('todoist_api.summary_goals'))

def reparent_goal_in_tree(tld: Goals, goal_id: int, parent_id: Optional[int]) -> bool:
    if goal_id not in tld.goals:
        raise KeyError("Goal not found")
    if parent_id is not None and parent_id not in tld.goals:
        raise KeyError("Parent goal not found")
    if parent_id == goal_id:
        raise ValueError("A goal cannot be its own parent")

    def has_descendant(root_id: int, search_id: int) -> bool:
        seen = set()
        stack = list(tld.goals[root_id].children)
        while stack:
            child_id = stack.pop()
            if child_id in seen:
                continue
            seen.add(child_id)
            if child_id == search_id:
                return True
            if child_id in tld.goals:
                stack.extend(tld.goals[child_id].children)
        return False

    if parent_id is not None and has_descendant(goal_id, parent_id):
        raise ValueError("A goal cannot be moved under one of its descendants")

    goal = tld.goals[goal_id]
    changed = goal.parent != parent_id

    for candidate in tld.goals.values():
        if candidate.id == parent_id:
            continue
        original_len = len(candidate.children)
        candidate.children = [child_id for child_id in candidate.children if child_id != goal_id]
        changed = changed or len(candidate.children) != original_len

    if parent_id is not None and goal_id not in tld.goals[parent_id].children:
        tld.goals[parent_id].children.append(goal_id)
        changed = True

    if changed:
        goal.parent = parent_id
        goal.last_modified = datetime.now()

    return changed

def reopen_goal_in_tree(tld: Goals, goal_id: int) -> int:
    """Reopen a goal and its closed ancestors, which would otherwise hide it from the
    goals list. Returns the number of goals reopened."""
    reopened = 0
    current: Optional[int] = goal_id
    while current is not None and current in tld.goals:
        goal = tld.goals[current]
        if goal.state in (GoalState.COMPLETED, GoalState.FAILED):
            goal.state = GoalState.ACTIVE
            goal.completion_date = None
            goal.last_modified = datetime.now()
            reopened += 1
        current = goal.parent
    return reopened

def delete_goal_in_tree(tld: Goals, goal_id: int, keep_children: bool) -> None:
    """Delete a goal. Its children are either deleted recursively or moved up to its parent."""
    goal = tld.goals[goal_id]
    if keep_children:
        for child_id in list(goal.children):
            reparent_goal_in_tree(tld, child_id, goal.parent)

    if goal.parent is not None and goal.parent in tld.goals:
        parent = tld.goals[goal.parent]
        if goal_id in parent.children:
            parent.children.remove(goal_id)

    def delete_descendants(gid):
        if gid not in tld.goals:
            return
        for child_id in list(tld.goals[gid].children):
            delete_descendants(child_id)
        tld.goals.pop(gid)

    delete_descendants(goal_id)

@goals.route('/new', methods=["POST"])
def new_goal():
    name = from_req('name')
    if not name:
        flask.flash('Goal name cannot be empty', category='error')
        return _default_redirect()

    description = from_req('description')
    parent_id = request.form.get('parent_id')
    di, user = DataInterface(), cur_user()
    uploads = read_uploaded_images(di, user)

    with di.new_images(user, uploads) as images, di.edit_goals(user) as tld:
        goal_id = 0 if not tld.goals else max(tld.goals.keys()) + 1
        goal = Goal(id=goal_id,
                    name=name,
                    state=GoalState.ACTIVE,
                    description=description,
                    creation_date=datetime.now(),
                    parent=int(parent_id) if parent_id else None,
                    images=images)
        tld.goals[goal_id] = goal

        if parent_id:
            tld.goals[int(parent_id)].children.append(goal_id)

    log_event(
        "todoist",
        "todoist.goal_created",
        goal_id=goal_id,
        parent_id=int(parent_id) if parent_id else None,
        images_added=len(images),
    )
    return _default_redirect()

@goals.route('/fail', methods=["POST"])
def fail_goal():
    req_data = request.args

    goal_id = int(req_data['goal_id'])
    with DataInterface().edit_goals(cur_user()) as tld:
        goal = tld.goals[goal_id]
        goal.state = GoalState.FAILED
        goal.completion_date = None
        goal.last_modified = datetime.now()

    log_event("todoist", "todoist.goal_failed", goal_id=goal_id)
    return _default_redirect()

@goals.route('/reopen', methods=["POST"])
def reopen_goal():
    goal_id = int(request.args['goal_id'])
    with DataInterface().edit_goals(cur_user()) as tld:
        reopened = reopen_goal_in_tree(tld, goal_id)

    log_event("todoist", "todoist.goal_reopened", goal_id=goal_id, reopened_count=reopened)
    flask.flash('Goal reopened. You can find it under Goals.', category='success')
    return flask.redirect(flask.url_for('todoist_api.completed_goals'))

def _remove_requested_images(images: List[str]) -> List[str]:
    """The images kept after dropping those the form asked to remove."""
    removed = set(request.form.getlist('remove_images'))
    return [image for image in images if image not in removed]

def _log_not_found(event: str, goal_id: int, log_id: str) -> TodoistRejection:
    return TodoistRejection('That progress entry no longer exists', event=event, reason="log_not_found",
                            status=404, goal_id=goal_id, log_id=log_id)

def _read_log_text() -> str:
    return from_req('log').replace('\r\n', '\n').strip()

@goals.route('/log', methods=["POST"])
def log_goal():
    goal_id = int(request.args['goal_id'])
    text = _read_log_text()
    di, user = DataInterface(), cur_user()
    uploads = read_uploaded_images(di, user)
    if not text and not uploads:
        raise TodoistRejection('Add some text or an image', event="todoist.goal_log_rejected",
                               reason="empty_log", goal_id=goal_id)

    with di.new_images(user, uploads) as images, di.edit_goals(user) as tld:
        log = tld.goals[goal_id].add_log(text, images)

    log_event("todoist", "todoist.goal_log_appended", goal_id=goal_id, log_id=log.id, images_added=len(images))
    return _default_redirect()

@goals.route('/log/edit', methods=["POST"])
def edit_goal_log():
    goal_id, log_id = int(from_req('goal_id')), from_req('log_id')
    text = _read_log_text()
    di, user = DataInterface(), cur_user()
    uploads = read_uploaded_images(di, user)

    # Rejecting inside the blocks discards the edit and the new images.
    with di.new_images(user, uploads) as images, di.edit_goals(user) as tld:
        goal = tld.goals.get(goal_id)
        log = next((log for log in goal.logs if log.id == log_id), None) if goal else None
        if log is None:
            raise _log_not_found("todoist.goal_log_update_rejected", goal_id, log_id)
        kept = _remove_requested_images(log.images)
        removed_count = len(log.images) - len(kept)
        if not text and not kept and not images:
            raise TodoistRejection('Keep some text or an image, or delete the entry instead',
                                   event="todoist.goal_log_update_rejected", reason="empty_log",
                                   goal_id=goal_id, log_id=log_id)
        log.text = text
        log.images = kept + images
        goal.last_modified = datetime.now()

    log_event("todoist", "todoist.goal_log_updated", goal_id=goal_id, log_id=log_id,
              images_added=len(images), images_removed=removed_count)
    return _default_redirect()

@goals.route('/log/delete', methods=["POST"])
def delete_goal_log():
    goal_id, log_id = int(from_req('goal_id')), from_req('log_id')
    with DataInterface().edit_goals(cur_user()) as tld:
        goal = tld.goals.get(goal_id)
        remaining = [log for log in goal.logs if log.id != log_id] if goal else []
        if goal is None or len(remaining) == len(goal.logs):
            raise _log_not_found("todoist.goal_log_delete_rejected", goal_id, log_id)
        goal.logs = remaining
        goal.last_modified = datetime.now()

    log_event("todoist", "todoist.goal_log_deleted", goal_id=goal_id, log_id=log_id)
    return _default_redirect()

@goals.route('/toggle_state', methods=['POST'])
def toggle_goal_state():
    req_data = request.get_json()
    goal_id = req_data['goal_id']
    new_state = GoalState.COMPLETED if req_data['state'] else GoalState.ACTIVE

    with DataInterface().edit_goals(cur_user()) as tld:
        goal = tld.goals.get(goal_id)
        if goal is not None and goal.state != new_state:
            goal.state = new_state
            goal.completion_date = datetime.now() if new_state == GoalState.COMPLETED else None

    if goal is None:
        log_event(
            "todoist",
            "todoist.goal_state_change_rejected",
            level=logging.WARNING,
            goal_id=goal_id,
            reason="goal_not_found",
        )
        return flask.jsonify(success=False, error="That goal no longer exists"), 404

    log_event(
        "todoist",
        "todoist.goal_state_changed",
        goal_id=goal_id,
        state=new_state.name.lower(),
    )
    return flask.jsonify(success=True)

@goals.route('/reparent', methods=['POST'])
def reparent_goal():
    req_data = request.get_json(silent=True) or {}

    try:
        goal_id = int(req_data['goal_id'])
        parent_raw = req_data.get('parent_id')
        parent_id = None if parent_raw is None else int(parent_raw)
    except (KeyError, TypeError, ValueError):
        return flask.jsonify(success=False, error="Invalid goal move request"), 400

    with DataInterface().edit_goals(cur_user()) as tld:
        try:
            # edit_model skips the write automatically when nothing changed.
            changed = reparent_goal_in_tree(tld, goal_id, parent_id)
        except (KeyError, ValueError) as exc:
            log_event(
                "todoist",
                "todoist.goal_reparent_rejected",
                level=logging.WARNING,
                goal_id=goal_id,
                parent_id=parent_id,
                reason="invalid_parent",
                error_type=type(exc).__name__,
            )
            return flask.jsonify(success=False, error=str(exc)), 400

    log_event(
        "todoist",
        "todoist.goal_reparented",
        goal_id=goal_id,
        parent_id=parent_id,
        changed=changed,
    )
    return flask.jsonify(success=True, changed=changed)

@goals.route('/edit', methods=["POST"])
def edit_goal():
    name = from_req('name')
    if not name:
        flask.flash('Goal name cannot be empty', category='error')
        return _default_redirect()
    description = from_req('description')

    goal_id = int(request.args['goal_id'])
    di, user = DataInterface(), cur_user()
    uploads = read_uploaded_images(di, user)

    with di.new_images(user, uploads) as images, di.edit_goals(user) as tld:
        goal = tld.goals[goal_id]
        kept = _remove_requested_images(goal.images)
        removed_count = len(goal.images) - len(kept)
        goal.name = name
        goal.description = description
        goal.images = kept + images
        goal.last_modified = datetime.now()

    log_event("todoist", "todoist.goal_updated", goal_id=goal_id,
              images_added=len(images), images_removed=removed_count)
    return _default_redirect()

@goals.route('/delete', methods=["POST"])
def delete_goal():
    req_data = request.args

    goal_id = int(req_data['goal_id'])
    keep_children = req_data.get('keep_children') == '1'
    with DataInterface().edit_goals(cur_user()) as tld:
        delete_goal_in_tree(tld, goal_id, keep_children)

    log_event("todoist", "todoist.goal_deleted", goal_id=goal_id, keep_children=keep_children)
    return _default_redirect()
