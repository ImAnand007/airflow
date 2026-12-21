def permission_word(value: object) -> str:
    """Convert a permission probe into its wire status."""
    if value is True:
        return "granted"
    if value is False:
        return "denied"
    return "unknown"
