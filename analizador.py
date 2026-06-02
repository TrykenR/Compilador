from typing import Dict, List, Tuple

from tipos_token import Token, PALABRAS_CLAVE, LITERALES_BOOLEANOS, LITERALES_NULOS
from reglas import PATRON_MAESTRO

# ── Normalización de nombres de grupo a tipos canónicos ──────────────────────
# OPERADOR_ASIG_SIMPLE y OPERADOR_ASIGNACIÓN ambos → 'OPERADOR_ASIG'
# OPERADOR_INCREMENTO incluye ahora ** y //  → queda como 'OPERADOR_INCR'
_NORMALIZAR = {
    'OPERADOR_ASIGNACIÓN':  'OPERADOR_ASIG',
    'OPERADOR_ASIG_SIMPLE': 'OPERADOR_ASIG',   # = simple
    'OPERADOR_RELACIONAL':  'OPERADOR_REL',
    'OPERADOR_LÓGICO':      'OPERADOR_LOG',
    'OPERADOR_ARITMÉTICO':  'OPERADOR_ARIT',
    'OPERADOR_INCREMENTO':  'OPERADOR_INCR',    # ++, --, **, //
    'OPERADOR_BITWISE':     'OPERADOR_BIT',
    'LITERAL_NUMÉRICO':     'LITERAL_NUM',
}

def _normalizar_tipo(tipo: str) -> str:
    return _NORMALIZAR.get(tipo, tipo)


def _clasificar_identificador(valor: str) -> str:
    """Clasifica un identificador en su tipo semántico correcto."""
    from tipos_token import PALABRAS_CLAVE, LITERALES_BOOLEANOS, LITERALES_NULOS, BUILTINS
    if valor in PALABRAS_CLAVE:
        return 'PALABRA_CLAVE'
    if valor in LITERALES_BOOLEANOS:
        return 'LITERAL_BOOLEANO'
    if valor in LITERALES_NULOS:
        return 'LITERAL_NULO'
    if valor in BUILTINS:
        return 'BUILTIN'
    return 'IDENTIFICADOR'


def _contar_saltos(texto: str) -> int:
    return texto.replace('\r\n', '\n').replace('\r', '\n').count('\n')


def analizar(
    codigo: str,
) -> Tuple[List[Token], Dict[Tuple[str, str], int], List[str]]:
    tokens_unicos: List[Token]                = []
    frecuencias:   Dict[Tuple[str, str], int] = {}
    vistos:        set                         = set()
    errores:       List[str]                   = []

    linea        = 1
    inicio_linea = 0

    for match in PATRON_MAESTRO.finditer(codigo):
        tipo  = match.lastgroup
        valor = match.group()
        col   = match.start() - inicio_linea + 1

        if tipo == 'NUEVA_LÍNEA':
            linea += 1
            inicio_linea = match.end()
            continue
        if tipo == 'SEPARADOR':
            continue
        if tipo in ('COMENTARIO_LINEA', 'COMENTARIO_MULTILINEA'):
            linea += _contar_saltos(valor)
            if '\n' in valor or '\r' in valor:
                ultimo = max(valor.rfind('\n'), valor.rfind('\r'))
                inicio_linea = match.start() + ultimo + 1
            continue

        tipo = _normalizar_tipo(tipo)

        if tipo == 'IDENTIFICADOR':
            tipo = _clasificar_identificador(valor)

        if tipo == 'DESCONOCIDO':
            char_repr = repr(valor) if not valor.isprintable() else f"'{valor}'"
            errores.append(
                f"⚠  Error léxico en línea {linea}, col {col}: "
                f"carácter inesperado {char_repr}"
            )

        clave = (tipo, valor)
        frecuencias[clave] = frecuencias.get(clave, 0) + 1

        if clave not in vistos:
            vistos.add(clave)
            tokens_unicos.append(Token(tipo, valor, linea, col))

    return tokens_unicos, frecuencias, errores


def analizar_completo(codigo: str) -> Tuple[List[Token], List[str]]:
    tokens: List[Token] = []
    errores: List[str]  = []

    linea        = 1
    inicio_linea = 0

    for match in PATRON_MAESTRO.finditer(codigo):
        tipo  = match.lastgroup
        valor = match.group()
        col   = match.start() - inicio_linea + 1

        if tipo == 'NUEVA_LÍNEA':
            linea += 1
            inicio_linea = match.end()
            continue
        if tipo == 'SEPARADOR':
            continue
        if tipo in ('COMENTARIO_LINEA', 'COMENTARIO_MULTILINEA'):
            linea += _contar_saltos(valor)
            if '\n' in valor or '\r' in valor:
                ultimo = max(valor.rfind('\n'), valor.rfind('\r'))
                inicio_linea = match.start() + ultimo + 1
            continue

        tipo = _normalizar_tipo(tipo)

        if tipo == 'IDENTIFICADOR':
            tipo = _clasificar_identificador(valor)

        if tipo == 'DESCONOCIDO':
            char_repr = repr(valor) if not valor.isprintable() else f"'{valor}'"
            errores.append(
                f"⚠  Error léxico en línea {linea}, col {col}: "
                f"carácter inesperado {char_repr}"
            )

        tokens.append(Token(tipo, valor, linea, col))

    return tokens, errores
