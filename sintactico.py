"""
sintactico.py — Parser por descenso recursivo para Python.

Diferencias clave respecto a la versión C/Java anterior:
  • Los bloques se delimitan por INDENTACIÓN, no por llaves {}.
    El lexer no emite tokens INDENT/DEDENT, por lo que los detectamos
    comparando el número de línea + columna col=1 del primer token de
    cada línea (heurística estable para el conjunto de ejemplos reales).
  • Los parámetros de función son identificadores separados por coma,
    con soporte para *args, **kwargs y valores por defecto.
  • El punto y coma es OPCIONAL (se consume si aparece).
  • Se soportan: import, from-import, class, try/except/finally,
    with, pass, assert, raise, del, global, nonlocal, yield,
    decoradores (@), comprensiones, lambdas, f-strings (como cadenas),
    asignación múltiple (a = b = 5), desempaquetado (a, b = ...).
"""

from typing import List, Optional, Tuple

from tipos_token import Token, TIPOS_PRIMITIVOS


# ══════════════════════════════════════════════════════════════════════════════
#  NODO DEL AST
# ══════════════════════════════════════════════════════════════════════════════

class Nodo:
    """Nodo del Árbol de Sintaxis Abstracta."""

    def __init__(self, etiqueta: str, hijos: list = None, linea: int = 0):
        self.etiqueta = etiqueta
        self.hijos    = hijos if hijos is not None else []
        self.linea    = linea

    def __repr__(self) -> str:
        return f"Nodo({self.etiqueta!r}, hijos={len(self.hijos)})"

    def __str__(self) -> str:
        return self._str_indent(0)

    def _str_indent(self, nivel: int) -> str:
        indent    = "  " * nivel
        resultado = f"{indent}{self.etiqueta}"
        for hijo in self.hijos:
            resultado += "\n" + hijo._str_indent(nivel + 1)
        return resultado


# ══════════════════════════════════════════════════════════════════════════════
#  PARSER
# ══════════════════════════════════════════════════════════════════════════════

# Palabras que abren un nuevo bloque (siguiente línea más indentada)
_ABRE_BLOQUE = {
    'if', 'elif', 'else', 'while', 'for', 'def', 'class',
    'try', 'except', 'finally', 'with', 'async',
}

# Tokens que sincronizan en recuperación de pánico
_SYNC_TOKENS = {
    'if', 'while', 'for', 'return', 'def', 'class',
    'import', 'from', 'try', 'with', 'else', 'elif',
    'except', 'finally', 'pass', 'break', 'continue',
}


class Parser:
    """Analizador sintáctico por descenso recursivo predictivo para Python."""

    def __init__(self, tokens: List[Token]):
        self.tokens  = tokens
        self.pos     = 0
        self.errores: List[str] = []
        # Pila de niveles de indentación (columna del primer token de cada bloque)
        self._indent_stack: List[int] = [1]

    # ══════════════════════════════════════════════════════════════════════════
    #  UTILIDADES BÁSICAS
    # ══════════════════════════════════════════════════════════════════════════

    def peek(self, offset: int = 0) -> Optional[Token]:
        idx = self.pos + offset
        return self.tokens[idx] if idx < len(self.tokens) else None

    def consume(self) -> Optional[Token]:
        tok = self.peek()
        if tok:
            self.pos += 1
        return tok

    def hay_mas(self) -> bool:
        return self.pos < len(self.tokens)

    def esperar(self, tipo: str, valor: str = None) -> Optional[Token]:
        tok = self.peek()
        if tok and tok.tipo == tipo and (valor is None or tok.valor == valor):
            return self.consume()
        ubicacion  = f"línea {tok.linea}, col {tok.columna}" if tok else "fin de archivo"
        esperado   = f"'{valor}'" if valor else tipo
        encontrado = f"'{tok.valor}' ({tok.tipo})" if tok else "EOF"
        self.errores.append(
            f"Error sintáctico en {ubicacion}: "
            f"se esperaba {esperado}, se encontró {encontrado}"
        )
        return None

    def coincidir(self, tipo: str, valor: str = None) -> bool:
        tok = self.peek()
        if tok and tok.tipo == tipo and (valor is None or tok.valor == valor):
            self.consume()
            return True
        return False

    def val_es(self, *valores) -> bool:
        tok = self.peek()
        return tok is not None and tok.valor in valores

    def tipo_es(self, *tipos) -> bool:
        tok = self.peek()
        return tok is not None and tok.tipo in tipos

    def _kw(self, palabra: str) -> bool:
        """True si el token actual es la palabra clave indicada."""
        tok = self.peek()
        return tok is not None and tok.tipo == 'PALABRA_CLAVE' and tok.valor == palabra

    def _sincronizar(self):
        while self.hay_mas():
            tok = self.peek()
            if tok.valor in _SYNC_TOKENS and tok.tipo == 'PALABRA_CLAVE':
                break
            if tok.columna == 1:
                break
            self.consume()

    # ══════════════════════════════════════════════════════════════════════════
    #  GESTIÓN DE INDENTACIÓN
    # ══════════════════════════════════════════════════════════════════════════

    def _col_actual(self) -> int:
        """Columna del token actual (1-based)."""
        tok = self.peek()
        return tok.columna if tok else 0

    def _linea_actual(self) -> int:
        tok = self.peek()
        return tok.linea if tok else 0

    def _indent_actual(self) -> int:
        return self._indent_stack[-1]

    def _en_mismo_bloque(self) -> bool:
        """
        True si el token actual pertenece al bloque actual.
        Un token pertenece al bloque si su columna es MAYOR que el nivel
        padre (es decir, está más indentado que quien abrió el bloque).
        """
        tok = self.peek()
        if tok is None:
            return False
        return tok.columna > self._indent_stack[-2] if len(self._indent_stack) >= 2 else True

    # ══════════════════════════════════════════════════════════════════════════
    #  BLOQUES BASADOS EN INDENTACIÓN
    # ══════════════════════════════════════════════════════════════════════════

    def bloque_indentado(self, col_padre: int) -> Nodo:
        """
        Parsea un bloque indentado de Python.
        col_padre: columna del encabezado que abrió el bloque (if, def, etc.)
        El bloque termina cuando encontramos un token con columna <= col_padre
        o se acaban los tokens.
        """
        # Detectar columna del bloque mirando el primer token disponible
        primer = self.peek()
        if primer is None:
            return Nodo('bloque', [], 0)

        col_bloque = primer.columna
        if col_bloque <= col_padre:
            # Bloque vacío (pass implícito o error)
            self.errores.append(
                f"Error sintáctico en línea {primer.linea}: "
                f"se esperaba un bloque indentado (col > {col_padre})"
            )
            return Nodo('bloque', [], primer.linea)

        self._indent_stack.append(col_bloque)
        hijos = []
        linea_nodo = primer.linea

        while self.hay_mas():
            tok = self.peek()
            if tok is None:
                break
            # Si la columna retrocede al nivel del padre o menos → fin del bloque
            if tok.columna <= col_padre:
                break
            # Si hay un token en columna distinta al bloque (error de indentación)
            if tok.columna < col_bloque:
                self.errores.append(
                    f"Error de indentación en línea {tok.linea}, col {tok.columna}: "
                    f"se esperaba col {col_bloque} o fin de bloque (col ≤ {col_padre})"
                )
                break

            pos_antes = self.pos
            s = self.sentencia()
            if s:
                hijos.append(s)
            if self.pos == pos_antes and self.hay_mas():
                tok_stuck = self.peek()
                if tok_stuck.columna <= col_padre:
                    break
                self.errores.append(
                    f"Error sintáctico en línea {tok_stuck.linea}: "
                    f"token inesperado '{tok_stuck.valor}' ({tok_stuck.tipo})"
                )
                self.consume()

        self._indent_stack.pop()
        return Nodo('bloque', hijos, linea_nodo)

    # ══════════════════════════════════════════════════════════════════════════
    #  EXPRESIONES
    # ══════════════════════════════════════════════════════════════════════════

    def expr(self) -> Nodo:
        """
        Nivel superior de expresión.
        Maneja: lambda, expresión condicional (ternario pythónico),
        operadores lógicos, relacionales, aritméticos, unarios, postfijos.
        """
        # Lambda
        if self._kw('lambda'):
            return self._lambda()

        izq = self._expr_ternario()

        # Asignación aumentada o simple dentro de expresión (a = b = 5)
        tok = self.peek()
        if tok and tok.tipo == 'OPERADOR_ASIG' and tok.valor == '=':
            op  = self.consume()
            der = self.expr()
            return Nodo(f"asig {op.valor}", [izq, der], op.linea)

        return izq

    def _expr_ternario(self) -> Nodo:
        """x if cond else y  (ternario pythónico)."""
        izq = self._or_booleano()
        # El 'if' del ternario DEBE estar en la misma línea que la expresión izquierda.
        # Si está en una línea distinta, es el 'if' de un bloque nuevo, no un ternario.
        tok_if = self.peek()
        if self._kw('if') and tok_if and tok_if.linea == izq.linea:
            self.consume()
            cond = self._or_booleano()
            if self._kw('else'):
                self.consume()
                sino = self._expr_ternario()
                return Nodo('ternario', [izq, cond, sino], izq.linea)
            else:
                self.errores.append(
                    f"Error sintáctico en línea {self._linea_actual()}: "
                    f"ternario 'x if cond else y' sin 'else'"
                )
        return izq

    def _or_booleano(self) -> Nodo:
        izq = self._and_booleano()
        while self._kw('or') or self.val_es('||'):
            op  = self.consume()
            der = self._and_booleano()
            izq = Nodo('or', [izq, der], op.linea)
        return izq

    def _and_booleano(self) -> Nodo:
        izq = self._not_booleano()
        while self._kw('and') or self.val_es('&&'):
            op  = self.consume()
            der = self._not_booleano()
            izq = Nodo('and', [izq, der], op.linea)
        return izq

    def _not_booleano(self) -> Nodo:
        if self._kw('not') or self.val_es('!'):
            op = self.consume()
            return Nodo('unario not', [self._not_booleano()], op.linea)
        return self._comparacion()

    def _comparacion(self) -> Nodo:
        izq = self._bitwise_o()
        # Encadenamiento de comparaciones: a < b < c
        while True:
            tok = self.peek()
            if tok is None:
                break
            # Operadores relacionales
            if tok.tipo == 'OPERADOR_REL':
                op  = self.consume()
                der = self._bitwise_o()
                izq = Nodo(op.valor, [izq, der], op.linea)
            # is / is not
            elif tok.tipo == 'PALABRA_CLAVE' and tok.valor == 'is':
                self.consume()
                if self._kw('not'):
                    self.consume()
                    der = self._bitwise_o()
                    izq = Nodo('is not', [izq, der], tok.linea)
                else:
                    der = self._bitwise_o()
                    izq = Nodo('is', [izq, der], tok.linea)
            # in / not in
            elif tok.tipo == 'PALABRA_CLAVE' and tok.valor == 'in':
                self.consume()
                der = self._bitwise_o()
                izq = Nodo('in', [izq, der], tok.linea)
            elif tok.tipo == 'PALABRA_CLAVE' and tok.valor == 'not':
                nxt = self.peek(1)
                if nxt and nxt.tipo == 'PALABRA_CLAVE' and nxt.valor == 'in':
                    self.consume(); self.consume()
                    der = self._bitwise_o()
                    izq = Nodo('not in', [izq, der], tok.linea)
                else:
                    break
            else:
                break
        return izq

    def _bitwise_o(self) -> Nodo:
        izq = self._bitwise_xor()
        while self.val_es('|') and not self.val_es('||'):
            op  = self.consume()
            der = self._bitwise_xor()
            izq = Nodo('|', [izq, der], op.linea)
        return izq

    def _bitwise_xor(self) -> Nodo:
        izq = self._bitwise_y()
        while self.val_es('^'):
            op  = self.consume()
            der = self._bitwise_y()
            izq = Nodo('^', [izq, der], op.linea)
        return izq

    def _bitwise_y(self) -> Nodo:
        izq = self._desplazamiento()
        while self.val_es('&') and not self.val_es('&&'):
            op  = self.consume()
            der = self._desplazamiento()
            izq = Nodo('&', [izq, der], op.linea)
        return izq

    def _desplazamiento(self) -> Nodo:
        izq = self.suma()
        while self.val_es('<<', '>>'):
            op  = self.consume()
            der = self.suma()
            izq = Nodo(op.valor, [izq, der], op.linea)
        return izq

    def suma(self) -> Nodo:
        izq = self.termino()
        while self.val_es('+', '-'):
            op  = self.consume()
            der = self.termino()
            izq = Nodo(op.valor, [izq, der], op.linea)
        return izq

    def termino(self) -> Nodo:
        izq = self.unario()
        while self.val_es('*', '/', '%', '@') or self.val_es('//', '**'):
            op  = self.consume()
            der = self.unario()
            izq = Nodo(op.valor, [izq, der], op.linea)
        return izq

    def unario(self) -> Nodo:
        tok = self.peek()
        if tok is None:
            return Nodo('ε')
        if tok.valor in ('!', '~'):
            self.consume()
            return Nodo(f'unario {tok.valor}', [self.unario()], tok.linea)
        if tok.valor == '-' and not self.val_es('--'):
            self.consume()
            return Nodo('neg', [self.unario()], tok.linea)
        if tok.valor == '+' and not self.val_es('++'):
            self.consume()
            return Nodo('unario +', [self.unario()], tok.linea)
        if tok.tipo == 'OPERADOR_INCR':
            op = self.consume()
            return Nodo(f'pre{op.valor}', [self.factor()], op.linea)
        return self.postfijo()

    def postfijo(self) -> Nodo:
        nodo = self.factor()
        while True:
            tok = self.peek()
            if tok is None:
                break
            if tok.tipo == 'OPERADOR_INCR':
                op   = self.consume()
                nodo = Nodo(f'post{op.valor}', [nodo], op.linea)
            elif tok.valor == '[':
                self.consume()
                # slice: a[1:3] o a[::2]
                if self.val_es(':'):
                    self.consume()
                    fin = self.expr() if not self.val_es(']', ':') else Nodo('ε')
                    nodo = Nodo('slice', [Nodo('ε'), fin], tok.linea)
                else:
                    idx = self.expr()
                    if self.val_es(':'):
                        self.consume()
                        fin = self.expr() if not self.val_es(']', ':') else Nodo('ε')
                        nodo = Nodo('slice', [idx, fin], tok.linea)
                    else:
                        nodo = Nodo('índice', [nodo, idx], tok.linea)
                self.esperar('DELIMITADOR', ']')
            elif tok.valor == '.':
                self.consume()
                miembro = self.peek()
                if miembro and miembro.tipo in ('IDENTIFICADOR', 'PALABRA_CLAVE', 'BUILTIN'):
                    self.consume()
                    nodo = Nodo(f'.{miembro.valor}', [nodo], tok.linea)
                else:
                    self.errores.append(
                        f"Error sintáctico en línea {tok.linea}: "
                        f"se esperaba atributo después de '.'"
                    )
            elif tok.valor == '(':
                self.consume()
                args = self._args()
                self.esperar('DELIMITADOR', ')')
                etq  = nodo.etiqueta if not nodo.hijos else f"llamada"
                nodo = Nodo(f"{nodo.etiqueta}(...)", args, tok.linea)
            else:
                break
        return nodo

    def factor(self) -> Nodo:
        tok = self.peek()
        if tok is None:
            return Nodo('ε', [], 0)

        # Literales simples
        if tok.tipo in ('LITERAL_NUM', 'LITERAL_CADENA', 'LITERAL_BOOLEANO', 'LITERAL_NULO'):
            self.consume()
            return Nodo(tok.valor, [], tok.linea)

        # Listas: [...]
        if tok.valor == '[':
            return self._literal_lista(tok)

        # Diccionario / conjunto: {...}
        if tok.valor == '{':
            return self._literal_dict_set(tok)

        # Tupla / agrupación: (...)
        if tok.valor == '(':
            return self._literal_tupla(tok)

        # Estrella (desempaquetado): *a o **a
        if tok.valor == '*':
            self.consume()
            inner = self.factor()
            return Nodo('unpack*', [inner], tok.linea)
        if tok.valor == '**':
            self.consume()
            inner = self.factor()
            return Nodo('unpack**', [inner], tok.linea)

        # Identificador o builtin o llamada
        if tok.tipo in ('IDENTIFICADOR', 'BUILTIN'):
            self.consume()
            # Walrus operator :=
            if self.peek() and self.peek().valor == ':' and \
               self.peek(1) and self.peek(1).valor == '=':
                # podría ser slice, no walrus — no consumir
                pass
            return Nodo(tok.valor, [], tok.linea)

        # Palabras clave usadas como valor (True, False, None, yield, await)
        if tok.tipo in ('PALABRA_CLAVE', 'LITERAL_BOOLEANO', 'LITERAL_NULO'):
            if tok.valor == 'yield':
                self.consume()
                val = self.expr() if not self._fin_expr() else Nodo('ε')
                return Nodo('yield', [val], tok.linea)
            if tok.valor == 'await':
                self.consume()
                val = self.factor()
                return Nodo('await', [val], tok.linea)
            self.consume()
            return Nodo(tok.valor, [], tok.linea)

        return Nodo('ε', [], 0)

    def _fin_expr(self) -> bool:
        """True si el token actual NO puede comenzar una expresión."""
        tok = self.peek()
        if tok is None:
            return True
        return tok.valor in (',', ')', ']', '}', ':', '\n') or \
               (tok.tipo == 'PALABRA_CLAVE' and tok.valor in (
                   'else', 'elif', 'except', 'finally', 'for', 'if', 'in', 'and', 'or'))

    def _literal_lista(self, tok_ini: Token) -> Nodo:
        self.consume()  # [
        elementos = []
        while self.hay_mas() and not self.val_es(']'):
            # Comprehensión: [x for x in ...]
            e = self.expr()
            if self._kw('for'):
                comp = self._comprehension(e, tok_ini)
                self.esperar('DELIMITADOR', ']')
                return comp
            elementos.append(e)
            if not self.coincidir('DELIMITADOR', ','):
                break
        self.esperar('DELIMITADOR', ']')
        return Nodo('lista', elementos, tok_ini.linea)

    def _literal_dict_set(self, tok_ini: Token) -> Nodo:
        self.consume()  # {
        if self.val_es('}'):
            self.consume()
            return Nodo('dict', [], tok_ini.linea)
        elementos = []
        # Primer elemento para determinar si es dict o set
        if self.val_es('**'):
            self.consume()
            v = self.expr()
            elementos.append(Nodo('unpack**', [v], tok_ini.linea))
        else:
            k = self.expr()
            if self.val_es(':'):
                # Dict
                self.consume()
                v = self.expr()
                elementos.append(Nodo('par', [k, v], tok_ini.linea))
                while self.coincidir('DELIMITADOR', ',') and not self.val_es('}'):
                    if self.val_es('**'):
                        self.consume()
                        v2 = self.expr()
                        elementos.append(Nodo('unpack**', [v2], tok_ini.linea))
                    elif not self.val_es('}'):
                        k2 = self.expr()
                        self.esperar('DELIMITADOR', ':')
                        v2 = self.expr()
                        elementos.append(Nodo('par', [k2, v2], tok_ini.linea))
                self.esperar('DELIMITADOR', '}')
                return Nodo('dict', elementos, tok_ini.linea)
            else:
                # Set
                if self._kw('for'):
                    comp = self._comprehension(k, tok_ini)
                    self.esperar('DELIMITADOR', '}')
                    return comp
                elementos.append(k)
                while self.coincidir('DELIMITADOR', ',') and not self.val_es('}'):
                    elementos.append(self.expr())
                self.esperar('DELIMITADOR', '}')
                return Nodo('set', elementos, tok_ini.linea)

        self.esperar('DELIMITADOR', '}')
        return Nodo('dict', elementos, tok_ini.linea)

    def _literal_tupla(self, tok_ini: Token) -> Nodo:
        self.consume()  # (
        if self.val_es(')'):
            self.consume()
            return Nodo('tupla', [], tok_ini.linea)
        e = self.expr()
        if self.val_es(')'):
            self.consume()
            return e  # agrupación simple
        # Tupla real con coma
        elementos = [e]
        while self.coincidir('DELIMITADOR', ','):
            if self.val_es(')'):
                break
            elementos.append(self.expr())
        self.esperar('DELIMITADOR', ')')
        return Nodo('tupla', elementos, tok_ini.linea)

    def _comprehension(self, expr_izq: Nodo, tok_ini: Token) -> Nodo:
        """Parsea la parte 'for x in iterable [if cond]' de una comprensión."""
        clausulas = [expr_izq]
        while self._kw('for'):
            self.consume()
            var = self.expr()           # puede ser tupla de vars
            self.esperar('PALABRA_CLAVE', 'in')
            iterable = self._or_booleano()
            clausulas.append(Nodo('comp_for', [var, iterable], tok_ini.linea))
            if self._kw('if'):
                self.consume()
                cond = self._or_booleano()
                clausulas.append(Nodo('comp_if', [cond], tok_ini.linea))
        return Nodo('comprensión', clausulas, tok_ini.linea)

    def _lambda(self) -> Nodo:
        tok = self.consume()  # lambda
        params = []
        while self.hay_mas() and not self.val_es(':'):
            params.append(self._param_simple())
            if not self.coincidir('DELIMITADOR', ','):
                break
        self.esperar('DELIMITADOR', ':')
        cuerpo = self.expr()
        return Nodo('lambda', params + [cuerpo], tok.linea)

    def _args(self) -> List[Nodo]:
        """Argumentos de llamada: posicionales, *args, **kwargs, nombre=val."""
        args = []
        while self.hay_mas() and not self.val_es(')'):
            if self.val_es('**'):
                self.consume()
                args.append(Nodo('arg**', [self.expr()], self._linea_actual()))
            elif self.val_es('*'):
                self.consume()
                args.append(Nodo('arg*', [self.expr()], self._linea_actual()))
            else:
                e = self.expr()
                # keyword argument: nombre=valor
                if self.val_es('=') and isinstance(e, Nodo) and not e.hijos:
                    self.consume()
                    v = self.expr()
                    args.append(Nodo(f'kwarg:{e.etiqueta}', [v], e.linea))
                else:
                    args.append(e)
            if not self.coincidir('DELIMITADOR', ','):
                break
        return args

    # ══════════════════════════════════════════════════════════════════════════
    #  PARÁMETROS DE FUNCIÓN
    # ══════════════════════════════════════════════════════════════════════════

    def _params_func(self) -> List[Nodo]:
        """
        Parámetros formales Python:
          a, b, c=1, *args, **kwargs, /, *, kw_only
        """
        params = []
        while self.hay_mas() and not self.val_es(')'):
            params.append(self._param_completo())
            if not self.coincidir('DELIMITADOR', ','):
                break
        return params

    def _param_completo(self) -> Nodo:
        tok = self.peek()
        if tok is None:
            return Nodo('ε')
        # **kwargs
        if tok.valor == '**':
            self.consume()
            nombre = self.esperar('IDENTIFICADOR')
            return Nodo(f'**{nombre.valor if nombre else "?"}', [], tok.linea)
        # *args o separador posicional *
        if tok.valor == '*':
            self.consume()
            nxt = self.peek()
            if nxt and nxt.tipo == 'IDENTIFICADOR':
                nombre = self.consume()
                return Nodo(f'*{nombre.valor}', [], tok.linea)
            return Nodo('*', [], tok.linea)  # separador posicional
        # / separador positional-only
        if tok.valor == '/':
            self.consume()
            return Nodo('/', [], tok.linea)
        return self._param_simple()

    def _param_simple(self) -> Nodo:
        """nombre[:tipo] [= default]"""
        tok = self.peek()
        if tok is None:
            return Nodo('ε')
        nombre = self.consume()
        nodo_nombre = nombre.valor if nombre else '?'
        # Type hint: param: int
        if self.val_es(':'):
            self.consume()
            hint = self.expr()
            nodo_nombre = f'{nodo_nombre}:{hint.etiqueta}'
        # Valor por defecto: param=valor
        if self.val_es('='):
            self.consume()
            default = self.expr()
            return Nodo(f'param {nodo_nombre}', [default], nombre.linea if nombre else 0)
        return Nodo(f'param {nodo_nombre}', [], nombre.linea if nombre else 0)

    # ══════════════════════════════════════════════════════════════════════════
    #  SENTENCIAS
    # ══════════════════════════════════════════════════════════════════════════

    def sentencia(self) -> Optional[Nodo]:
        tok = self.peek()
        if tok is None:
            return None
        try:
            nodo = self._sentencia_impl()
            # Consumir punto y coma opcional al final de sentencia
            self.coincidir('DELIMITADOR', ';')
            return nodo
        except Exception as exc:
            linea = tok.linea if tok else '?'
            self.errores.append(f"Error interno en línea {linea}: {exc}")
            self._sincronizar()
            return None

    def _sentencia_impl(self) -> Optional[Nodo]:  # noqa: C901 — método largo por necesidad
        tok = self.peek()
        if tok is None:
            return None

        kw = tok.valor if tok.tipo == 'PALABRA_CLAVE' else None

        # ── Decorador @nombre ──────────────────────────────────────────────
        if tok.valor == '@':
            return self._decorador()

        # ── import ────────────────────────────────────────────────────────
        if kw == 'import':
            return self._import()

        # ── from ... import ───────────────────────────────────────────────
        if kw == 'from':
            return self._from_import()

        # ── def ───────────────────────────────────────────────────────────
        if kw == 'def':
            return self._def_funcion()

        # ── async def ─────────────────────────────────────────────────────
        if kw == 'async':
            self.consume()
            if self._kw('def'):
                nodo = self._def_funcion()
                nodo.etiqueta = 'async ' + nodo.etiqueta
                return nodo
            if self._kw('for'):
                nodo = self._for()
                nodo.etiqueta = 'async for'
                return nodo
            if self._kw('with'):
                nodo = self._with()
                nodo.etiqueta = 'async with'
                return nodo
            self.errores.append(
                f"Error sintáctico en línea {tok.linea}: "
                f"'async' debe ir seguido de 'def', 'for' o 'with'"
            )
            return None

        # ── class ─────────────────────────────────────────────────────────
        if kw == 'class':
            return self._class()

        # ── if ────────────────────────────────────────────────────────────
        if kw == 'if':
            return self._if()

        # ── while ─────────────────────────────────────────────────────────
        if kw == 'while':
            return self._while()

        # ── for ───────────────────────────────────────────────────────────
        if kw == 'for':
            return self._for()

        # ── try ───────────────────────────────────────────────────────────
        if kw == 'try':
            return self._try()

        # ── with ──────────────────────────────────────────────────────────
        if kw == 'with':
            return self._with()

        # ── return ────────────────────────────────────────────────────────
        if kw == 'return':
            return self._return()

        # ── yield ─────────────────────────────────────────────────────────
        if kw == 'yield':
            self.consume()
            if self._kw('from'):
                self.consume()
                val = self.expr()
                return Nodo('yield from', [val], tok.linea)
            val = self.expr() if not self._fin_sentencia() else Nodo('ε')
            return Nodo('yield', [val], tok.linea)

        # ── raise ─────────────────────────────────────────────────────────
        if kw == 'raise':
            self.consume()
            if self._fin_sentencia():
                return Nodo('raise', [], tok.linea)
            exc = self.expr()
            hijos = [exc]
            if self._kw('from'):
                self.consume()
                hijos.append(self.expr())
            return Nodo('raise', hijos, tok.linea)

        # ── assert ────────────────────────────────────────────────────────
        if kw == 'assert':
            self.consume()
            cond = self.expr()
            hijos = [cond]
            if self.coincidir('DELIMITADOR', ','):
                hijos.append(self.expr())
            return Nodo('assert', hijos, tok.linea)

        # ── del ───────────────────────────────────────────────────────────
        if kw == 'del':
            self.consume()
            objetivo = self.expr()
            return Nodo('del', [objetivo], tok.linea)

        # ── global / nonlocal ─────────────────────────────────────────────
        if kw in ('global', 'nonlocal'):
            self.consume()
            nombres = []
            while True:
                n = self.peek()
                if n and n.tipo == 'IDENTIFICADOR':
                    self.consume()
                    nombres.append(Nodo(n.valor, [], n.linea))
                if not self.coincidir('DELIMITADOR', ','):
                    break
            return Nodo(kw, nombres, tok.linea)

        # ── pass ──────────────────────────────────────────────────────────
        if kw == 'pass':
            self.consume()
            return Nodo('pass', [], tok.linea)

        # ── break / continue ──────────────────────────────────────────────
        if kw == 'break':
            self.consume()
            return Nodo('break', [], tok.linea)

        if kw == 'continue':
            self.consume()
            return Nodo('continue', [], tok.linea)

        # ── Sentencia vacía `;` ────────────────────────────────────────────
        if tok.valor == ';':
            self.consume()
            return None

        # ── Expresión / asignación / asignación aumentada ─────────────────
        return self._expr_o_asignacion()

    def _fin_sentencia(self) -> bool:
        """True si estamos al final de la sentencia actual."""
        tok = self.peek()
        if tok is None:
            return True
        return tok.valor in (';', ',', ')', ']', '}') or \
               (tok.tipo == 'PALABRA_CLAVE' and tok.valor in (
                   'else', 'elif', 'except', 'finally'))

    # ══════════════════════════════════════════════════════════════════════════
    #  IMPLEMENTACIONES DE SENTENCIAS ESTRUCTURADAS
    # ══════════════════════════════════════════════════════════════════════════

    def _decorador(self) -> Optional[Nodo]:
        tok = self.consume()  # @
        nombre = self.expr()
        # La siguiente sentencia es la función/clase decorada
        siguiente = self.sentencia()
        return Nodo('decorador', [nombre, siguiente] if siguiente else [nombre], tok.linea)

    def _import(self) -> Nodo:
        tok = self.consume()  # import
        modulos = []
        while True:
            partes = []
            while self.tipo_es('IDENTIFICADOR') or self.val_es('.'):
                t = self.consume()
                partes.append(t.valor if t else '?')
                if not self.val_es('.'):
                    break
                self.consume()  # .
            nombre_mod = '.'.join(partes) if partes else '?'
            alias = None
            if self._kw('as'):
                self.consume()
                a = self.peek()
                if a and a.tipo == 'IDENTIFICADOR':
                    alias = self.consume().valor
            nodo_mod = Nodo(f'módulo {nombre_mod}' + (f' as {alias}' if alias else ''),
                            [], tok.linea)
            modulos.append(nodo_mod)
            if not self.coincidir('DELIMITADOR', ','):
                break
        return Nodo('import', modulos, tok.linea)

    def _from_import(self) -> Nodo:
        tok = self.consume()  # from
        partes = []
        # from . / from .. (relativos)
        while self.val_es('.'):
            self.consume()
            partes.append('.')
        while self.tipo_es('IDENTIFICADOR'):
            partes.append(self.consume().valor)
            if not self.val_es('.'):
                break
            self.consume()
        modulo = ''.join(partes) if partes else '?'
        self.esperar('PALABRA_CLAVE', 'import')
        nombres = []
        if self.val_es('*'):
            self.consume()
            nombres.append(Nodo('*', [], tok.linea))
        elif self.val_es('('):
            self.consume()
            while not self.val_es(')') and self.hay_mas():
                n = self.peek()
                if n and n.tipo == 'IDENTIFICADOR':
                    self.consume()
                    alias = None
                    if self._kw('as'):
                        self.consume()
                        a = self.peek()
                        if a and a.tipo == 'IDENTIFICADOR':
                            alias = self.consume().valor
                    nombres.append(Nodo(n.valor + (f' as {alias}' if alias else ''),
                                        [], n.linea))
                if not self.coincidir('DELIMITADOR', ','):
                    break
            self.esperar('DELIMITADOR', ')')
        else:
            while self.tipo_es('IDENTIFICADOR'):
                n = self.consume()
                alias = None
                if self._kw('as'):
                    self.consume()
                    a = self.peek()
                    if a and a.tipo == 'IDENTIFICADOR':
                        alias = self.consume().valor
                nombres.append(Nodo(n.valor + (f' as {alias}' if alias else ''), [], n.linea))
                if not self.coincidir('DELIMITADOR', ','):
                    break
        return Nodo(f'from {modulo} import', nombres, tok.linea)

    def _def_funcion(self) -> Nodo:
        tok = self.consume()  # def
        nombre_tok = self.esperar('IDENTIFICADOR')
        nombre = nombre_tok.valor if nombre_tok else '?'
        self.esperar('DELIMITADOR', '(')
        params = self._params_func()
        self.esperar('DELIMITADOR', ')')
        # Tipo de retorno: -> tipo
        tipo_ret = None
        if self.val_es('-'):
            self.consume()
            if self.val_es('>'):
                self.consume()
                tipo_ret = self.expr()
        self.esperar('DELIMITADOR', ':')
        col_def = tok.columna
        cuerpo = self.bloque_indentado(col_def)
        hijos = params + ([tipo_ret] if tipo_ret else []) + [cuerpo]
        return Nodo(f'func {nombre}', hijos, tok.linea)

    def _class(self) -> Nodo:
        tok = self.consume()  # class
        nombre_tok = self.esperar('IDENTIFICADOR')
        nombre = nombre_tok.valor if nombre_tok else '?'
        bases = []
        if self.val_es('('):
            self.consume()
            while not self.val_es(')') and self.hay_mas():
                bases.append(self.expr())
                if not self.coincidir('DELIMITADOR', ','):
                    break
            self.esperar('DELIMITADOR', ')')
        self.esperar('DELIMITADOR', ':')
        cuerpo = self.bloque_indentado(tok.columna)
        return Nodo(f'class {nombre}', bases + [cuerpo], tok.linea)

    def _if(self) -> Nodo:
        tok = self.consume()  # if
        cond = self.expr()
        self.esperar('DELIMITADOR', ':')
        col_if = tok.columna
        then = self.bloque_indentado(col_if)
        hijos = [Nodo('condición', [cond], tok.linea), then]

        # elif / else deben estar en la misma columna que el if
        while self.hay_mas():
            nxt = self.peek()
            if nxt is None or nxt.columna != col_if:
                break
            if nxt.tipo == 'PALABRA_CLAVE' and nxt.valor == 'elif':
                self.consume()
                cond_elif = self.expr()
                self.esperar('DELIMITADOR', ':')
                then_elif = self.bloque_indentado(col_if)
                hijos.append(Nodo('elif', [
                    Nodo('condición', [cond_elif], nxt.linea),
                    then_elif
                ], nxt.linea))
            elif nxt.tipo == 'PALABRA_CLAVE' and nxt.valor == 'else':
                self.consume()
                self.esperar('DELIMITADOR', ':')
                else_bloque = self.bloque_indentado(col_if)
                hijos.append(Nodo('else', [else_bloque], nxt.linea))
                break
            else:
                break

        return Nodo('if', hijos, tok.linea)

    def _while(self) -> Nodo:
        tok = self.consume()  # while
        cond = self.expr()
        self.esperar('DELIMITADOR', ':')
        cuerpo = self.bloque_indentado(tok.columna)
        hijos = [Nodo('condición', [cond], tok.linea), cuerpo]
        # else de while
        nxt = self.peek()
        if nxt and nxt.columna == tok.columna and self._kw('else'):
            self.consume()
            self.esperar('DELIMITADOR', ':')
            hijos.append(Nodo('else', [self.bloque_indentado(tok.columna)], nxt.linea))
        return Nodo('while', hijos, tok.linea)

    def _for(self) -> Nodo:
        tok = self.consume()  # for
        # Variable(s) de iteración: for x in ... / for x, y in ...
        var = self._target_asignacion()
        self.esperar('PALABRA_CLAVE', 'in')
        iterable = self.expr()
        self.esperar('DELIMITADOR', ':')
        cuerpo = self.bloque_indentado(tok.columna)
        hijos = [
            Nodo('init', [var], tok.linea),
            Nodo('iterable', [iterable], tok.linea),
            cuerpo,
        ]
        # else de for
        nxt = self.peek()
        if nxt and nxt.columna == tok.columna and self._kw('else'):
            self.consume()
            self.esperar('DELIMITADOR', ':')
            hijos.append(Nodo('else', [self.bloque_indentado(tok.columna)], nxt.linea))
        return Nodo('for', hijos, tok.linea)

    def _try(self) -> Nodo:
        tok = self.consume()  # try
        self.esperar('DELIMITADOR', ':')
        cuerpo = self.bloque_indentado(tok.columna)
        hijos = [cuerpo]

        while self.hay_mas():
            nxt = self.peek()
            if nxt is None or nxt.columna != tok.columna:
                break
            if nxt.tipo != 'PALABRA_CLAVE':
                break

            if nxt.valor == 'except':
                self.consume()
                tipo_exc = []
                if not self.val_es(':'):
                    tipo_exc.append(self.expr())
                    if self._kw('as'):
                        self.consume()
                        alias = self.peek()
                        if alias and alias.tipo == 'IDENTIFICADOR':
                            self.consume()
                            tipo_exc.append(Nodo(f'as {alias.valor}', [], alias.linea))
                self.esperar('DELIMITADOR', ':')
                bloque_exc = self.bloque_indentado(tok.columna)
                hijos.append(Nodo('except', tipo_exc + [bloque_exc], nxt.linea))

            elif nxt.valor == 'else':
                self.consume()
                self.esperar('DELIMITADOR', ':')
                hijos.append(Nodo('else', [self.bloque_indentado(tok.columna)], nxt.linea))

            elif nxt.valor == 'finally':
                self.consume()
                self.esperar('DELIMITADOR', ':')
                hijos.append(Nodo('finally', [self.bloque_indentado(tok.columna)], nxt.linea))
                break
            else:
                break

        return Nodo('try', hijos, tok.linea)

    def _with(self) -> Nodo:
        tok = self.consume()  # with
        items = []
        while True:
            ctx = self.expr()
            if self._kw('as'):
                self.consume()
                alias = self._target_asignacion()
                items.append(Nodo('with_item', [ctx, alias], tok.linea))
            else:
                items.append(Nodo('with_item', [ctx], tok.linea))
            if not self.coincidir('DELIMITADOR', ','):
                break
        self.esperar('DELIMITADOR', ':')
        cuerpo = self.bloque_indentado(tok.columna)
        return Nodo('with', items + [cuerpo], tok.linea)

    def _return(self) -> Nodo:
        tok = self.consume()  # return
        if self._fin_sentencia():
            return Nodo('return', [], tok.linea)
        val = self._lista_expresiones()
        return Nodo('return', [val], tok.linea)

    def _lista_expresiones(self) -> Nodo:
        """Parsea una lista de expresiones separadas por coma (desempaquetado/tupla inline)."""
        e = self.expr()
        if not self.val_es(','):
            return e
        elementos = [e]
        while self.coincidir('DELIMITADOR', ','):
            if self._fin_sentencia():
                break
            elementos.append(self.expr())
        return Nodo('tupla', elementos, e.linea)

    def _target_asignacion(self) -> Nodo:
        """Parsea el lado izquierdo de una asignación (puede ser tupla de vars)."""
        e = self.postfijo()
        if not self.val_es(','):
            return e
        elementos = [e]
        while self.coincidir('DELIMITADOR', ','):
            tok_next = self.peek()
            if tok_next is None or tok_next.valor in ('=', 'in', ':'):
                break
            elementos.append(self.postfijo())
        return Nodo('tupla_target', elementos, e.linea)

    def _expr_o_asignacion(self) -> Optional[Nodo]:
        """
        Maneja:
          • Asignación simple:         a = 5
          • Asignación múltiple:       a = b = 5
          • Asignación desempaquetada: a, b = 1, 2
          • Asignación aumentada:      a += 1
          • Anotación de tipo:         a: int = 5
          • Expresión sola:            f()
        """
        tok = self.peek()
        izq = self._target_asignacion()

        # Anotación de tipo: x: int  o  x: int = valor
        if self.val_es(':'):
            col_dos_puntos = self.peek().columna if self.peek() else 0
            self.consume()
            # Distinguir anotación de bloque (if x:\n)
            # Si lo que sigue es un identificador/tipo → anotación
            nxt = self.peek()
            if nxt and nxt.tipo in ('IDENTIFICADOR', 'PALABRA_CLAVE', 'LITERAL_NUM'):
                hint = self.expr()
                hijos_anot = [izq, hint]
                if self.val_es('='):
                    self.consume()
                    hijos_anot.append(self.expr())
                return Nodo('anotación', hijos_anot, tok.linea)
            else:
                # Era parte de algo más (ternario, slice…) — retroceder no es posible
                # sin backtracking; emitir error leve y devolver izq
                self.errores.append(
                    f"Error sintáctico en línea {tok.linea}: "
                    f"':' inesperado en expresión"
                )
                return izq

        # Asignación simple o múltiple: a = b = 5
        if self.val_es('='):
            op = self.consume()
            der = self._lista_expresiones()
            # Cadena de asignación: a = b = expr → anidamos
            while self.val_es('='):
                op2 = self.consume()
                der2 = self._lista_expresiones()
                der = Nodo(f'asig {op2.valor}', [der, der2], op2.linea)
            return Nodo(f'asig {op.valor}', [izq, der], op.linea)

        # Asignación aumentada: a += 1  a -= 1  etc.
        tok_op = self.peek()
        if tok_op and tok_op.tipo == 'OPERADOR_ASIG' and tok_op.valor != '=':
            op = self.consume()
            der = self._lista_expresiones()
            return Nodo(f'asig {op.valor}', [izq, der], op.linea)

        # Post-incremento/decremento como sentencia
        if tok_op and tok_op.tipo == 'OPERADOR_INCR':
            op = self.consume()
            return Nodo(f'post{op.valor}', [izq], op.linea)

        # Expresión sola (llamada a función, etc.)
        # Verificar que sea una expresión válida como sentencia
        etq = izq.etiqueta
        es_llamada = etq.endswith('(...)') or etq.startswith('llamada ')
        es_asig    = etq.startswith('asig ')
        es_pre_inc = etq.startswith('pre') and ('+' in etq or '-' in etq)

        if not (es_llamada or es_asig or es_pre_inc or izq.hijos):
            # Identificador suelto sin más → podría ser error sintáctico
            # pero en Python es válido (expresión de valor descartado)
            pass

        return izq

    # ══════════════════════════════════════════════════════════════════════════
    #  PUNTO DE ENTRADA
    # ══════════════════════════════════════════════════════════════════════════

    def parsear(self) -> Tuple[Nodo, List[str]]:
        hijos = []
        self._indent_stack = [0]  # nivel raíz = col 0 (cualquier col > 0 pertenece)
        while self.hay_mas():
            pos_antes = self.pos
            s = self.sentencia()
            if s:
                hijos.append(s)
            if self.pos == pos_antes and self.hay_mas():
                tok_stuck = self.peek()
                self.errores.append(
                    f"Error sintáctico en línea {tok_stuck.linea}: "
                    f"token inesperado '{tok_stuck.valor}' ({tok_stuck.tipo})"
                )
                self.consume()
        return Nodo('programa', hijos), self.errores


# ══════════════════════════════════════════════════════════════════════════════
#  FUNCIÓN PÚBLICA
# ══════════════════════════════════════════════════════════════════════════════

def analizar_sintactico(tokens: List[Token]) -> Tuple[Nodo, List[str]]:
    """Interfaz pública: recibe tokens completos y devuelve (AST, errores)."""
    return Parser(tokens).parsear()
