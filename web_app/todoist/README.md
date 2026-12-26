# Todoist

Hierarchical goal tracking, completion history, summaries, and velocity visualization under `/todoist`.

- Goal mutation routes are grouped in `goals.py`.
- The `/actions/todoist/goals` API and OpenAPI document are implemented in `api.py`.
- Data writes use `DataInterface.edit_goals`.
- The store is encrypted at rest (`DataClass.ENCRYPTED`).
- Images live in `images/<id>.webp` beside the user's `goals.json`, each sealed separately; goals and logs hold only their IDs. Routes write new files with `DataInterface.new_images` around the edit, and `edit_goals` deletes the files of images that nothing references afterwards, so callers just change the ID lists.
- `images.js` handles attaching, thumbnail loading and the viewer; `goal_images.html` holds the matching macros.
- nginx has its own `/todoist` locations that keep request and response bodies out of temp files.
