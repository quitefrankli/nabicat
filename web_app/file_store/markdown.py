from markdown_it import MarkdownIt
from mdit_py_plugins.tasklists import tasklists_plugin

# GitHub-style Markdown. Raw HTML is escaped and script links are refused, so
# the output is safe to insert into a page.
_renderer = MarkdownIt('gfm-like', {'html': False}).use(tasklists_plugin)


def render_markdown(text: str) -> str:
    return _renderer.render(text)
