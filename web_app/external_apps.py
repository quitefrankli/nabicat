"""External apps: packages from their own repositories, mounted under prefixes (see AGENTS.md).

Access is per app (openspec/specs/external-apps): INfer is public, JHunt is admin-only and
brings its own CSRF protection. Gates are applied once, at import, because Flask refuses
setup calls on a blueprint after its first registration and tests build many apps.
"""

from infer.web import blueprint as infer_blueprint

from web_app.blueprint_registration import require_admin_blueprint
from web_app.config import ConfigManager
from web_app.extensions import csrf

try:
    from jhunt.web import blueprint as jhunt_blueprint
except ImportError:  # not pinned yet (openspec change mount-jhunt, task 2.1); local dev installs it editable
    jhunt_blueprint = None
else:
    require_admin_blueprint(jhunt_blueprint)
    csrf.exempt(jhunt_blueprint)


def register_external_apps(app) -> None:
    config = ConfigManager()
    app.register_blueprint(infer_blueprint, url_prefix=config.infer_url_prefix)
    if jhunt_blueprint is not None:
        # Callables: debug mode is decided after the app is built.
        app.config["JHUNT_DATA_DIR"] = lambda: ConfigManager().jhunt_data_dir
        app.config["JHUNT_DEBUG"] = lambda: ConfigManager().debug_mode
        app.register_blueprint(jhunt_blueprint, url_prefix=config.jhunt_url_prefix)
