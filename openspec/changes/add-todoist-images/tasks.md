# Tasks

## 1. Keep Todoist bodies out of temporary files

- [x] 1.1 Keep multipart files in memory for requests under the default body cap in `web_app/app.py`; verified by a test that posts a file over 500 KB to such a route and asserts it never reaches a disk-backed stream, and that raised-cap routes still spool
- [x] 1.2 Add the Todoist page and image locations to `nabicat.conf`; verified by tests in `tests/unit/test_deployment.py` for the buffer, temp-file and rate-limit directives, and by `nginx -t` on the file

## 2. Shared image normaliser

- [x] 2.1 Move the normaliser to `web_app/image_processing.py`, taking a path or stream with the pixel limit and formats as parameters, and switch Loft to it; verified by the existing Loft image tests passing

## 3. Storage

- [x] 3.1 Add `images` to `Goal` and `GoalLog`, the limits to `TodoistConfig`, and sealed image save and read methods to Todoist's `DataInterface`; verified by a test that the file on disk is sealed, reads back, and fails when swapped with another
- [x] 3.2 Delete unreferenced image files after a successful `edit_goals`; verified by tests for removing an image, deleting an entry, and deleting a goal with and without its subgoals, and that a failed edit deletes nothing
- [x] 3.3 Verify by test that a backup contains the sealed images and that deleting an account removes them

## 4. Routes

- [x] 4.1 Accept `images` and `remove_images` on the create, edit, log and log-edit routes, with limits, clean-up on failure and log events; verified by end-to-end route tests for text with image, image only, emptied entry, disguised file, one bad image among several, each limit, and metadata stripped from a photo
- [x] 4.2 Add the image route; verified by tests for the owner, another user (404), a logged-out visitor, a malformed ID, the cache headers and a locked server (503)
- [x] 4.3 Verify by test that the ChatGPT action's responses and OpenAPI document are unchanged

## 5. Interface

- [x] 5.1 Add the image field with paste, file choice and removable previews to the goal, subgoal, progress and edit forms; verified by UI tests for pasting an image, pasting text with an image, and removing a preview before submitting
- [x] 5.2 Show server and browser rejections in place, keeping the form; verified by a UI test that a rejected submission keeps its text and previews
- [x] 5.3 Show stored thumbnails on the Goals and Completed pages with the full-size viewer; verified by a UI test that opens and closes an image by keyboard, and that images in collapsed goals are not requested
- [x] 5.4 Check the pages at 375px and desktop widths in Chromium, Firefox and WebKit; verified by screenshots and the platform-support spec's touch-target and overflow rules
- [x] 5.5 Update `web_app/todoist/README.md` with where images are stored and how edits delete them; verified by review against the code

## 6. Integration

- [x] 6.1 Run the unit, integration and UI suites without ffmpeg tests, and `openspec validate add-todoist-images`; verified by all passing
