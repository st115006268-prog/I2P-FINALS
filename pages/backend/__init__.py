"""Backend access for the Flet pages.

Use ``from pages.backend import client, state``. ``state`` holds mutable
session values, so always read them as ``state.CURRENT_USER_ID`` (never
``from ... import CURRENT_USER_ID``, which would copy a stale value).
"""
from . import state
from . import client
