import pathlib

import flask # PyPI: Flask
import markupsafe # PyPI: MarkupSafe
import simplejson # PyPI: simplejson

BASE_PATH = pathlib.Path('/opt/wurstmineberg')
CONFIG_PATH = BASE_PATH / 'config.json'

def load_json(path):
    with path.open() as f:
        return simplejson.load(f, use_decimal=True)

def render_template(template_name=None, **kwargs):
    if template_name is None:
        template_path = '{}.html.j2'.format(flask.request.endpoint.replace('.', '/'))
    else:
        template_path = '{}.html.j2'.format(template_name.replace('.', '/'))
    return markupsafe.Markup(flask.render_template(template_path, **kwargs))
