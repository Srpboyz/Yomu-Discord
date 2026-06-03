from .core import DiscordRPC


def setup(*args, **kwargs) -> DiscordRPC:
    return DiscordRPC(*args, **kwargs)
