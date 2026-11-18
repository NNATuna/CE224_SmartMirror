"""Public facade, loaded lazily so preflight stays independent of hardware imports."""
__all__ = ['MirrorBackend']

def __getattr__(name):
    if name == 'MirrorBackend':
        from .mirror_server import MirrorBackend
        return MirrorBackend
    raise AttributeError(name)
