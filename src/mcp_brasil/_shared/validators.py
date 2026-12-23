"""Validators for Brazilian documents: CPF, CNPJ, CEP."""

from __future__ import annotations

import re

_DIGITS_RE = re.compile(r"\D")


def _only_digits(value: str) -> str:
    """Strip all non-digit characters."""
    return _DIGITS_RE.sub("", value)


# ---------------------------------------------------------------------------
# CPF
# ---------------------------------------------------------------------------


def validate_cpf(cpf: str) -> bool:
    """Validate a CPF using the check-digit algorithm.

    Args:
        cpf: CPF string (with or without formatting).

    Returns:
        True if valid, False otherwise.
    """
    digits = _only_digits(cpf)
    if len(digits) != 11:
        return False
    # Reject known invalid sequences (all same digit)
    if digits == digits[0] * 11:
        return False

    # First check digit
    total = sum(int(digits[i]) * (10 - i) for i in range(9))
    remainder = total % 11
    d1 = 0 if remainder < 2 else 11 - remainder
    if int(digits[9]) != d1:
        return False

    # Second check digit
    total = sum(int(digits[i]) * (11 - i) for i in range(10))
    remainder = total % 11
    d2 = 0 if remainder < 2 else 11 - remainder
    return int(digits[10]) == d2


def format_cpf(cpf: str) -> str:
    """Format a CPF string as XXX.XXX.XXX-XX.

    Args:
        cpf: CPF digits (with or without formatting).

    Returns:
        Formatted CPF string.

    Raises:
        ValueError: If CPF does not have exactly 11 digits.
    """
    digits = _only_digits(cpf)
    if len(digits) != 11:
        raise ValueError(f"CPF must have 11 digits, got {len(digits)}")
    return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"


# ---------------------------------------------------------------------------
# CNPJ
# ---------------------------------------------------------------------------

_CNPJ_WEIGHTS_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
_CNPJ_WEIGHTS_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
_CNPJ_RE = re.compile(r"[0-9A-Z]{12}[0-9]{2}")


def normalize_cnpj(cnpj: str) -> str:
    """Strip punctuation and uppercase, keeping the letters of an alphanumeric CNPJ."""
    return re.sub(r"[^0-9A-Z]", "", cnpj.upper())


def validate_cnpj(cnpj: str) -> bool:
    """Validate a numeric or alphanumeric CNPJ using the check-digit algorithm.

    Args:
        cnpj: CNPJ string (with or without formatting).

    Returns:
        True if valid, False otherwise.
    """
    digits = normalize_cnpj(cnpj)
    if not _CNPJ_RE.fullmatch(digits):
        return False
    if digits == digits[0] * 14:
        return False

    # Receita Federal: each character is worth its ASCII code minus 48 ("0" = 0, "A" = 17)
    values = [ord(char) - 48 for char in digits]

    # First check digit
    total = sum(values[i] * _CNPJ_WEIGHTS_1[i] for i in range(12))
    remainder = total % 11
    d1 = 0 if remainder < 2 else 11 - remainder
    if values[12] != d1:
        return False

    # Second check digit
    total = sum(values[i] * _CNPJ_WEIGHTS_2[i] for i in range(13))
    remainder = total % 11
    d2 = 0 if remainder < 2 else 11 - remainder
    return values[13] == d2


def format_cnpj(cnpj: str) -> str:
    """Format a CNPJ string as XX.XXX.XXX/XXXX-XX.

    Args:
        cnpj: CNPJ characters (with or without formatting).

    Returns:
        Formatted CNPJ string.

    Raises:
        ValueError: If CNPJ does not have exactly 14 digits.
    """
    digits = normalize_cnpj(cnpj)
    if len(digits) != 14:
        raise ValueError(f"CNPJ must have 14 digits, got {len(digits)}")
    return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"


# ---------------------------------------------------------------------------
# CEP
# ---------------------------------------------------------------------------


def validate_cep(cep: str) -> bool:
    """Validate a CEP (format only — 8 digits, not all zeros).

    Args:
        cep: CEP string (with or without formatting).

    Returns:
        True if valid format, False otherwise.
    """
    digits = _only_digits(cep)
    if len(digits) != 8:
        return False
    return digits != "00000000"


def format_cep(cep: str) -> str:
    """Format a CEP string as XXXXX-XXX.

    Args:
        cep: CEP digits (with or without formatting).

    Returns:
        Formatted CEP string.

    Raises:
        ValueError: If CEP does not have exactly 8 digits.
    """
    digits = _only_digits(cep)
    if len(digits) != 8:
        raise ValueError(f"CEP must have 8 digits, got {len(digits)}")
    return f"{digits[:5]}-{digits[5:]}"
