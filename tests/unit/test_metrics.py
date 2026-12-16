"""Unit tests for metrics module"""

import pytest
from contextlib import contextmanager
from unittest.mock import patch
from datetime import datetime


def _mock_edit_data(metrics):
    """Return a context manager standing in for DataInterface.edit_data, yielding
    the given Metrics object so the route mutates it in place (and the test can
    assert on it)."""
    @contextmanager
    def _cm(user):
        yield metrics
    return _cm

from web_app.users import User
from web_app.metrics.app_data import Metric, DataPoint, Metrics


@pytest.fixture
def test_user():
    """Create a test user"""
    return User(username='testuser', password='testpass', folder='test_folder', is_admin=False)


@pytest.fixture
def test_metric():
    """Create a test metric"""
    return Metric(
        id=1,
        name='Test Metric',
        data=[
            DataPoint(date=datetime(2026, 2, 1), value=10.0),
            DataPoint(date=datetime(2026, 2, 2), value=15.0),
            DataPoint(date=datetime(2026, 2, 3), value=12.0),
        ],
        unit='kg',
        description='Test metric description',
        creation_date=datetime(2026, 1, 1),
        last_modified=datetime(2026, 2, 1)
    )


@pytest.fixture
def test_metrics():
    """Create test metrics with different last_modified times"""
    metric1 = Metric(
        id=1,
        name='Weight',
        data=[DataPoint(date=datetime(2026, 2, 1), value=70.0)],
        unit='kg',
        description='Body weight',
        creation_date=datetime(2026, 1, 1),
        last_modified=datetime(2026, 2, 1, 10, 0, 0)  # Oldest
    )
    metric2 = Metric(
        id=2,
        name='Steps',
        data=[DataPoint(date=datetime(2026, 2, 1), value=10000.0)],
        unit='steps',
        description='Daily steps',
        creation_date=datetime(2026, 1, 1),
        last_modified=datetime(2026, 2, 1, 12, 0, 0)  # Middle
    )
    metric3 = Metric(
        id=3,
        name='Calories',
        data=[DataPoint(date=datetime(2026, 2, 1), value=2000.0)],
        unit='kcal',
        description='Daily calories',
        creation_date=datetime(2026, 1, 1),
        last_modified=datetime(2026, 2, 1, 14, 0, 0)  # Most recent
    )
    return Metrics(metrics={1: metric1, 2: metric2, 3: metric3})


@pytest.fixture
def auth_mock(test_user, auth_loader):
    return auth_loader(test_user)


class TestMetricsLastModified:
    """Tests for metrics last_modified functionality"""

    @patch('web_app.metrics.DataInterface')
    def test_metrics_sorted_by_last_modified(self, mock_di_class, client, auth_mock, test_metrics):
        """Test that metrics are sorted by last_modified (most recent first)"""
        mock_di = mock_di_class.return_value
        mock_di.load_data.return_value = test_metrics

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.id

        response = client.get('/metrics/')

        assert response.status_code == 200
        # The metrics should be rendered in order: Calories (14:00), Steps (12:00), Weight (10:00)
        html = response.data.decode()
        # Check that Calories appears before Steps, and Steps before Weight
        calories_pos = html.find('Calories')
        steps_pos = html.find('Steps')
        weight_pos = html.find('Weight')
        assert calories_pos < steps_pos < weight_pos, "Metrics should be sorted by last_modified descending"

    @patch('web_app.metrics.DataInterface')
    def test_edit_metric_updates_last_modified(self, mock_di_class, client, auth_mock):
        """Test that editing a metric updates last_modified"""
        old_time = datetime(2026, 1, 1, 10, 0, 0)
        metric = Metric(
            id=1,
            name='Weight',
            data=[],
            unit='kg',
            last_modified=old_time
        )
        metrics = Metrics(metrics={1: metric})

        mock_di = mock_di_class.return_value
        mock_di.edit_data = _mock_edit_data(metrics)

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.id

        response = client.post('/metrics/edit', data={
            'metric_id': '1',
            'name': 'Body Weight',
            'units': 'lbs',
            'description': 'Updated description'
        })

        assert response.status_code == 302
        # Verify last_modified was updated (should be different from old_time)
        assert metric.last_modified != old_time
        assert metric.last_modified > old_time

    @patch('web_app.metrics.DataInterface')
    def test_log_metric_updates_last_modified(self, mock_di_class, client, auth_mock):
        """Test that logging a metric value updates last_modified"""
        old_time = datetime(2026, 1, 1, 10, 0, 0)
        metric = Metric(
            id=1,
            name='Weight',
            data=[],
            unit='kg',
            last_modified=old_time
        )
        metrics = Metrics(metrics={1: metric})

        mock_di = mock_di_class.return_value
        mock_di.edit_data = _mock_edit_data(metrics)

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.id

        response = client.post('/metrics/log', data={
            'metric_id': '1',
            'value': '75.5'
        })

        assert response.status_code == 302
        # Verify last_modified was updated
        assert metric.last_modified != old_time
        assert metric.last_modified > old_time
        # Verify data point was added
        assert len(metric.data) == 1
        assert metric.data[0].value == 75.5


@patch('web_app.metrics.DataInterface')
def test_log_to_multiple_subplots_with_notes_and_chart(mock_di_class, client, auth_mock):
    metric = Metric(id=1, name='Blood Pressure', data=[], unit='mmHg')
    metrics = Metrics(metrics={1: metric})
    mock_di = mock_di_class.return_value
    mock_di.edit_data = _mock_edit_data(metrics)
    mock_di.load_data.return_value = metrics

    with client.session_transaction() as sess:
        sess['_user_id'] = auth_mock.id

    client.post('/metrics/log', data={'metric_id': '1', 'value': '120', 'subplot': ' Systolic ', 'note': 'after run'})
    client.post('/metrics/log', data={'metric_id': '1', 'value': '80', 'subplot': 'Diastolic'})
    client.post('/metrics/log', data={'metric_id': '1', 'value': '90'})
    rejected = client.post('/metrics/log', data={'metric_id': '1', 'value': '1', 'note': 'x' * 501})

    assert rejected.status_code == 302
    assert [(p.value, p.subplot, p.note) for p in metric.data] == [
        (120.0, 'Systolic', 'after run'), (80.0, 'Diastolic', ''), (90.0, '', '')]
    assert metric.subplot_names == ['Systolic', 'Diastolic']

    page = client.get('/metrics/').data.decode()
    assert 'after run' in page
    assert '>Diastolic</option>' in page

    chart = client.get('/metrics/visualise/1').data.decode()
    for trace_name in ('"name":"Systolic"', '"name":"Diastolic"', '"name":"Blood Pressure"'):
        assert trace_name in chart
    assert '"showlegend":true' in chart
    assert 'after run' in chart


@patch('web_app.metrics.DataInterface')
def test_edit_and_delete_data_points(mock_di_class, client, auth_mock):
    legacy = DataPoint.model_validate({'date': '2026-02-01T08:00:00', 'value': 70, 'plot': 'Morning'})
    metric = Metric(id=1, name='Weight', unit='kg', data=[
        legacy, DataPoint(date=datetime(2026, 2, 2, 8), value=71)])
    metrics = Metrics(metrics={1: metric})
    mock_di = mock_di_class.return_value
    mock_di.edit_data = _mock_edit_data(metrics)
    mock_di.load_data.return_value = metrics

    with client.session_transaction() as sess:
        sess['_user_id'] = auth_mock.id

    assert legacy.subplot == 'Morning'
    page = client.get('/metrics/').data.decode()
    assert page.index('data-original-date="2026-02-02T08:00:00"') < page.index('data-original-date="2026-02-01T08:00:00"')

    client.post('/metrics/data/edit', data={
        'metric_id': '1', 'index': '1', 'original_date': '2026-02-02T08:00:00',
        'value': '72.5', 'date': '2026-01-30T07:15', 'subplot': 'Evening', 'note': 'fixed typo'})
    assert metric.data[1] == DataPoint(
        date=datetime(2026, 1, 30, 7, 15), value=72.5, subplot='Evening', note='fixed typo')

    # A stale page (the point at index 0 no longer has the date it rendered with) changes nothing.
    client.post('/metrics/data/delete', data={'metric_id': '1', 'index': '0', 'original_date': '2026-02-02T08:00:00'})
    assert len(metric.data) == 2

    client.post('/metrics/data/delete', data={'metric_id': '1', 'index': '0', 'original_date': '2026-02-01T08:00:00'})
    assert [p.value for p in metric.data] == [72.5]
    assert metric.model_dump()['data'][0]['subplot'] == 'Evening'


def test_metrics_mutations_use_partial_page_updates():
    template = open('web_app/metrics/templates/metrics_page.html').read()
    script = open('web_app/metrics/static/script.js').read()

    assert 'data-async-mutation' in template
    assert 'refreshMetricsPage' in script
    assert 'window.location.reload' not in script


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
