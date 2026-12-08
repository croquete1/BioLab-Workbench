"""Normalização restrita de valores escalares ASCII do sysfs."""
import re


def scalar_token(text):
    """Aceita um token, espaços horizontais e uma terminação LF/CRLF opcional."""
    # Não usar strip(): remove controlos e pode ocultar registos adicionais.
    match = re.fullmatch(r'[ \t]*([\x21-\x7e]+)[ \t]*(?:\r?\n)?', text)
    if not match:
        raise ValueError('valor escalar sysfs inválido')
    return match[1]
