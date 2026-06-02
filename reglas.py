import re

REGLAS = [
    # Comentarios Python: # hasta fin de línea
    ('COMENTARIO_LINEA',      r'#[^\n]*'),

    # Cadenas: triple comilla antes que simple para que """ no se parta en " + "
    ('LITERAL_CADENA',
     r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\''),

    # Números Python (int, float, bin, oct, hex, complex, con _)
    ('LITERAL_NUMÉRICO',
     r'0[bB][01_]+|0[oO][0-7_]+|0[xX][0-9a-fA-F_]+|\d[\d_]*\.\d[\d_]*([eE][+\-]?\d+)?'
     r'|\d[\d_]*[eE][+\-]?\d+|\d[\d_]*[jJ]|\d[\d_]*'),

    # ── ORDEN CRÍTICO DE OPERADORES ──────────────────────────────────────────
    # Los patrones más largos DEBEN ir antes que los más cortos.
    # Si '=' va antes que '==' el regex consume el primer '=' y deja el segundo suelto.

    # Asignaciones compuestas: //= **= <<= >>= &= |= ^= += -= *= /= %= @=
    # Van ANTES que // ** << >> & | ^ + - * / % @ y que = simple
    ('OPERADOR_ASIGNACIÓN',   r'//=|\*\*=|<<=|>>=|&=|\|=|\^=|\+=|-=|\*=|/=|%=|@='),

    # Operadores relacionales: == != <= >= <> < >
    # == y != van ANTES que = para evitar que '==' se parta en '=' + '='
    # <= y >= van ANTES que < y > por la misma razón
    ('OPERADOR_RELACIONAL',   r'==|!=|<=|>=|<>|<|>'),

    # = simple va DESPUÉS de == y !=
    ('OPERADOR_ASIG_SIMPLE',  r'='),

    # ** y // van DESPUÉS de **= y //= (ya consumidos arriba)
    # ++ y -- también aquí
    ('OPERADOR_INCREMENTO',   r'\+\+|--|\*\*|//'),

    # Operadores lógicos (palabras: and or not se reconocen como IDENTIFICADOR
    # y se reclasifican en el analizador, pero los simbólicos van aquí)
    ('OPERADOR_LÓGICO',       r'&&|\|\|'),

    # Bitwise: << >> van ANTES que < > (ya cubiertos arriba en RELACIONAL)
    # & | ^ ~ también; << >> van antes que < >
    ('OPERADOR_BITWISE',      r'<<|>>|[&|^~]'),

    # Aritméticos simples: + - * / % @
    # Van DESPUÉS de ** // += -= etc.
    ('OPERADOR_ARITMÉTICO',   r'[+\-*/%]|@'),

    # Delimitadores (incluye : para bloques Python, -> para type hints)
    ('DELIMITADOR',           r'->|[(){}\[\];,:.]'),

    # Espacios y tabulaciones
    ('SEPARADOR',             r'[ \t]+'),

    # Saltos de línea
    ('NUEVA_LÍNEA',           r'\n|\r\n|\r'),

    # Identificadores (admite Unicode y nombres con _)
    ('IDENTIFICADOR',
     r'[a-zA-Z_áéíóúÁÉÍÓÚñÑüÜ][a-zA-Z0-9_áéíóúÁÉÍÓÚñÑüÜ]*'),

    # Comodín — captura cualquier carácter no reconocido
    ('DESCONOCIDO', r'.'),
]

PATRON_MAESTRO = re.compile(
    '|'.join(f'(?P<{nombre}>{patron})' for nombre, patron in REGLAS),
    re.MULTILINE | re.DOTALL,
)
