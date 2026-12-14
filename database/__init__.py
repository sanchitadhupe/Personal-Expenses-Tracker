"""
database/__init__.py
Exposes the db_manager so other modules can do: from database import get_db
"""
from .db_manager import get_db, init_db
