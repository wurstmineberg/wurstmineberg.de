import functools
import tempfile

import flask # PyPI: Flask
import simplejson # PyPI: simplejson
import wrapt # PyPI: wrapt

import flask_view_tree # https://github.com/fenhl/flask-view-tree
import mcanvil # https://github.com/wurstmineberg/python-anvil

import wurstmineberg_web
import wurstmineberg_web.models
import wurstmineberg_web.util
import wurstmineberg_web.views

class FileExtError(ValueError):
    def __init__(self, ext):
        super().__init__(f'URL must end with .{ext}')
        self.ext = ext

def image_child(node, name, *args, **kwargs): #TODO caching
    def decorator(f):
        @node.child(name + '.png', *args, **kwargs)
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            tmp = tempfile.NamedTemporaryFile(suffix='png')
            f(*args, **kwargs).save(tmp, format='PNG')
            tmp.seek(0)
            return flask.send_file(tmp, mimetype='image/png')

        wrapper.raw = f
        return wrapper

    return decorator

def json_child(node, name, *args, **kwargs):
    def decorator(f):
        @node.child(name + '.json', *args, **kwargs)
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            result = simplejson.dumps(f(*args, **kwargs), sort_keys=True, indent=4)
            return flask.Response(result, mimetype='application/json')

        wrapper.raw = f
        return wrapper

    return decorator

def json_children(node, var_converter=flask_view_tree.identity, *args, **kwargs):
    class JsonStem(wrapt.ObjectProxy):
        @property
        def url_part(self):
            if hasattr(self.__wrapped__, 'url_part'):
                return '{}.json'.format(self.__wrapped__.url_part)
            else:
                return '{}.json'.format(self.__wrapped__)

    def json_var_converter(x):
        if x.endswith('.json'):
            return JsonStem(var_converter(x[:-len('.json')]))
        else:
            raise FileExtError('json')

    def decorator(f):
        @node.children(json_var_converter, *args, **kwargs)
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            result = simplejson.dumps(f(*args, **kwargs), sort_keys=True, indent=4)
            return flask.Response(result, mimetype='application/json')

        @wrapper.catch_init(FileExtError)
        def json_catch_init(exc, value):
            return wurstmineberg_web.util.render_template('api-ext-404', error=exc), 404

        wrapper.raw = f
        return wrapper

    return decorator

def mca_children(node, var_converter=flask_view_tree.identity, *args, **kwargs):
    class McaStem(wrapt.ObjectProxy):
        @property
        def url_part(self):
            if hasattr(self.__wrapped__, 'url_part'):
                return f'{self.__wrapped__.url_part}.mca'
            else:
                return f'{self.__wrapped__}.mca'

    def mca_var_converter(x):
        if x.endswith('.mca'):
            return McaStem(var_converter(x[:-len('.mca')]))
        else:
            raise FileExtError('mca')

    def decorator(f):
        @node.children(mca_var_converter, *args, **kwargs)
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            return flask.send_file(f(*args, **kwargs), as_attachment=True) #TODO MIME type?

        @wrapper.catch_init(FileExtError)
        def mca_catch_init(exc, value):
            return wurstmineberg_web.util.render_template('api-ext-404', error=exc), 404

        return wrapper

    return decorator

def nbt_to_dict(nbt_file):
    """Generates a JSON-serializable value from an nbt.nbt.NBTFile object."""
    dict = {}
    is_collection = False
    is_dict = False
    collection = []
    for tag in nbt_file.tags:
        if hasattr(tag, 'tags'):
            if tag.name is None or tag.name == '':
                collection.append(nbt_to_dict(tag))
                is_collection = True
            else:
                dict[tag.name] = nbt_to_dict(tag)
                is_dict = True
        else:
            value = tag.value
            if isinstance(value, bytearray):
                value = list(value)
            if tag.name is None or tag.name == '':
                collection.append(value)
                is_collection = True
            else:
                dict[tag.name] = value
                is_dict = True
    if is_collection and is_dict:
        dict['collection'] = collection
    if is_dict:
        return dict
    else:
        return collection

@wurstmineberg_web.views.index.child('api', 'API')
def api_index():
    raise NotImplementedError('This endpoint is implemented in Rust')

@api_index.child('v3', 'version 3')
def api_v3_index():
    raise NotImplementedError('This endpoint is implemented in Rust')

@api_v3_index.child('server')
def api_server_index():
    pass

@api_v3_index.child('world')
def api_worlds_index():
    pass

@api_worlds_index.children(wurstmineberg_web.models.World)
def api_world_index(world):
    pass

@api_world_index.child('dim')
def api_world_dimensions(world):
    pass

@api_world_dimensions.children(wurstmineberg_web.models.Dimension.from_url_part, iterable=wurstmineberg_web.models.Dimension)
def api_world_dimension_index(world, dimension):
    pass

@api_world_dimension_index.child('chunk-column')
def api_chunk_columns_index(world, dimension):
    pass

@api_chunk_columns_index.children(int)
def api_chunk_columns_x(world, dimension, x):
    pass

@json_children(api_chunk_columns_x, int) #TODO allow .dat for raw NBT
def api_chunk_column(world, dimension, x, z):
    region = mcanvil.Region(world.region_path(dimension) / f'r.{x // 32}.{z // 32}.mca')
    return nbt_to_dict(region.chunk_column(x, z).data)

@api_world_dimension_index.child('region')
def api_regions_index(world, dimension):
    pass

@api_regions_index.children(int)
def api_regions_x(world, dimension, x):
    pass

@mca_children(api_regions_x, int)
def api_region(world, dimension, x, z):
    return world.region_path(dimension) / f'r.{x}.{z}.mca'

@api_world_index.child('player')
def api_world_players_index(world):
    pass

@api_world_players_index.children(wurstmineberg_web.models.Person.from_snowflake_or_wmbid)
def api_world_player(world, player):
    pass

@json_child(api_world_player, 'stats')
def api_player_stats(world, player):
    """Returns the player's stats formatted as JSON with stats grouped into objects by category"""
    with (world.world_path / 'stats' / f'{player.minecraft_uuid}.json').open() as stats_file:
        stats = simplejson.load(stats_file, use_decimal=True)
    result = {}
    for stat_name, value in stats.items():
        parent = result
        key_path = stat_name.split('.')
        for key in key_path[:-1]:
            if key not in parent:
                parent[key] = {}
            elif not isinstance(parent[key], dict):
                parent[key] = {'summary': parent[key]}
            parent = parent[key]
        if key_path[-1] in parent:
            parent[key_path[-1]]['summary'] = value
        else:
            parent[key_path[-1]] = value
    return result
