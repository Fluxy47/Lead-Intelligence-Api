"""Column type for pgvector."""

from sqlalchemy import cast
from sqlalchemy.types import UserDefinedType


class Vector(UserDefinedType):
    """A fixed-length list of numbers, stored as a pgvector value."""

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kwargs) -> str:
        """Return the SQL type."""
        return f"vector({self.dimensions})"

    def bind_expression(self, bindvalue):
        """Cast the text form to a vector."""
        return cast(bindvalue, self)

    def bind_processor(self, dialect):
        """Send a list as text, for example [0.1,0.2]."""
        return lambda value: None if value is None else str(list(value))
