"""Pydantic response models for API endpoints.

This module defines data serialization schemas returned by the API routes.
"""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _path_to_str(value: str | Path) -> str:
    """Convert a path-like response value to a string.

    Args:
        value: The path or sting to convert.

    Returns:
        The value as a string.
    """
    return str(value)


_FilePathString = Annotated[str, BeforeValidator(_path_to_str)]


class ConfigMatchResponse(BaseModel):
    """Pydantic model representing a configuration match.

    This is used to serialize the ConfigMatch dataclass into a JSON-friendly
    format for the API response.
    """

    model_config = ConfigDict(from_attributes=True)

    file_path: _FilePathString = Field(
        ...,
        description="The path to the file where the match was found.",
    )
    line_number: int = Field(
        ...,
        description="The line number in the file where the match occurred.",
    )
    matched_text: str = Field(
        ..., description="The specific text that matched the search criteria."
    )
