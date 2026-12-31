"""Helper for adapting validator results to NiceGUI's input validation API."""


# This adapter accepts the validators' intentional True-or-error-string result.
def to_nicegui_validation(result: bool | str) -> str | None:  # ruff: ignore[boolean-annotated-positional-parameter]
    """Convert a validator response into format required by NiceGUI inputs.

    Args:
        result: True if validation succeeds, or error message if invalid.

    Returns:
        None if validation succeeds, or the error string if validation fails.
    """
    return None if result is True else str(result)
