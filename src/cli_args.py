"""Shared CLI argument templates and override parsing."""

from __future__ import annotations

import shlex
from typing import Final

from loguru import logger

POSITIONAL_ARG: Final[str] = "__POSITIONAL__"

LIST_PATCHES_KEYS: Final[set[str]] = {
    "CMD",
    "DESCRIPTIONS",
    "FILTER_PACKAGE_NAME",
    "INDEX",
    "OPTIONS",
    "PACKAGES",
    "PATCHES",
    "PATCHES_POST",
    "UNIVERSAL",
    "VERSIONS",
}

PATCH_KEYS: Final[set[str]] = {
    "APK",
    "CMD",
    "CONTINUE_ON_ERROR",
    "DISABLED",
    "DISABLED_INDEX",
    "ENABLED",
    "ENABLED_INDEX",
    "EXCLUSIVE",
    "EXTRA_FLAGS",
    "FORCE",
    "KEYSTORE",
    "KEYSTORE_OLD",
    "OPTIONS",
    "OUTPUT",
    "PATCHES",
    "PATCHES_POST",
    "PURGE",
    "RIP_LIB",
    "STRIPLIBS",
    "TEMPORARY_FILES_PATH",
    "BYTECODE_MODE",
}


def is_arg_enabled(arg_template: list[str]) -> bool:
    """Check if the arg template can be used/enabled by the cli."""
    return any(t.strip() for t in arg_template)


def parse_arg_overrides(raw_overrides: str | None, allowed_keys: set[str]) -> dict[str, list[str]]:
    """Parse `KEY=value` override strings into a normalized dictionary."""
    # Empty values intentionally mean "no overrides", so we return quickly.
    if not raw_overrides:
        return {}

    parsed_overrides: dict[str, list[str]] = {}

    # We use shell tokenization so quoted values survive intact when users pass complex flags.
    for token in shlex.split(raw_overrides):
        # We skip malformed tokens to keep startup robust with partially wrong user input.
        if "=" not in token:
            logger.warning(f"Ignoring malformed CLI override token `{token}` (expected KEY=value).")
            continue

        key, value = token.split("=", maxsplit=1)
        normalized_key = key.strip().upper()

        # We ignore unsupported keys so users can pass experimental values without crashing builds.
        if normalized_key not in allowed_keys:
            logger.warning(f"Ignoring unsupported CLI override key `{normalized_key}`.")
            continue

        # We split the value to keep multiple flags/args for a key
        # Example: `EXTRA_FLAGS='--continue-on-error --unsigned'`
        parsed_overrides[normalized_key] = shlex.split(value.strip())

    return parsed_overrides


def _format_template_arg(template: str, value: str | None = None) -> list[str]:
    """Helper to evaluate template formatting with value."""
    if not value:
        return [template]

    # Consume value when POSITIONAL
    if template == POSITIONAL_ARG:
        return [value]

    # Consume value when PLACEHOLDER
    if "{value}" in template:
        return [template.format(value=value)]

    # Consume value when template -> '--flag='
    if template.endswith("="):
        return [f"{template}{value}"]

    # Default behavior
    return [template, value]


def build_template_with_values(args: list[str], templates: list[str], values: list[str]) -> None:
    """Extend the args with each template and use value if required.

    Value is consumed for every template that is either `POSITIONAL_ARG` or
    contains the PLACEHOLDER (--flag={value}) or
    ends with '=' (--flag=).

    If the values still remain, after extending the args with the templates,
    the last template is used for the rest of the values.
    """
    current_value_index = 0
    max_value_index = len(values) - 1 if values else -1
    missing_value_msg = f"Missing value required for the positional arg from list of args: {templates}"

    # Iterate till 2nd last template
    for template in templates[:-1]:
        if template == POSITIONAL_ARG or "{value}" in template or template.endswith("="):
            if current_value_index <= max_value_index:
                args.extend(_format_template_arg(template, values[current_value_index]))
            else:
                logger.warning(missing_value_msg)
            current_value_index += 1
        else:
            args.append(template)

    last_template = templates[-1]
    if current_value_index > max_value_index:
        args.append(last_template)
        return

    # Consume rest of the values with the last template
    while current_value_index <= max_value_index:
        args.extend(_format_template_arg(last_template, values[current_value_index]))
        current_value_index += 1


def append_cli_argument(args: list[str], arg_templates: list[str], values: list[str] | None = None) -> None:
    """Append CLI argument from a list of arg templates and an optional list of dynamic values."""
    # We strip whitespace so values from env files with extra spaces behave predictably.
    normalized_templates = [t.strip() for t in arg_templates if t.strip()]

    # Handle completely empty templates - disabled keys must not leak values as positional arguments.
    if not normalized_templates:
        return

    # Handle completely empty values
    if not values:
        if normalized_templates:
            args.extend(normalized_templates)
        return

    build_template_with_values(args, normalized_templates, values)
