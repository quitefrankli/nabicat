"""Unit tests for file_store module"""

import pytest
import io
import binascii
import logging
import zipfile
from datetime import datetime
from unittest.mock import Mock, patch
from werkzeug.datastructures import FileStorage

from web_app.users import User
from web_app.config import ConfigManager
from web_app.file_store.data_interface import (
    DataInterface,
    Metadata,
    UserMetadata,
    FileMetadata,
    UserFileEntry
)


@pytest.fixture(autouse=True)
def _unlocked(unlocked_keyholder):
    """File Store metadata is encrypted, so these tests run with the server unlocked."""


@pytest.fixture
def test_user():
    """Create a regular test user"""
    return User(username='testuser', password='testpass', folder='test_folder', is_admin=False)


@pytest.fixture
def test_user2():
    """Create a second test user"""
    return User(username='testuser2', password='testpass2', folder='test_folder2', is_admin=False)


@pytest.fixture
def admin_user():
    """Create an admin test user"""
    return User(username='admin', password='admin', folder='admin_folder', is_admin=True)


@pytest.fixture
def auth_mock(test_user, auth_loader):
    return auth_loader(test_user)


@pytest.fixture
def data_interface(tmp_path, monkeypatch):
    """Create a DataInterface with temporary directory"""
    monkeypatch.setattr(ConfigManager(), "production_data_root", tmp_path / "data")
    return DataInterface()


@pytest.mark.parametrize('name,expected', [('renamed.csv', 'success'), ('../escape.csv', 'rejected'), ('taken.csv', 'rejected')])
def test_rename_route_updates_listing_and_download(client, auth_mock, data_interface, name, expected, caplog):
    data_interface.save_file(
        FileStorage(io.BytesIO(b'budget'), 'budget.csv'), auth_mock,
        relative_path='reports/budget.csv',
    )
    data_interface.save_file(
        FileStorage(io.BytesIO(b'existing'), 'taken.csv'), auth_mock,
        relative_path='reports/taken.csv',
    )
    with client.session_transaction() as session:
        session['_user_id'] = auth_mock.get_id()
    caplog.set_level(logging.INFO)
    with patch('web_app.file_store.DataInterface', return_value=data_interface):
        response = client.post('/file_store/rename', data={
            'source': 'reports/budget.csv', 'name': name, 'parent': 'reports',
        })
        assert response.status_code == 302
        assert 'path=reports' in response.location
        filename = name if expected == 'success' else 'budget.csv'
        listing = client.get('/file_store/?path=reports')
        assert f'data-rename-name="{filename}"' in listing.text
        download = client.get(f'/file_store/download/reports/{filename}')
        assert download.data == b'budget'
        assert f'filename={filename}' in download.headers['Content-Disposition']
    event = 'file_store.rename' if expected == 'success' else 'file_store.rename_rejected'
    assert f'"event": "{event}"' in caplog.text


@pytest.mark.parametrize('filename,mimetype,content', [
    ('reports/NOTES.TXT', 'text/plain', b'<script>alert(1)</script>'),
    ('report.pdf', 'application/pdf', b'%PDF-1.7\npreview'),
    ('photo.webp', 'image/webp', b'image preview'),
    ('song.mp3', 'audio/mpeg', b'audio preview'),
    ('clip.mp4', 'video/mp4', b'video preview'),
])
def test_list_previews_and_inline_content(client, auth_mock, data_interface, filename, mimetype, content):
    from bs4 import BeautifulSoup

    data_interface.save_file(FileStorage(io.BytesIO(content), filename), auth_mock, relative_path=filename)
    with client.session_transaction() as session:
        session['_user_id'] = auth_mock.get_id()
    parent = filename.rpartition('/')[0]
    with patch('web_app.file_store.DataInterface', return_value=data_interface):
        listing = BeautifulSoup(client.get('/file_store/', query_string={'path': parent}).text, 'html.parser')
        preview = listing.select_one('.file-preview-button')
        assert preview['aria-label'] == f'Preview {filename.rsplit("/", 1)[-1]}'
        response = client.get(preview['href'])
        assert response.status_code == 200
        assert response.mimetype == mimetype
        assert response.data == content
        assert response.headers['Content-Disposition'].startswith('inline;')
        assert response.headers['X-Content-Type-Options'] == 'nosniff'
        assert response.cache_control.private and response.cache_control.no_store
        download = client.get(preview['data-download-url'])
        assert download.headers['Content-Disposition'].startswith('attachment;')
        if mimetype.startswith(('audio/', 'video/')):
            partial = client.get(preview['href'], headers={'Range': 'bytes=0-3'})
            assert partial.status_code == 206
            assert partial.data == content[:4]
        grid = client.get('/file_store/', query_string={'path': parent, 'mode': 'grid'})
        assert 'file-preview-button' not in grid.text
        assert 'id="filePreviewModal"' not in grid.text


def test_markdown_preview_renders_formatting_but_no_active_content(client, auth_mock, data_interface):
    from bs4 import BeautifulSoup

    source = (
        '# Trip\n\n**Pack** ~~nothing~~ light\n\n- [x] tickets\n- [ ] socks\n\n'
        '| Day | Place |\n| --- | --- |\n| 1 | Kyōto |\n\n```python\nprint("<b>")\n```\n\n'
        '![map](images/map.png) https://example.com\n\n'
        '<script>alert(1)</script>\n\n<img src=x onerror=alert(1)> [bad](javascript:alert(1))\n'
    )
    data_interface.save_file(FileStorage(io.BytesIO(source.encode()), 'TRIP.MD'), auth_mock)
    with client.session_transaction() as session:
        session['_user_id'] = auth_mock.get_id()
    with patch('web_app.file_store.DataInterface', return_value=data_interface):
        listing = BeautifulSoup(client.get('/file_store/').text, 'html.parser')
        button = listing.select_one('.file-preview-button')
        assert button['data-preview-kind'] == 'markdown'
        response = client.get(button['href'])
    assert response.mimetype == 'text/html'
    assert 'sandbox' in response.headers['Content-Security-Policy']
    page = BeautifulSoup(response.text, 'html.parser')
    assert page.h1.text == 'Trip' and page.strong.text == 'Pack' and page.s.text == 'nothing'
    assert [box.has_attr('checked') for box in page.select('input[type=checkbox][disabled]')] == [True, False]
    assert [cell.text for cell in page.select('td')] == ['1', 'Kyōto']
    assert page.select_one('pre code').text == 'print("<b>")\n'
    assert [image['src'] for image in page.select('img')] == ['images/map.png']
    assert [link['href'] for link in page.select('a')] == ['https://example.com']
    assert page.script is None


def test_preview_limits_allowlist_and_user_isolation(client, auth_mock, data_interface, test_user2, monkeypatch):
    from bs4 import BeautifulSoup

    monkeypatch.setattr(ConfigManager().file_store, 'text_preview_max_bytes', 12)
    for filename in ('data.json', 'page.html', 'vector.svg', 'archive.zip'):
        data_interface.save_file(
            FileStorage(io.BytesIO(b'<script>unsafe</script>'), filename), auth_mock, relative_path=filename,
        )
    data_interface.save_file(FileStorage(io.BytesIO(b'private'), 'private.txt'), test_user2)
    with patch('web_app.file_store.DataInterface', return_value=data_interface):
        assert client.get('/file_store/preview/data.json').status_code == 302
        with client.session_transaction() as session:
            session['_user_id'] = auth_mock.get_id()
        listing = BeautifulSoup(client.get('/file_store/').text, 'html.parser')
        assert [button['data-preview-name'] for button in listing.select('.file-preview-button')] == ['data.json']
        response = client.get('/file_store/preview/data.json')
        assert response.mimetype == 'text/plain'
        assert response.data == b'<script>unsa'
        assert response.headers['X-Preview-Truncated'] == 'true'
        assert 'sandbox' in response.headers['Content-Security-Policy']
        for filename in ('page.html', 'vector.svg', 'archive.zip'):
            assert client.get(f'/file_store/preview/{filename}').status_code == 415
        for filename in ('private.txt', 'missing.txt', '../outside.txt'):
            assert client.get(f'/file_store/preview/{filename}').status_code == 404


class TestDataInterface:
    """Tests for FileStoreDataInterface with metadata-based storage"""

    def test_rename_preserves_content_and_other_users_names(self, data_interface, test_user, test_user2):
        for user in (test_user, test_user2):
            data_interface.save_file(
                FileStorage(io.BytesIO(b'budget'), 'budget.csv'), user,
                relative_path='reports/budget.csv',
            )

        data_interface.rename_file('reports/budget.csv', 'Final budget.csv', test_user)

        assert data_interface.list_files(test_user) == ['reports/Final budget.csv']
        assert data_interface.open_blob(data_interface.get_file('reports/Final budget.csv', test_user)).read() == b'budget'
        assert data_interface.list_files(test_user2) == ['reports/budget.csv']
        with pytest.raises(FileNotFoundError):
            data_interface.rename_file('reports/Final budget.csv', 'stolen.csv', test_user2)
        data_interface.rename_file('reports/Final budget.csv', 'Final budget.csv', test_user)
        assert data_interface.list_files(test_user) == ['reports/Final budget.csv']
        with pytest.raises(FileNotFoundError):
            data_interface.get_file('reports/budget.csv', test_user)

    @pytest.mark.parametrize('name', ['', ' ', '.', '..', '../escape.csv', 'sub/file.csv', 'sub\\file.csv', 'bad\x00.csv', 'taken.csv', 'folder'])
    def test_rename_rejects_invalid_names_and_collisions(self, data_interface, test_user, name):
        data_interface.save_file(FileStorage(io.BytesIO(b'original'), 'budget.csv'), test_user)
        data_interface.save_file(FileStorage(io.BytesIO(b'existing'), 'taken.csv'), test_user)
        data_interface.create_folder('folder', test_user)

        with pytest.raises(ValueError):
            data_interface.rename_file('budget.csv', name, test_user)

        assert data_interface.open_blob(data_interface.get_file('budget.csv', test_user)).read() == b'original'
        assert data_interface.open_blob(data_interface.get_file('taken.csv', test_user)).read() == b'existing'

    def test_nested_folder_file_can_be_moved_and_deleted(self, data_interface, test_user):
        data_interface.create_folder('reports/2026', test_user)
        data_interface.save_file(
            FileStorage(io.BytesIO(b'budget'), 'budget.csv', content_type='text/csv'),
            test_user,
            relative_path='reports/2026/budget.csv',
        )

        directory = data_interface.list_directory('reports/2026', test_user)
        assert [item['name'] for item in directory['files']] == ['budget.csv']

        data_interface.move_paths(['reports/2026/budget.csv'], 'reports', test_user)
        assert data_interface.get_file('reports/budget.csv', test_user)

        data_interface.delete_paths(['reports'], test_user)
        assert data_interface.list_directory('', test_user) == {'folders': [], 'files': []}

    def test_list_directory_recent_combines_files_and_folders_newest_first(
        self, data_interface, test_user
    ):
        data_interface.save_file(
            FileStorage(io.BytesIO(b'old'), 'old.txt'), test_user,
        )
        data_interface.save_file(
            FileStorage(io.BytesIO(b'nested'), 'nested.txt'), test_user,
            relative_path='recent-folder/nested.txt',
        )
        data_interface.save_file(
            FileStorage(io.BytesIO(b'new'), 'new.txt'), test_user,
        )
        with data_interface.edit_metadata() as metadata:
            dates = {
                'old.txt': '2026-01-01T10:00:00',
                'recent-folder/nested.txt': '2026-03-01T10:00:00',
                'new.txt': '2026-02-01T10:00:00',
            }
            for entry in metadata.users[test_user.id].files:
                entry.uploaded_at = dates[data_interface._entry_path(entry)]

        directory = data_interface.list_directory('', test_user, recent=True)

        assert [(item['kind'], item['name']) for item in directory['items']] == [
            ('folder', 'recent-folder'),
            ('file', 'new.txt'),
            ('file', 'old.txt'),
        ]

    def test_batch_operations_move_and_delete_nested_selections(self, data_interface, test_user):
        data_interface.create_folder('reports/2026', test_user)
        data_interface.save_file(
            FileStorage(io.BytesIO(b'budget'), 'budget.csv', content_type='text/csv'),
            test_user,
            relative_path='reports/2026/budget.csv',
        )
        data_interface.save_file(
            FileStorage(io.BytesIO(b'notes'), 'notes.txt', content_type='text/plain'),
            test_user,
        )

        data_interface.move_paths(
            ['reports', 'reports/2026/budget.csv', 'notes.txt'], 'archive', test_user,
        )

        assert data_interface.list_directory('', test_user)['folders'] == [{'name': 'archive', 'path': 'archive'}]
        assert [item['name'] for item in data_interface.list_directory('archive', test_user)['files']] == ['notes.txt']
        assert data_interface.get_file('archive/reports/2026/budget.csv', test_user)

        data_interface.save_file(
            FileStorage(io.BytesIO(b'existing'), 'notes.txt', content_type='text/plain'),
            test_user,
            relative_path='target/notes.txt',
        )
        with pytest.raises(ValueError, match='Destination already exists'):
            data_interface.move_paths(['archive/notes.txt'], 'target', test_user)
        assert data_interface.get_file('archive/notes.txt', test_user)

        data_interface.delete_paths(['archive/reports', 'archive/reports/2026/budget.csv'], test_user)

        assert data_interface.list_directory('archive', test_user)['files'][0]['name'] == 'notes.txt'
        assert data_interface.list_directory('archive/reports', test_user) == {'folders': [], 'files': []}

    def test_folder_import_rejects_file_folder_path_collision(self, data_interface, test_user):
        data_interface.save_file(FileStorage(io.BytesIO(b'file'), 'reports'), test_user)

        with pytest.raises(ValueError, match='folder path'):
            data_interface.save_files(
                [(FileStorage(io.BytesIO(b'budget'), 'budget.csv'), 'reports/budget.csv')],
                [],
                test_user,
            )

    def test_save_file_streams_large_upload_in_chunks(self, data_interface, test_user):
        """Uploads are copied incrementally rather than buffered in memory."""
        class ChunkOnlyStream(io.BytesIO):
            def __init__(self, data):
                super().__init__(data)
                self.read_sizes = []

            def read(self, size=-1):
                assert size > 0
                self.read_sizes.append(size)
                return super().read(size)

        file_data = b"a" * (ConfigManager().file_store.upload_stream_chunk_bytes * 2 + 1)
        stream = ChunkOnlyStream(file_data)
        file_storage = Mock(filename='large.bin', content_type='application/octet-stream', stream=stream)

        data_interface.save_file(file_storage, test_user)

        assert data_interface.open_blob(data_interface.get_file('large.bin', test_user)).read() == file_data
        assert stream.read_sizes == [ConfigManager().file_store.upload_stream_chunk_bytes] * 4

    def test_get_metadata_empty(self, data_interface):
        """Test getting metadata when file doesn't exist"""
        metadata = data_interface.get_metadata()

        assert isinstance(metadata, Metadata)
        assert metadata.users == {}
        assert metadata.files == {}

    def test_save_and_load_metadata(self, data_interface):
        """Test saving and loading metadata"""
        metadata = Metadata()
        metadata.users['user1'] = UserMetadata(
            user_id='user1',
            files=[UserFileEntry(blob_id=123, original_name='test.txt')]
        )
        metadata.files[123] = FileMetadata(
            blob_id=123,
            original_name='test.txt',
            size=100,
            upload_date=datetime.now().isoformat()
        )

        data_interface._save_metadata(metadata)

        loaded = data_interface.get_metadata()
        assert 'user1' in loaded.users
        assert 123 in loaded.files
        assert loaded.files[123].original_name == 'test.txt'
        assert len(loaded.users['user1'].files) == 1

    def test_save_file_new(self, data_interface, test_user):
        """Test saving a new file"""
        file_data = b'test content'
        file_storage = FileStorage(io.BytesIO(file_data), 'test.txt', content_type='text/plain')

        blob_id = data_interface.save_file(file_storage, test_user)

        # Verify file was saved
        assert data_interface.open_blob(data_interface.get_file('test.txt', test_user)).read() == file_data

        # Verify metadata
        metadata = data_interface.get_metadata()
        assert test_user.id in metadata.users
        assert len(metadata.users[test_user.id].files) == 1
        assert metadata.users[test_user.id].files[0].blob_id == blob_id
        assert metadata.users[test_user.id].files[0].original_name == 'test.txt'
        assert blob_id in metadata.files
        assert metadata.files[blob_id].original_name == 'test.txt'

    def test_uploads_never_share_blobs(self, data_interface, test_user, test_user2):
        """Equal checksums or contents must never make one upload read another's bytes."""
        # "plumless" and "buckeroo" are a well-known CRC32 collision.
        assert binascii.crc32(b'plumless') == binascii.crc32(b'buckeroo')
        data_interface.save_file(FileStorage(io.BytesIO(b'plumless'), 'planted.txt'), test_user2)
        data_interface.save_file(FileStorage(io.BytesIO(b'buckeroo'), 'mine.txt'), test_user)
        data_interface.save_file(FileStorage(io.BytesIO(b'buckeroo'), 'copy.txt'), test_user)
        data_interface.save_file(FileStorage(io.BytesIO(b'buckeroo'), 'theirs.txt'), test_user2)

        read = lambda name, user: data_interface.open_blob(data_interface.get_file(name, user)).read()  # noqa: E731
        assert read('mine.txt', test_user) == b'buckeroo'
        assert read('copy.txt', test_user) == b'buckeroo'
        assert read('planted.txt', test_user2) == b'plumless'
        metadata = data_interface.get_metadata()
        assert len(metadata.files) == 4
        assert len([path for path in data_interface.files_dir.iterdir() if path.is_file()]) == 4

        data_interface.delete_file('theirs.txt', test_user2)
        assert read('mine.txt', test_user) == b'buckeroo'

    def test_reupload_to_same_path_replaces_old_blob(self, data_interface, test_user):
        first = data_interface.save_file(FileStorage(io.BytesIO(b'v1'), 'notes.txt'), test_user)
        second = data_interface.save_file(FileStorage(io.BytesIO(b'v2'), 'notes.txt'), test_user)

        assert first != second
        assert set(data_interface.get_metadata().files) == {second}
        assert not (data_interface.files_dir / str(first)).exists()
        assert data_interface.open_blob(data_interface.get_file('notes.txt', test_user)).read() == b'v2'

    def test_get_file(self, data_interface, test_user):
        """Test looking up a file by its path"""
        file_storage = FileStorage(io.BytesIO(b'test content'), 'myfile.txt', content_type='text/plain')

        blob_id = data_interface.save_file(file_storage, test_user)

        assert data_interface.get_file('myfile.txt', test_user).blob_id == blob_id

    def test_get_file_not_found(self, data_interface, test_user):
        """Test getting non-existent file"""
        with pytest.raises(FileNotFoundError):
            data_interface.get_file('nonexistent.txt', test_user)

    def test_delete_file_single_user(self, data_interface, test_user):
        """Test deleting a file when only one user has it"""
        file_data = b'test content'
        file_storage = FileStorage(io.BytesIO(file_data), 'test.txt', content_type='text/plain')

        blob_id = data_interface.save_file(file_storage, test_user)
        file_path = data_interface.files_dir / str(blob_id)

        assert file_path.exists()

        data_interface.delete_file('test.txt', test_user)

        # File should be deleted from disk
        assert not file_path.exists()

        # Metadata should be cleaned up
        metadata = data_interface.get_metadata()
        assert blob_id not in metadata.files
        assert not any(f.blob_id == blob_id for f in metadata.users[test_user.id].files)

    def test_list_files(self, data_interface, test_user):
        """Test listing user files"""
        # New user should have empty list
        files = data_interface.list_files(test_user)
        assert files == []

        # Add some files
        for filename in ['file1.txt', 'file2.txt']:
            file_storage = FileStorage(io.BytesIO(filename.encode()), filename, content_type='text/plain')
            data_interface.save_file(file_storage, test_user)

        files = data_interface.list_files(test_user)
        assert sorted(files) == ['file1.txt', 'file2.txt']

    def test_list_files_with_metadata(self, data_interface, test_user):
        """Test listing files with metadata"""
        file_storage = FileStorage(io.BytesIO(b'test content'), 'test.txt', content_type='text/plain')

        data_interface.save_file(file_storage, test_user)

        files = data_interface.list_files_with_metadata(test_user)

        assert len(files) == 1
        assert files[0]['name'] == 'test.txt'
        assert files[0]['size'] == 12
        assert 'size_formatted' in files[0]
        assert 'modified_formatted' in files[0]
        assert files[0]['mime_type'] == 'text/plain'

    def test_get_total_storage_size_new_user(self, data_interface, test_user):
        """Test storage size for new user"""
        size = data_interface.get_total_storage_size(test_user)
        assert size == 0

    def test_get_total_storage_size_with_files(self, data_interface, test_user):
        """Test storage size calculation"""
        file1_data = b'a' * 100
        file2_data = b'b' * 200

        for filename, data in [('file1.txt', file1_data), ('file2.txt', file2_data)]:
            file_storage = FileStorage(io.BytesIO(data), filename, content_type='text/plain')
            data_interface.save_file(file_storage, test_user)

        size = data_interface.get_total_storage_size(test_user)
        assert size == 300

    def test_get_user_metadata_new_user(self, data_interface, test_user):
        """Test getting metadata for new user"""
        user_meta = data_interface.get_user_metadata(test_user)

        assert user_meta.user_id == test_user.id
        assert user_meta.files == []


class TestFileStoreRoutes:
    """Tests for file_store routes"""

    @patch('web_app.file_store.DataInterface')
    def test_index_list_mode(self, mock_di_class, client, auth_mock):
        """Test index page in list mode"""
        mock_di = mock_di_class.return_value
        file_item = {
            'name': 'file1.txt', 'path': 'file1.txt', 'size': 100,
            'size_formatted': '100.0 B', 'mime_type': 'text/plain', 'kind': 'file',
        }
        mock_di.list_directory.return_value = {
            'folders': [], 'files': [file_item], 'items': [file_item],
        }
        mock_di.get_total_storage_size.return_value = 100
        mock_di.quota_bytes.return_value = 1000

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        response = client.get('/file_store/?mode=list')

        assert response.status_code == 200
        assert b'file1.txt' in response.data
        assert b'data-bs-target="#uploadModal"' in response.data
        assert b'class="btn btn-outline-secondary btn-sm move-button"' not in response.data
        assert b'Delete file' not in response.data
        assert b'id="galleryColumns"' not in response.data

    @patch('web_app.file_store.DataInterface')
    def test_index_grid_mode_shows_folders_and_images_only(self, mock_di_class, client, auth_mock):
        """Grid mode is a visual gallery, not a second file list."""
        mock_di = mock_di_class.return_value
        mock_di.list_directory.return_value = {'folders': [
            {'name': 'Photos', 'path': 'photos'},
        ], 'files': [
            {'name': 'photo.jpg', 'path': 'photo.jpg', 'size': 100,
             'size_formatted': '100.0 B', 'mime_type': 'image/jpeg'},
            {'name': 'document.txt', 'path': 'document.txt', 'size': 200,
             'size_formatted': '200.0 B', 'mime_type': 'text/plain'},
        ]}
        mock_di.get_total_storage_size.return_value = 300
        mock_di.quota_bytes.return_value = 1000

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        response = client.get('/file_store/?mode=grid')

        assert response.status_code == 200
        assert b'file-directory file-grid' in response.data
        assert b'file-grid-folder' in response.data
        assert b'file-grid-folder-name' in response.data
        assert b'Photos' in response.data
        assert b'data-thumbnail-src=' in response.data
        assert b'id="galleryColumns"' in response.data
        assert b'min="2"' in response.data
        assert b'max="10"' in response.data
        assert b'value="5"' in response.data
        assert b'id="modalImage"' in response.data
        assert b'modal-fullscreen-md-down' in response.data
        assert b'imageModalLabel' not in response.data
        assert b'data-gallery-swipe-min-distance-px' not in response.data
        assert b'id="previousImage"' not in response.data
        assert b'id="nextImage"' not in response.data
        assert b'photo.jpg' in response.data
        assert b'document.txt' not in response.data
        assert b'file-grid-actions' not in response.data

    @patch('web_app.file_store.DataInterface')
    def test_grid_mode_uses_nested_thumbnail_path(self, mock_di_class, client, auth_mock):
        mock_di = mock_di_class.return_value
        mock_di.list_directory.return_value = {'folders': [], 'files': [
            {'name': 'photo.jpg', 'path': 'photos/photo.jpg', 'size': 100,
             'size_formatted': '100.0 B', 'mime_type': 'image/jpeg'},
        ]}
        mock_di.get_total_storage_size.return_value = 100
        mock_di.quota_bytes.return_value = 1000

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        response = client.get('/file_store/?mode=grid')

        assert response.status_code == 200
        assert b'/file_store/thumbnail/photos/photo.jpg' in response.data

    @patch('web_app.file_store.DataInterface')
    def test_upload_file_success(self, mock_di_class, client, auth_mock, caplog):
        """Test successful file upload"""
        mock_di = mock_di_class.return_value
        mock_di.get_total_storage_size.return_value = 0
        mock_di.save_file = Mock(return_value=123)

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        caplog.set_level(logging.INFO)
        data = {'file': (io.BytesIO(b'test content'), 'test.txt')}
        response = client.post('/file_store/upload', data=data, content_type='multipart/form-data')

        assert response.status_code == 302  # Redirect
        assert '"event": "file_store.upload"' in caplog.text
        assert '"files": 1' in caplog.text

    @patch('web_app.file_store.DataInterface')
    def test_upload_file_rejection_is_logged(self, mock_di_class, client, auth_mock, caplog):
        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        caplog.set_level(logging.WARNING)
        response = client.post('/file_store/upload', data={}, content_type='multipart/form-data')

        assert response.status_code == 302
        assert '"event": "file_store.upload_rejected"' in caplog.text

    def test_download_file(self, client, auth_mock, data_interface, test_user, caplog):
        data_interface.save_file(FileStorage(io.BytesIO(b'download test content'), 'report.csv'), test_user)
        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        caplog.set_level(logging.INFO)
        response = client.get('/file_store/download/report.csv')

        assert response.status_code == 200
        assert response.data == b'download test content'
        assert 'filename=report.csv' in response.headers['Content-Disposition']
        assert '"event": "file_store.download"' in caplog.text
        assert 'report.csv' not in caplog.text

    @patch('web_app.file_store.DataInterface')
    def test_bulk_routes_submit_all_selected_paths(self, mock_di_class, client, auth_mock):
        mock_di = mock_di_class.return_value
        moved = []
        deleted = []
        # Flask's current_user is a request proxy; record identity during the call.
        mock_di.move_paths.side_effect = lambda paths, destination, user: moved.append(
            (paths, destination, user.id)
        )
        mock_di.delete_paths.side_effect = lambda paths, user: deleted.append((paths, user.id))
        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        move_response = client.post('/file_store/move-selected', data={
            'paths': ['reports', 'notes.txt'], 'destination': 'archive', 'parent': 'inbox',
        })
        delete_response = client.post('/file_store/delete-selected', data={
            'paths': ['reports', 'notes.txt'], 'parent': 'inbox',
        })

        assert move_response.status_code == 302
        assert delete_response.status_code == 302
        assert moved == [(['reports', 'notes.txt'], 'archive', auth_mock.id)]
        assert deleted == [(['reports', 'notes.txt'], auth_mock.id)]

    def test_download_folder_returns_nested_zip(self, client, auth_mock, data_interface, test_user, caplog, monkeypatch):
        # One file under the encryption limit and one over it.
        monkeypatch.setattr(ConfigManager().file_store, 'encrypted_file_max_bytes', 8)
        data_interface.save_file(FileStorage(io.BytesIO(b'budget'), 'budget.csv'), test_user, 'reports/2026/budget.csv')
        data_interface.save_file(FileStorage(io.BytesIO(b'large notes'), 'notes.txt'), test_user, 'reports/notes.txt')
        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        caplog.set_level(logging.INFO)
        response = client.get('/file_store/download-folder/reports')

        assert response.status_code == 200
        assert '"event": "file_store.download_folder"' in caplog.text
        assert 'reports' not in caplog.text
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            assert archive.read('reports/2026/budget.csv') == b'budget'
            assert archive.read('reports/notes.txt') == b'large notes'

    @patch('web_app.file_store.DataInterface')
    def test_delete_all_files(self, mock_di_class, client, auth_mock, caplog):
        """Test deleting all files clears the user's entries in one transaction."""
        from contextlib import contextmanager

        metadata = Metadata(
            users={auth_mock.id: UserMetadata(
                user_id=auth_mock.id,
                files=[
                    UserFileEntry(blob_id=1, original_name='file1.txt', path='file1.txt'),
                    UserFileEntry(blob_id=2, original_name='file2.txt', path='file2.txt'),
                ],
                folders=['docs'],
            )},
            files={
                1: FileMetadata(blob_id=1, original_name='file1.txt', size=1, upload_date='x'),
                2: FileMetadata(blob_id=2, original_name='file2.txt', size=1, upload_date='x'),
            },
        )

        mock_di = mock_di_class.return_value
        mock_di.list_files.return_value = ['file1.txt', 'file2.txt']

        @contextmanager
        def _edit():
            yield metadata
        mock_di.edit_metadata.side_effect = _edit
        # _cleanup_unreferenced is called on the real metadata; make it a no-op.
        mock_di._cleanup_unreferenced = lambda md: None

        with client.session_transaction() as sess:
            sess['_user_id'] = auth_mock.get_id()

        caplog.set_level(logging.INFO)
        response = client.post('/file_store/delete_all')

        assert response.status_code == 302
        # The user's file/folder entries were cleared in the transaction.
        assert metadata.users[auth_mock.id].files == []
        assert metadata.users[auth_mock.id].folders == []
        assert '"event": "file_store.delete_all"' in caplog.text
        assert '"files": 2' in caplog.text


def test_versioned_images_reject_stale_content_and_other_account_cache_keys(client, auth_mock, data_interface):
    from bs4 import BeautifulSoup
    from PIL import Image
    from urllib.parse import parse_qsl, urlencode, urlsplit

    def save_image(colour):
        content = io.BytesIO()
        Image.new("RGB", (2, 2), colour).save(content, format="PNG")
        content.seek(0)
        data_interface.save_file(FileStorage(content, "photo.png", content_type="image/png"), auth_mock, relative_path="photo.png")

    save_image("green")
    with client.session_transaction() as session:
        session["_user_id"] = auth_mock.get_id()
    with patch("web_app.file_store.DataInterface", return_value=data_interface):
        listing = BeautifulSoup(client.get("/file_store/?mode=grid").text, "html.parser")
        urls = [
            listing.select_one("[data-thumbnail-src]")["data-thumbnail-src"],
            listing.select_one("[data-image-url]")["data-image-url"],
        ]
        for url in urls:
            response = client.get(url)
            assert response.status_code == 200
            assert response.mimetype.startswith("image/")
            assert response.cache_control.no_store
            parts = urlsplit(url)
            args = dict(parse_qsl(parts.query), cache_user="another-account")
            assert client.get(parts.path + "?" + urlencode(args)).status_code == 403
        save_image("blue")
        for url in urls:
            assert client.get(url).status_code == 409
        updated = BeautifulSoup(client.get("/file_store/?mode=grid").text, "html.parser")
        new_thumbnail = updated.select_one("[data-thumbnail-src]")["data-thumbnail-src"]
        assert new_thumbnail != urls[0]
        assert client.get(new_thumbnail).status_code == 200


def test_remove_orphans_keeps_uploaded_files_and_removes_leftovers(client, auth_mock, data_interface):
    import os
    import time
    from bs4 import BeautifulSoup
    from PIL import Image

    def png(colour):
        content = io.BytesIO()
        Image.new("RGB", (2, 2), colour).save(content, format="PNG")
        content.seek(0)
        return content

    with client.session_transaction() as session:
        session["_user_id"] = auth_mock.get_id()
    with patch("web_app.file_store.DataInterface", return_value=data_interface):
        upload = client.post("/file_store/upload", data={
            "file": [(png("red"), "red.png", "image/png"), (png("blue"), "blue.png", "image/png")],
        }, content_type="multipart/form-data")
        assert upload.status_code == 302
        listing = BeautifulSoup(client.get("/file_store/?mode=grid").text, "html.parser")
        thumbnails = [item["data-thumbnail-src"] for item in listing.select("[data-thumbnail-src]")]
        assert len(thumbnails) == 2 and all(client.get(url).status_code == 200 for url in thumbnails)

        # Leftovers: a thumbnail whose file is long gone and a killed upload's spool file.
        data_interface.atomic_write(data_interface.thumbnails_dir / "12345.jpg", data=b"stale")
        data_interface.atomic_write(data_interface.files_dir / "tmpabc123", data=b"partial")
        old = time.time() - 2 * ConfigManager().orphan_min_age_s
        for path in [*data_interface.files_dir.iterdir(), *data_interface.thumbnails_dir.iterdir()]:
            os.utime(path, (old, old))

        dry = data_interface.remove_orphans(dry_run=True)
        assert dry.details == [
            "file_store/files/tmpabc123: would remove (7 bytes)",
            "file_store/thumbnails/12345.jpg: would remove (5 bytes)",
        ]
        applied = data_interface.remove_orphans(dry_run=False)
        assert applied.failed == 0 and len(applied.details) == 2
        assert not (data_interface.thumbnails_dir / "12345.jpg").exists()
        assert not (data_interface.files_dir / "tmpabc123").exists()

        for name in ["red.png", "blue.png"]:
            assert client.get(f"/file_store/download/{name}").status_code == 200
        assert len(list(data_interface.thumbnails_dir.iterdir())) == 2
        assert all(client.get(url).status_code == 200 for url in thumbnails)


def _login(client, user):
    with client.session_transaction() as session:
        session['_user_id'] = user.get_id()


def _upload_archive(client, content):
    return client.post(
        '/file_store/upload', data={'folder_archive': (io.BytesIO(content), 'folder.zip')},
        headers={'X-Requested-With': 'XMLHttpRequest'},
    )


def _zip(entries, compression=zipfile.ZIP_DEFLATED):
    content = io.BytesIO()
    with zipfile.ZipFile(content, 'w', compression) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return content.getvalue()


def test_hostile_archives_are_rejected_without_leaving_files(client, auth_mock, data_interface):
    _login(client, auth_mock)
    # The first entry is good, so it is already spooled when the second one fails its checksum.
    corrupt = bytearray(_zip({'good.txt': b'good', 'bad.txt': b'unique content'}, zipfile.ZIP_STORED))
    corrupt[corrupt.index(b'unique content')] ^= 1
    encrypted = bytearray(_zip({'secret.txt': b'secret'}))
    encrypted[encrypted.index(b'PK\x01\x02') + 8] |= 1

    for content, error in (
        (_zip({'bomb.bin': bytes(1024)}, zipfile.ZIP_BZIP2), 'compression'),
        (_zip({'bomb.bin': bytes(1024)}, zipfile.ZIP_LZMA), 'compression'),
        (bytes(encrypted), 'encrypted'),
        (_zip({'/'.join(['a'] * 100) + '/file.txt': b'deep'}), 'nested'),
        (bytes(corrupt), 'CRC'),
    ):
        response = _upload_archive(client, content)
        assert response.status_code == 413
        assert error in response.json['error']
    assert data_interface.list_files(auth_mock) == []
    assert not data_interface.files_dir.exists() or not list(data_interface.files_dir.iterdir())

    assert _upload_archive(client, _zip({'docs/good.txt': b'good'})).status_code == 200
    assert client.get('/file_store/download/docs/good.txt').data == b'good'


def test_new_paths_and_entries_are_limited_but_existing_deep_paths_stay_usable(
    client, auth_mock, data_interface, monkeypatch,
):
    _login(client, auth_mock)
    config = ConfigManager().file_store
    deep = '/'.join(['a'] * (config.path_max_depth + 1))
    folders = lambda: data_interface.get_user_metadata(auth_mock).folders  # noqa: E731

    client.post('/file_store/folder', data={'path': deep})
    client.post('/file_store/folder', data={'path': 'b' * (config.path_max_chars + 1)})
    assert folders() == []

    with monkeypatch.context() as unlimited:
        unlimited.setattr(config, 'path_max_depth', 100)
        data_interface.save_file(FileStorage(io.BytesIO(b'old'), 'old.txt'), auth_mock, f'{deep}/old.txt')
    assert client.get(f'/file_store/download/{deep}/old.txt').data == b'old'
    client.post('/file_store/move-selected', data={'paths': ['a'], 'destination': 'deeper'})
    assert 'deeper' not in folders()
    client.post('/file_store/delete-selected', data={'paths': ['a']})
    assert folders() == []

    monkeypatch.setattr(config, 'user_max_entries', 2)
    assert _upload_archive(client, _zip({'x/1.txt': b'1', '2.txt': b'2'})).status_code == 413
    assert data_interface.list_files(auth_mock) == [] and not list(data_interface.files_dir.iterdir())
    assert _upload_archive(client, _zip({'1.txt': b'1', '2.txt': b'2'})).status_code == 200


def test_abandoned_folder_download_releases_everything(client, auth_mock, data_interface):
    import os
    import threading

    chunk = ConfigManager().file_store.archive_stream_chunk_bytes
    for name in 'ab':
        data_interface.save_file(
            FileStorage(io.BytesIO(os.urandom(chunk * 4)), name), auth_mock, relative_path=f'docs/{name}',
        )
    _login(client, auth_mock)
    opened = []
    open_blob = data_interface.open_blob

    def tracked_open(file):
        opened.append(open_blob(file))
        return opened[-1]

    with patch('web_app.file_store.DataInterface', return_value=data_interface), \
            patch.object(data_interface, 'open_blob', tracked_open):
        threads = threading.active_count()
        response = client.get('/file_store/download-folder/docs')
        next(response.iter_encoded())
        assert threading.active_count() == threads
        response.close()
    assert len(opened) == 1 and opened[0].closed


def test_thumbnail_refuses_image_bombs_but_shrinks_large_photos(
    client, auth_mock, data_interface, monkeypatch, caplog,
):
    from PIL import Image

    monkeypatch.setattr(ConfigManager().file_store, 'thumbnail_max_image_pixels', 1_000_000)
    for name, format_name in (('bomb.png', 'PNG'), ('photo.jpg', 'JPEG'), ('page.eps', 'EPS')):
        content = io.BytesIO()
        Image.new('RGB', (2000, 1000), 'green').save(content, format_name)
        content.seek(0)
        data_interface.save_file(FileStorage(content, name), auth_mock)
    clear = io.BytesIO()
    Image.new('LA', (600, 300), (0, 0)).save(clear, 'PNG')
    clear.seek(0)
    data_interface.save_file(FileStorage(clear, 'clear.png'), auth_mock)
    _login(client, auth_mock)

    assert client.get('/file_store/thumbnail/bomb.png').status_code == 302
    assert '"event": "file_store.thumbnail_rejected"' in caplog.text
    assert client.get('/file_store/thumbnail/page.eps').status_code == 302
    for name, colour in (('photo.jpg', (0, 128, 0)), ('clear.png', (255, 255, 255))):
        response = client.get(f'/file_store/thumbnail/{name}')
        assert response.status_code == 200
        with Image.open(io.BytesIO(response.data)) as thumbnail:
            assert thumbnail.size == (300, 150)
            assert all(abs(a - b) <= 3 for a, b in zip(thumbnail.getpixel((10, 10)), colour))


@pytest.mark.parametrize('path', [
    'download/missing.txt', 'download/%2e%2e', 'download-folder/missing', 'download-folder/%2e%2e', '?path=../x',
])
def test_missing_and_invalid_paths_are_not_found(client, auth_mock, data_interface, path):
    _login(client, auth_mock)
    assert client.get(f'/file_store/{path}').status_code == 404
