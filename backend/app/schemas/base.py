"""Base for models the frontend's types are generated from."""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, WithJsonSchema


class ApiModel(BaseModel):
    """A response or socket message.

    A docstring under a field becomes its comment in the generated TypeScript.
    A field with a default is always sent, so the types don't call it optional.
    """

    model_config = ConfigDict(
        use_attribute_docstrings=True,
        json_schema_serialization_defaults_required=True,
    )


def stored(*values: str) -> Any:
    """A string out of the database, typed as the values the app writes today.

    Unlike a `Literal`, another value (an old row's) passes instead of failing
    the whole response.
    """
    return Annotated[str, WithJsonSchema({"type": "string", "enum": list(values)})]
