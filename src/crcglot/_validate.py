"""Boundary checks shared by the public entry points (private).

Each one turns a failure the caller cannot act on -- ``unknown encoding:
utf-99``, ``byteorder must be either 'little' or 'big'`` (for a parameter that
is never called "byteorder"), a ``KeyError`` from a format template -- into a
message that names the parameter, echoes the value and says what is valid
(Fable 2026-12-10, text Finding 11).
"""

from __future__ import annotations

import codecs


def _one_of(allowed: tuple[str, ...]) -> str:
    quoted = [repr(a) for a in allowed]
    if len(quoted) == 1:
        return quoted[0]
    return ", ".join(quoted[:-1]) + " or " + quoted[-1]


def check_choice(param: str, value: object, allowed: tuple[str, ...]) -> None:
    """Refuse a value outside a small fixed set, naming the parameter.

    Examples:
        >>> check_choice("endianness", "middle", ("big", "little"))
        Traceback (most recent call last):
            ...
        ValueError: endianness must be 'big' or 'little'; got 'middle'
    """
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{param} must be {_one_of(allowed)}; got {value!r}")


def check_encoding(encoding: object) -> None:
    """Refuse a text encoding Python does not know.

    Examples:
        >>> check_encoding("utf-99")
        Traceback (most recent call last):
            ...
        ValueError: unknown text encoding 'utf-99'; use a Python codec name such as 'utf-8', 'latin-1' or 'ascii'
    """
    if isinstance(encoding, str):
        try:
            codecs.lookup(encoding)
        except LookupError:
            pass
        else:
            return
    raise ValueError(
        f"unknown text encoding {encoding!r}; use a Python codec name such "
        "as 'utf-8', 'latin-1' or 'ascii'"
    )


def text_to_bytes(text: str, encoding: str) -> bytes:
    """Encode ``text``, naming the character an encoding cannot hold.

    Examples:
        >>> text_to_bytes("é", "ascii")
        Traceback (most recent call last):
            ...
        ValueError: text cannot be encoded as 'ascii': 'é' at position 0 has no 'ascii' form; use an encoding that has it, such as 'utf-8'
    """
    check_encoding(encoding)
    try:
        return text.encode(encoding)
    except UnicodeEncodeError as e:
        bad = e.object[e.start : e.end]
        raise ValueError(
            f"text cannot be encoded as {encoding!r}: {bad!r} at position "
            f"{e.start} has no {encoding!r} form; use an encoding that has it, "
            "such as 'utf-8'"
        ) from None
