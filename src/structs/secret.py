"""Secret text that stays masked in logs."""


class SecretStr:
    """Wrap text so callers must explicitly unwrap it."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def __str__(self) -> str:
        """Mask nonempty values without revealing their length."""
        return "**********" if self._value else ""

    def __repr__(self) -> str:
        """Keep container representations masked too."""
        return f"SecretStr({str(self)!r})"

    def __eq__(self, other: object) -> bool:
        """Preserve value comparisons for wrapped credentials."""
        if not isinstance(other, SecretStr):
            return NotImplemented
        return self._value == other._value

    def __hash__(self) -> int:
        """Hash the wrapped value consistently with equality."""
        return hash(self._value)

    def get_secret_value(self) -> str:
        """Return the original text for an explicit consumer."""
        return self._value
