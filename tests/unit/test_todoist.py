"""Unit tests for todoist module"""

import pytest
from unittest.mock import Mock, patch
from datetime import date, datetime, timedelta
from io import BytesIO

from flask import request
from PIL import Image

from web_app.config import ConfigManager
from web_app.encryption.cipher import is_sealed
from web_app.maintenance import get_maintenance_jobs
from web_app.users import User
from web_app.todoist import (
    _get_filtered_summary_goals,
    _goals_to_blocks,
)
from web_app.todoist.data_interface import DataInterface, Goal, GoalState, Goals
from web_app.todoist.visualiser import get_completions_per_week


@pytest.fixture
def test_user():
    """Create a test user"""
    return User(username='testuser', password='testpass', folder='test_folder', is_admin=False)


@pytest.fixture
def auth_mock(test_user, auth_loader):
    return auth_loader(test_user)


@pytest.fixture
def test_goal():
    """Create a test goal"""
    return Goal(
        id=1,
        name='Complete project',
        state=GoalState.ACTIVE,
        description='Finish the project',
        creation_date=datetime(2026, 1, 1),
        last_modified=datetime(2026, 2, 1)
    )


@pytest.fixture
def test_goals(test_goal):
    """Create multiple test goals"""
    goals = [
        test_goal,
        Goal(
            id=2,
            name='Exercise',
            state=GoalState.COMPLETED,
            description='Daily exercise',
            creation_date=datetime(2026, 1, 15),
            last_modified=datetime(2026, 2, 2),
            completion_date=datetime(2026, 2, 2)
        ),
        Goal(
            id=3,
            name='Read book',
            state=GoalState.BACKLOGGED,
            description='Read the book',
            creation_date=datetime(2026, 1, 20),
            last_modified=datetime(2026, 2, 3)
        ),
    ]
    return Goals(goals={goal.id: goal for goal in goals})


class TestTodoistHelperFunctions:
    """Tests for todoist helper functions"""

    @patch('web_app.todoist.DataInterface')
    def test_child_goals_excluded_from_summary(self, mock_di, test_user):
        """Child goals with a parent should not appear in the top-level summary"""
        parent = Goal(id=1, name='Parent', state=GoalState.ACTIVE,
                      last_modified=datetime(2026, 2, 1), children=[2])
        child = Goal(id=2, name='Child', state=GoalState.ACTIVE,
                     last_modified=datetime(2026, 2, 1), parent=1)
        mock_instance = Mock()
        mock_instance.load_goals.return_value = Goals(goals={1: parent, 2: child})
        mock_di.return_value = mock_instance

        goals, _ = _get_filtered_summary_goals(test_user)

        assert len(goals) == 1
        assert goals[0].id == 1

    @patch('web_app.todoist.DataInterface')
    def test_summary_sorted_by_most_recent_subgoal(self, mock_di, test_user):
        """Parent goal with a recently modified subgoal should sort above an older parent"""
        older_parent = Goal(id=1, name='Older', state=GoalState.ACTIVE,
                            last_modified=datetime(2026, 1, 1), children=[3])
        newer_parent = Goal(id=2, name='Newer standalone', state=GoalState.ACTIVE,
                            last_modified=datetime(2026, 1, 10))
        recent_child = Goal(id=3, name='Recent child', state=GoalState.ACTIVE,
                            last_modified=datetime(2026, 1, 20), parent=1)
        mock_instance = Mock()
        mock_instance.load_goals.return_value = Goals(goals={1: older_parent, 2: newer_parent, 3: recent_child})
        mock_di.return_value = mock_instance

        goals, _ = _get_filtered_summary_goals(test_user)

        assert goals[0].id == 1  # older_parent sorts first because its child is most recent

    def test_goals_are_grouped_by_recent_day_then_month(self):
        now = datetime.now()
        dates = [now, now, now - timedelta(days=1), datetime(2025, 3, 20), datetime(2025, 3, 2), datetime(2025, 1, 5)]
        goals = [Goal(id=i, name=str(i), state=GoalState.ACTIVE, last_modified=d) for i, d in enumerate(dates)]

        blocks = _goals_to_blocks(goals, lambda goal: goal.last_modified)
        assert [(label, [goal.id for goal in group]) for label, group in blocks] == [
            ('Today', [0, 1]), ('Yesterday', [2]), ('March 2025', [3, 4]), ('January 2025', [5])]


@pytest.fixture
def stored_goals(client, auth_mock, unlocked_keyholder, test_user):
    """Drive the routes against real, encrypted, isolated storage holding three nested goals."""
    with client.session_transaction() as sess:
        sess['_user_id'] = auth_mock.get_id()
    with DataInterface().edit_goals(test_user) as tld:
        old = datetime(2025, 3, 1)
        tld.goals = {
            0: Goal(id=0, name='Renovate', state=GoalState.COMPLETED, completion_date=old, children=[1]),
            1: Goal(id=1, name='Choose tiles', state=GoalState.FAILED, last_modified=old, parent=0),
            2: Goal(id=2, name='Learn Japanese', state=GoalState.BACKLOGGED),
        }
    return lambda: DataInterface().load_goals(test_user).goals


def test_toggle_sets_requested_state_from_any_state(client, stored_goals):
    def toggle(goal_id, state):
        return client.post('/todoist/goal/toggle_state', json={'goal_id': goal_id, 'state': state}).status_code

    assert toggle(2, True) == 200
    completed_at = stored_goals()[2].completion_date
    assert stored_goals()[2].state == GoalState.COMPLETED and completed_at
    assert toggle(2, True) == 200  # repeating a request does not flip the goal back
    assert stored_goals()[2].completion_date == completed_at
    assert toggle(2, False) == 200
    assert (stored_goals()[2].state, stored_goals()[2].completion_date) == (GoalState.ACTIVE, None)
    assert toggle(99, True) == 404


def test_closed_goals_can_be_reopened_with_their_closed_parents(client, stored_goals):
    page = client.get('/todoist/completed_goals').data.decode()
    assert 'Choose tiles' in page and 'Failed' in page
    assert 'Choose tiles' not in client.get('/todoist/').data.decode()

    assert client.post('/todoist/goal/reopen?goal_id=1').location == '/todoist/completed_goals'
    assert {goal.state for goal_id, goal in stored_goals().items() if goal_id != 2} == {GoalState.ACTIVE}
    assert 'Choose tiles' in client.get('/todoist/').data.decode()


def test_progress_logs_can_be_added_edited_and_deleted(client, stored_goals):
    def logs():
        return [log.text for log in stored_goals()[2].logs]

    client.post('/todoist/goal/log?goal_id=2', data={'log': 'Café lesson 🎉\r\nsee https://example.com/a <b>'})
    client.post('/todoist/goal/log?goal_id=2', data={'log': 'Second'})
    client.post('/todoist/goal/log?goal_id=2', data={'log': '  '})
    assert logs() == ['Café lesson 🎉\nsee https://example.com/a <b>', 'Second']
    assert stored_goals()[2].description == ''

    page = client.get('/todoist/').data.decode()
    assert page.index('>Second</div>') < page.index('Café lesson 🎉')  # newest first
    assert '<a href="https://example.com/a"' in page and '&lt;b&gt;' in page

    first, second = stored_goals()[2].logs
    client.post('/todoist/goal/log/edit', data={'goal_id': '2', 'log_id': second.id, 'log': 'Second, fixed'})
    client.post('/todoist/goal/log/delete', data={'goal_id': '2', 'log_id': first.id})
    client.post('/todoist/goal/log/delete', data={'goal_id': '2', 'log_id': first.id})  # already gone
    client.post('/todoist/goal/log/edit', data={'goal_id': '2', 'log_id': first.id, 'log': 'x'})
    assert logs() == ['Second, fixed']


def _legacy(day, text, newline='\n'):
    return newline.join(['', '', '-' * 10, day, text, '-' * 10])


def test_log_migration_moves_only_well_formed_logs(stored_goals, test_user):
    lost_divider = f"\n\n{'-' * 10}\n03/03/2025\nclosing line was deleted"
    descriptions = {
        0: 'Plan' + _legacy('01/03/2025', 'one\n\nparagraph two') + _legacy('02/03/2025', 'two') + '\n\nmy own footer',
        # Saving the edit form turns newlines into CRLF and drops the first one.
        1: (_legacy('01/03/2025', 'web', '\r\n') + _legacy('02/03/2025', 'later', '\r\n'))[2:],
        2: 'Keep' + _legacy('99/99/2025', 'bad date') + _legacy('01/03/2025', ' ')
           + lost_divider + _legacy('04/03/2025', 'good'),
    }
    with DataInterface().edit_goals(test_user) as tld:
        for goal_id, description in descriptions.items():
            tld.goals[goal_id].description = description
        tld.goals[0].add_log('written after the update')
        before = {goal.id: goal.last_modified for goal in tld.goals.values()}

    run = get_maintenance_jobs()['todoist-extract-logs'].run
    preview = run(True)
    assert '5 progress log(s)' in preview.summary and len(preview.details) == 3
    assert {i: goal.description for i, goal in stored_goals().items()} == descriptions

    run(False)
    goals = stored_goals()
    assert goals[0].description == 'Plan\n\nmy own footer'
    assert [log.text for log in goals[0].logs] == ['one\n\nparagraph two', 'two', 'written after the update']
    assert goals[0].logs[1].created_at == datetime(2025, 3, 2)
    assert (goals[1].description, [log.text for log in goals[1].logs]) == ('', ['web', 'later'])
    assert goals[2].description == descriptions[2].removesuffix(_legacy('04/03/2025', 'good'))
    assert [log.text for log in goals[2].logs] == ['good']
    assert {goal.id: goal.last_modified for goal in goals.values()} == before

    assert run(False).details == []
    assert stored_goals() == goals


def test_velocity_page_charts_a_single_completion(client, stored_goals):
    page = client.get('/todoist/visualise/goal_velocity')
    assert page.status_code == 200 and b'4-week average' in page.data


def test_completions_per_week_includes_empty_weeks_up_to_today():
    completions = [date(2026, 2, 8), date(2026, 2, 2), date(2026, 2, 16)]
    assert get_completions_per_week(completions, date(2026, 2, 25)) == {
        date(2026, 2, 2): 2, date(2026, 2, 9): 0, date(2026, 2, 16): 1, date(2026, 2, 23): 0}


def test_goal_mutations_use_partial_page_updates():
    summary_template = open('web_app/todoist/templates/summary_goals.html').read()
    page_template = open('web_app/todoist/templates/summary_goals_page.html').read()
    script = open('web_app/todoist/static/script.js').read()

    assert 'data-async-mutation' in summary_template
    assert 'data-async-mutation' in page_template
    assert 'refreshTodoistPage' in script
    assert 'window.location.reload' not in script


class TestGoalReparenting:
    """Tests for changing goal hierarchy"""

    def test_reparent_goal_between_parent_and_root(self):
        from web_app.todoist.goals import reparent_goal_in_tree

        parent = Goal(id=1, name='Parent', state=GoalState.ACTIVE,
                      last_modified=datetime(2026, 1, 1), children=[2])
        child = Goal(id=2, name='Child', state=GoalState.ACTIVE,
                     last_modified=datetime(2026, 1, 1), parent=1)
        new_parent = Goal(id=3, name='New parent', state=GoalState.ACTIVE,
                          last_modified=datetime(2026, 1, 1))
        tld = Goals(goals={1: parent, 2: child, 3: new_parent})

        reparent_goal_in_tree(tld, 2, 3)

        assert parent.children == []
        assert child.parent == 3
        assert new_parent.children == [2]

        reparent_goal_in_tree(tld, 2, None)

        assert child.parent is None
        assert new_parent.children == []

    def test_reparent_goal_rejects_self_and_descendant_parent(self):
        from web_app.todoist.goals import reparent_goal_in_tree

        parent = Goal(id=1, name='Parent', state=GoalState.ACTIVE,
                      last_modified=datetime(2026, 1, 1), children=[2])
        child = Goal(id=2, name='Child', state=GoalState.ACTIVE,
                     last_modified=datetime(2026, 1, 1), parent=1, children=[3])
        grandchild = Goal(id=3, name='Grandchild', state=GoalState.ACTIVE,
                          last_modified=datetime(2026, 1, 1), parent=2)
        tld = Goals(goals={1: parent, 2: child, 3: grandchild})

        with pytest.raises(ValueError):
            reparent_goal_in_tree(tld, 1, 1)

        with pytest.raises(ValueError):
            reparent_goal_in_tree(tld, 1, 3)

        assert parent.parent is None
        assert parent.children == [2]


    @pytest.mark.parametrize('keep_children', [True, False])
    def test_delete_goal_keeps_or_deletes_subgoals(self, keep_children):
        from web_app.todoist.goals import delete_goal_in_tree

        root = Goal(id=1, name='Root', state=GoalState.ACTIVE,
                    last_modified=datetime(2026, 1, 1), children=[2])
        goal = Goal(id=2, name='Goal', state=GoalState.ACTIVE,
                    last_modified=datetime(2026, 1, 1), parent=1, children=[3])
        child = Goal(id=3, name='Child', state=GoalState.ACTIVE,
                     last_modified=datetime(2026, 1, 1), parent=2, children=[4])
        grandchild = Goal(id=4, name='Grandchild', state=GoalState.ACTIVE,
                          last_modified=datetime(2026, 1, 1), parent=3)
        tld = Goals(goals={1: root, 2: goal, 3: child, 4: grandchild})

        delete_goal_in_tree(tld, 2, keep_children)

        if keep_children:
            assert set(tld.goals) == {1, 3, 4}
            assert root.children == [3]
            assert child.parent == 1
            assert child.children == [4]
        else:
            assert set(tld.goals) == {1}
            assert root.children == []


def test_goal_creation_dates_are_independent_per_instance():
    """Regression guard: the datetime default must be evaluated per-instance
    (default_factory), not once at import — otherwise every Goal would share the
    process-start timestamp."""
    import time

    g1 = Goal(id=1, name='a', state=GoalState.ACTIVE)
    time.sleep(0.01)
    g2 = Goal(id=2, name='b', state=GoalState.ACTIVE)
    assert g1.creation_date != g2.creation_date


if __name__ == '__main__':
    pytest.main([__file__, '-v'])


def _picture(size=(64, 48), image_format='PNG', **options):
    data = BytesIO()
    Image.new('RGB', size, 'red').save(data, image_format, **options)
    return data.getvalue()


def _upload(data, name='image.png'):
    return BytesIO(data), name


def _image_files(user):
    return {path.stem: path for path in DataInterface()._images_directory(user).glob('*')}


def test_images_are_attached_shown_and_deleted_with_what_holds_them(client, stored_goals, test_user):
    photo = _picture((400, 200), 'JPEG', exif=_rotated_photo_exif())
    client.post('/todoist/goal/log?goal_id=2', data={'log': 'Lesson', 'images': [_upload(_picture())]})
    client.post('/todoist/goal/log?goal_id=2', data={'log': '', 'images': [_upload(photo, 'photo.jpg')]})
    client.post('/todoist/goal/new', data={
        'name': 'Kana', 'description': '', 'parent_id': '2',
        'images': [_upload(_picture()), _upload(_picture((10, 10)))]})
    lesson, photo_log = stored_goals()[2].logs
    child = stored_goals()[3]
    assert (lesson.text, len(lesson.images), photo_log.text, len(photo_log.images)) == ('Lesson', 1, '', 1)
    assert set(_image_files(test_user)) == {*lesson.images, *photo_log.images, *child.images}
    assert all(is_sealed(path.read_bytes()) for path in _image_files(test_user).values())

    page = client.get('/todoist/').data.decode()
    assert f'data-image-src="/todoist/images/{lesson.images[0]}.webp"' in page
    response = client.get(f'/todoist/images/{photo_log.images[0]}.webp')
    assert response.headers['Cache-Control'] == 'private, no-store'
    with Image.open(BytesIO(response.data)) as stored:
        assert (stored.format, stored.size) == ('WEBP', (200, 400))  # turned upright
        assert not stored.getexif()

    # Editing removes the chosen image and appends new ones; an entry can never end up empty.
    first, second = child.images
    client.post('/todoist/goal/edit?goal_id=3', data={
        'name': 'Kana', 'description': '', 'remove_images': first, 'images': [_upload(_picture())]})
    kept, added = stored_goals()[3].images
    assert kept == second and added != first
    edit = {'goal_id': '2', 'log_id': photo_log.id, 'log': '', 'remove_images': photo_log.images[0]}
    rejected = client.post('/todoist/goal/log/edit', data=edit)
    assert rejected.status_code == 400 and 'delete the entry' in rejected.get_json()['error']
    assert set(_image_files(test_user)) == {*lesson.images, *photo_log.images, kept, added}

    client.post('/todoist/goal/log/delete', data={'goal_id': '2', 'log_id': photo_log.id})
    assert set(_image_files(test_user)) == {*lesson.images, kept, added}
    client.post('/todoist/goal/delete?goal_id=2&keep_children=1')
    assert set(_image_files(test_user)) == {kept, added}
    client.post('/todoist/goal/new', data={
        'name': 'Hiragana', 'description': '', 'parent_id': '3', 'images': [_upload(_picture())]})
    client.post('/todoist/goal/delete?goal_id=3')
    assert not _image_files(test_user)


def _rotated_photo_exif():
    exif = Image.Exif()
    exif[0x0112] = 6  # orientation: rotated a quarter turn
    exif.get_ifd(0x8825)[1] = 'S'  # GPS latitude reference
    return exif


@pytest.mark.parametrize('limits, uploads, status, message', [
    ({}, [_picture(), b'<html>not a picture</html>'], 400, 'PNG, JPEG or WebP'),
    ({}, [_picture(image_format='GIF')], 400, 'PNG, JPEG or WebP'),
    ({'image_max_pixels': 99}, [_picture((10, 10))], 400, 'ordinary size'),
    ({'images_per_request': 1}, [_picture(), _picture()], 400, 'at most 1 images'),
    ({'user_images_max_bytes': 10}, [_picture()], 413, 'Remove some first'),
    ({}, [b'x' * (10 * 1024 * 1024)], 413, 'at most 10 MB'),
])
def test_unacceptable_images_change_nothing(
    client, stored_goals, test_user, monkeypatch, limits, uploads, status, message,
):
    for name, value in limits.items():
        monkeypatch.setattr(ConfigManager().todoist, name, value)

    response = client.post('/todoist/goal/log?goal_id=2', data={
        'log': 'Lesson', 'images': [_upload(upload) for upload in uploads]})

    assert response.status_code == status
    assert message in response.get_json()['error']
    assert stored_goals()[2].logs == []
    assert not _image_files(test_user)


def test_images_of_a_failed_edit_are_not_kept(client, stored_goals, test_user):
    response = client.post('/todoist/goal/log/edit', data={
        'goal_id': '2', 'log_id': 'gone', 'log': 'x', 'images': [_upload(_picture())]})

    assert response.status_code == 404
    assert not _image_files(test_user)


def test_images_are_served_only_intact_unlocked_and_to_their_owner(
    client, stored_goals, test_user, auth_loader, unlocked_keyholder,
):
    client.post('/todoist/goal/log?goal_id=2', data={
        'log': '', 'images': [_upload(_picture()), _upload(_picture((10, 10)))]})
    first, second = stored_goals()[2].logs[0].images
    url = f'/todoist/images/{first}.webp'
    assert client.get(url).status_code == 200
    assert client.get('/todoist/images/goals.webp').status_code == 404

    unlocked_keyholder.lock()
    assert client.get(url).status_code == 503
    unlocked_keyholder.unlock()

    files = _image_files(test_user)
    files[first].write_bytes(files[second].read_bytes())
    assert client.get(url).status_code == 500

    other = auth_loader(User('other', 'testpass', 'other_folder'))
    assert client.get(url).status_code in (302, 401)  # the first user's session is no longer valid
    with client.session_transaction() as session:
        session['_user_id'] = other.get_id()
    assert client.get(f'/todoist/images/{second}.webp').status_code == 404


def test_images_are_backed_up_sealed_and_deleted_with_the_account(client, stored_goals, test_user):
    client.post('/todoist/goal/log?goal_id=2', data={'log': '', 'images': [_upload(_picture())]})
    (image_id, path), = _image_files(test_user).items()
    di = DataInterface()

    backup = di.generate_backup_dir()
    di.backup_data(backup)
    assert (backup / 'todoist' / test_user.folder / 'images' / path.name).read_bytes() == path.read_bytes()

    di.delete_user_data(test_user)
    assert not path.exists()


def test_uploads_stay_in_memory_except_on_bulk_upload_routes(app, monkeypatch):
    from web_app import app as app_module

    data = {'images': (BytesIO(b'x' * 1024 * 1024), 'image.png')}
    with app.test_request_context('/todoist/goal/log', method='POST', data=data):
        assert isinstance(request.files['images'].stream, BytesIO)

    monkeypatch.setattr(app_module, '_request_body_limit', lambda _: 100 * 1024 * 1024)
    data = {'images': (BytesIO(b'x' * 1024 * 1024), 'image.png')}
    with app.test_request_context('/file_store/upload', method='POST', data=data):
        assert not isinstance(request.files['images'].stream, BytesIO)
