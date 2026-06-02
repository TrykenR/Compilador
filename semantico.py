"""
semantico.py — Analizador semántico para Python.

Detecta:
  ✓ Variables usadas sin declarar
  ✓ Redeclaración en el mismo ámbito
  ✓ Variables declaradas pero nunca usadas
  ✓ return / break / continue fuera de contexto
  ✓ Llamadas a funciones no declaradas
  ✓ import registra los nombres importados
  ✓ Parámetros de función registrados en su ámbito
  ✓ class registra el nombre y crea ámbito propio
  ✓ try/except registra la variable de excepción (as e)
  ✓ with/as registra el alias
  ✓ Inferencia básica de tipos desde literales y anotaciones
  ✓ Advertencia por variables no usadas
  ✓ Advertencia por redefinición de builtin
"""

from typing import List, Dict, Tuple, Optional
from sintactico import Nodo


# ══════════════════════════════════════════════════════════════════════════════
#  TABLA DE SÍMBOLOS
# ══════════════════════════════════════════════════════════════════════════════

class Simbolo:
    def __init__(self, nombre: str, tipo: str, categoria: str,
                 linea: int, usado: bool = False):
        self.nombre    = nombre
        self.tipo      = tipo
        self.categoria = categoria
        self.linea     = linea
        self.usado     = usado

    def __repr__(self):
        return f"Simbolo({self.nombre!r}, {self.tipo}, {self.categoria}, L{self.linea})"


class TablaSimbolos:
    def __init__(self):
        # Cada ámbito es un dict nombre→Simbolo
        self.ambitos:   List[Dict[str, Simbolo]] = [{}]
        self.historial: List[Simbolo]             = []

    def entrar_ambito(self):
        self.ambitos.append({})

    def salir_ambito(self) -> Dict[str, Simbolo]:
        return self.ambitos.pop() if len(self.ambitos) > 1 else {}

    def declarar(self, simbolo: Simbolo) -> bool:
        """
        Declara en el ámbito actual.
        Retorna False si ya existía (redeclaración) en ESTE ámbito.
        """
        ambito_actual = self.ambitos[-1]
        if simbolo.nombre in ambito_actual:
            return False
        ambito_actual[simbolo.nombre] = simbolo
        self.historial.append(simbolo)
        return True

    def buscar(self, nombre: str) -> Optional[Simbolo]:
        for ambito in reversed(self.ambitos):
            if nombre in ambito:
                return ambito[nombre]
        return None

    def buscar_ambito_actual(self, nombre: str) -> Optional[Simbolo]:
        return self.ambitos[-1].get(nombre)

    def marcar_usado(self, nombre: str):
        for ambito in reversed(self.ambitos):
            if nombre in ambito:
                ambito[nombre].usado = True
                return

    def profundidad(self) -> int:
        return len(self.ambitos)

    def simbolos_no_usados(self) -> List[Simbolo]:
        return [s for s in self.historial
                if not s.usado and s.categoria in ('variable', 'parametro')]

    def todos(self) -> List[Simbolo]:
        return list(self.historial)


# ══════════════════════════════════════════════════════════════════════════════
#  BUILTINS DE PYTHON
# ══════════════════════════════════════════════════════════════════════════════

_BUILTINS: set = {
    # Funciones
    'print', 'input', 'range', 'len', 'int', 'float', 'str', 'bool',
    'list', 'dict', 'set', 'tuple', 'type', 'isinstance', 'issubclass',
    'sum', 'min', 'max', 'abs', 'round', 'sorted', 'reversed',
    'zip', 'enumerate', 'map', 'filter', 'any', 'all',
    'open', 'print', 'repr', 'hash', 'id', 'dir', 'vars', 'getattr',
    'setattr', 'hasattr', 'delattr', 'callable', 'iter', 'next',
    'super', 'object', 'property', 'staticmethod', 'classmethod',
    'chr', 'ord', 'hex', 'oct', 'bin', 'format', 'eval', 'exec',
    'compile', 'globals', 'locals', 'breakpoint', 'help',
    # Excepciones comunes
    'Exception', 'ValueError', 'TypeError', 'KeyError', 'IndexError',
    'AttributeError', 'NameError', 'RuntimeError', 'StopIteration',
    'IOError', 'OSError', 'FileNotFoundError', 'ImportError',
    'NotImplementedError', 'OverflowError', 'ZeroDivisionError',
    'AssertionError', 'GeneratorExit', 'SystemExit', 'KeyboardInterrupt',
    'MemoryError', 'RecursionError', 'UnicodeError', 'ArithmeticError',
    'BaseException',
    # Constantes
    'True', 'False', 'None', 'Ellipsis', 'NotImplemented',
    '__name__', '__file__', '__doc__', '__package__', '__spec__',
    '__main__', '__all__', '__version__', '__author__',
    # Nombres especiales frecuentes
    'self', 'cls',
}

# Nombres de builtins que NO deben redefinirse sin advertencia
_BUILTINS_PROTEGIDOS = {
    'print', 'input', 'len', 'range', 'int', 'float', 'str', 'bool',
    'list', 'dict', 'set', 'tuple', 'type', 'sum', 'min', 'max',
    'True', 'False', 'None',
}


# ══════════════════════════════════════════════════════════════════════════════
#  INFERENCIA DE TIPOS
# ══════════════════════════════════════════════════════════════════════════════

# Tipo del elemento al iterar sobre un tipo contenedor
_TIPO_ELEMENTO_ITERABLE: dict = {
    'str':   'str',    # for c in "hola" → str
    'list':  '?',      # for x in lista → depende del contenido
    'tuple': '?',
    'set':   '?',
    'dict':  'str',    # for k in dict → str (las claves)
    'range': 'int',    # for i in range(...) → int
}


def _inferir_tipo_operacion(op: str, tipos: list) -> str:
    """Infiere el tipo resultado de una operación según operador y tipos de operandos."""
    # Operadores relacionales y lógicos → siempre bool
    if op in ('==', '!=', '<', '>', '<=', '>=', 'is', 'is not',
              'in', 'not in', 'and', 'or', '&&', '||', 'unario not'):
        return 'bool'
    # Negación unaria → preserva tipo numérico
    if op in ('neg', 'unario -', 'unario +'):
        return tipos[0] if tipos and tipos[0] in ('int', 'float', 'complex') else 'int'
    # Bitwise → int
    if op in ('|', '&', '^', '<<', '>>', '~'):
        return 'int'
    # División siempre float
    if op == '/':
        return 'float'
    # División entera y módulo → int si ambos son int
    if op in ('//', '%'):
        return 'int'
    # Potencia
    if op == '**':
        if tipos and tipos[0] == 'float':
            return 'float'
        return 'int'
    # Suma, resta, multiplicación: propagar si ambos son del mismo tipo
    if op in ('+', '-', '*'):
        t0 = tipos[0] if len(tipos) > 0 else '?'
        t1 = tipos[1] if len(tipos) > 1 else '?'
        # str + str → str  (concatenación)
        if op == '+' and t0 == 'str' and t1 == 'str':
            return 'str'
        if op == '+' and (t0 == 'str' or t1 == 'str'):
            return 'str'  # str + algo → str si uno es str
        # list + list → list
        if op == '+' and t0 == 'list' and t1 == 'list':
            return 'list'
        # Numéricos: float domina sobre int
        if t0 == 'float' or t1 == 'float':
            return 'float'
        if t0 == 'int' and t1 == 'int':
            return 'int'
        if t0 == 'complex' or t1 == 'complex':
            return 'complex'
        # Si uno es conocido y el otro no
        if t0 in ('int', 'float', 'complex') and t1 == '?':
            return t0
        if t1 in ('int', 'float', 'complex') and t0 == '?':
            return t1
    return '?'


def _inferir_tipo(nodo: Optional[Nodo]) -> str:
    if nodo is None or nodo.etiqueta == 'ε':
        return '?'
    etq = nodo.etiqueta
    # Literales directos
    if etq in ('True', 'False'):
        return 'bool'
    if etq == 'None':
        return 'None'
    if etq.startswith('"') or etq.startswith("'"):
        return 'str'
    # Numérico
    try:
        int(etq)
        return 'int'
    except ValueError:
        pass
    try:
        float(etq)
        return 'float'
    except ValueError:
        pass
    if etq.endswith('j') or etq.endswith('J'):
        return 'complex'
    # Colecciones
    if etq == 'lista':
        return 'list'
    if etq == 'dict':
        return 'dict'
    if etq == 'tupla':
        return 'tuple'
    if etq == 'set':
        return 'set'
    # Llamada a función: intentar inferir tipo de retorno por nombre
    if etq.endswith('(...)'):
        nombre_func = etq[:-5]
        return _TIPO_RETORNO_BUILTIN.get(nombre_func, '?')
    return '?'


# Tipos de retorno conocidos para builtins comunes
_TIPO_RETORNO_BUILTIN: dict = {
    'len':        'int',
    'int':        'int',
    'float':      'float',
    'str':        'str',
    'bool':       'bool',
    'abs':        'int',
    'round':      'float',
    'sum':        'int',
    'min':        'int',
    'max':        'int',
    'ord':        'int',
    'hash':       'int',
    'id':         'int',
    'chr':        'str',
    'hex':        'str',
    'oct':        'str',
    'bin':        'str',
    'repr':       'str',
    'format':     'str',
    'input':      'str',
    'type':       'type',
    'list':       'list',
    'dict':       'dict',
    'set':        'set',
    'tuple':      'tuple',
    'sorted':     'list',
    'reversed':   'list',
    'enumerate':  'list',
    'zip':        'list',
    'map':        'list',
    'filter':     'list',
    'range':      'range',
    'open':       'file',
    'any':        'bool',
    'all':        'bool',
    'isinstance': 'bool',
    'issubclass': 'bool',
    'callable':   'bool',
    'hasattr':    'bool',
}


def _tipo_desde_anotacion(nodo: Optional[Nodo]) -> str:
    """Extrae el tipo desde un nodo de anotación de tipo Python."""
    if nodo is None:
        return '?'
    etq = nodo.etiqueta
    tipos_conocidos = {
        'int', 'float', 'str', 'bool', 'bytes', 'list', 'dict',
        'tuple', 'set', 'None', 'Any', 'Optional', 'Union',
        'List', 'Dict', 'Tuple', 'Set', 'Callable', 'Iterator',
        'Generator', 'Type', 'ClassVar',
    }
    return etq if etq in tipos_conocidos else etq


# ══════════════════════════════════════════════════════════════════════════════
#  CONTEXTOS DE ANÁLISIS
# ══════════════════════════════════════════════════════════════════════════════

class Contexto:
    """Contexto de análisis para detectar return/break/continue fuera de lugar."""
    def __init__(self):
        self.en_funcion   = False
        self.en_bucle     = False
        self.en_clase     = False
        self.nombre_func  = None   # Para mensajes de error útiles

    def copia(self) -> 'Contexto':
        c = Contexto()
        c.en_funcion  = self.en_funcion
        c.en_bucle    = self.en_bucle
        c.en_clase    = self.en_clase
        c.nombre_func = self.nombre_func
        return c


# ══════════════════════════════════════════════════════════════════════════════
#  ANALIZADOR SEMÁNTICO
# ══════════════════════════════════════════════════════════════════════════════

class AnalizadorSemantico:

    def __init__(self):
        self.tabla        = TablaSimbolos()
        self.errores:     List[str] = []
        self.advertencias:List[str] = []
        self.ctx          = Contexto()

    # ── Helpers de reporte ────────────────────────────────────────────────────

    def _error(self, msg: str, linea: int = 0):
        pref = f"línea {linea}: " if linea else ""
        self.errores.append(f"⚠  Error semántico en {pref}{msg}")

    def _advertencia(self, msg: str, linea: int = 0):
        pref = f"línea {linea}: " if linea else ""
        self.advertencias.append(f"ℹ  Advertencia en {pref}{msg}")

    # ── Entrada pública ───────────────────────────────────────────────────────

    def analizar(self, raiz: Nodo) -> Tuple['TablaSimbolos', List[str], List[str]]:
        self._visitar(raiz)
        # Advertir variables/parámetros declarados pero nunca usados
        for s in self.tabla.simbolos_no_usados():
            if s.tipo != '?':
                self._advertencia(
                    f"'{s.nombre}' ({s.categoria}) declarado pero nunca usado",
                    s.linea
                )
        return self.tabla, self.advertencias, self.errores

    # ══════════════════════════════════════════════════════════════════════════
    #  VISITANTE PRINCIPAL
    # ══════════════════════════════════════════════════════════════════════════

    def _visitar(self, nodo: Optional[Nodo]) -> str:
        if not nodo or nodo.etiqueta == 'ε':
            return '?'

        etq = nodo.etiqueta.strip()

        # ── Nodos de infraestructura ──────────────────────────────────────────
        if etq in ('programa', 'bloque'):
            self._visitar_hijos(nodo)
            return '?'

        if etq in ('condición', 'init', 'else', 'elif',
                   'comp_for', 'comp_if', 'comprensión', 'with_item',
                   'par', 'tupla_target',
                   'slice', 'índice', 'arg*', 'arg**', 'unpack*', 'unpack**'):
            self._visitar_hijos(nodo)
            return '?'

        # 'iterable' propaga el tipo de su expresión (para inferir tipo en for)
        if etq == 'iterable':
            if nodo.hijos:
                return self._visitar(nodo.hijos[0])
            return '?'

        # Colecciones literales: solo son nodos de infraestructura si tienen hijos.
        # Sin hijos, son identificadores con ese nombre (ej: variable llamada 'lista').
        if etq in ('lista', 'dict', 'set', 'tupla'):
            if nodo.hijos:
                self._visitar_hijos(nodo)
                return '?'
            # Sin hijos → tratar como identificador

        # ── import ────────────────────────────────────────────────────────────
        if etq == 'import' or etq.startswith('from '):
            return self._visitar_import(nodo)

        # ── Función def ───────────────────────────────────────────────────────
        if etq.startswith('func ') or etq.startswith('async func '):
            return self._visitar_func(nodo)

        # ── Clase ─────────────────────────────────────────────────────────────
        if etq.startswith('class '):
            return self._visitar_class(nodo)

        # ── Asignación / anotación ────────────────────────────────────────────
        if etq.startswith('asig ') or etq == 'anotación':
            return self._visitar_asignacion(nodo)

        # ── for ───────────────────────────────────────────────────────────────
        if etq == 'for' or etq == 'async for':
            return self._visitar_for(nodo)

        # ── with ──────────────────────────────────────────────────────────────
        if etq == 'with' or etq == 'async with':
            return self._visitar_with(nodo)

        # ── try / except ──────────────────────────────────────────────────────
        if etq == 'try':
            return self._visitar_try(nodo)

        if etq == 'except':
            return self._visitar_except(nodo)

        # ── if / while ────────────────────────────────────────────────────────
        if etq in ('if', 'while'):
            self._visitar_hijos(nodo)
            return '?'

        # ── return ────────────────────────────────────────────────────────────
        if etq == 'return':
            if not self.ctx.en_funcion:
                self._error("'return' fuera de función", nodo.linea)
            self._visitar_hijos(nodo)
            return '?'

        # ── yield / yield from ────────────────────────────────────────────────
        if etq in ('yield', 'yield from'):
            if not self.ctx.en_funcion:
                self._error(f"'{etq}' fuera de función", nodo.linea)
            self._visitar_hijos(nodo)
            return '?'

        # ── break / continue ─────────────────────────────────────────────────
        if etq == 'break':
            if not self.ctx.en_bucle:
                self._error("'break' fuera de bucle", nodo.linea)
            return '?'

        if etq == 'continue':
            if not self.ctx.en_bucle:
                self._error("'continue' fuera de bucle", nodo.linea)
            return '?'

        # ── raise ─────────────────────────────────────────────────────────────
        if etq == 'raise':
            self._visitar_hijos(nodo)
            return '?'

        # ── assert ────────────────────────────────────────────────────────────
        if etq == 'assert':
            self._visitar_hijos(nodo)
            return '?'

        # ── del ───────────────────────────────────────────────────────────────
        if etq == 'del':
            self._visitar_hijos(nodo)
            return '?'

        # ── global / nonlocal ─────────────────────────────────────────────────
        if etq in ('global', 'nonlocal'):
            for hijo in nodo.hijos:
                # Marcar como "conocido" para no reportar error de uso sin declarar
                nombre = hijo.etiqueta
                if not self.tabla.buscar(nombre) and nombre not in _BUILTINS:
                    self.tabla.declarar(Simbolo(nombre, '?', etq, nodo.linea, usado=True))
            return '?'

        # ── pass ─────────────────────────────────────────────────────────────
        if etq == 'pass':
            return '?'

        # ── Llamada a función ─────────────────────────────────────────────────
        if etq.endswith('(...)') or etq.startswith('llamada '):
            return self._visitar_llamada(nodo)

        # ── Operadores binarios y unarios ─────────────────────────────────────
        if etq in ('+', '-', '*', '/', '//', '%', '**', '@',
                   '==', '!=', '<', '>', '<=', '>=',
                   'and', 'or', 'is', 'is not', 'in', 'not in',
                   '|', '&', '^', '<<', '>>', '||', '&&',
                   'or', 'and') or etq.startswith('unario ') or etq == 'neg':
            # Visitar hijos y propagar tipo según operador
            tipos_hijos = [self._visitar(h) for h in nodo.hijos]
            tipo_resultado = _inferir_tipo_operacion(etq, tipos_hijos)

            # Inferencia hacia atrás: si un operando tiene tipo '?' y el otro es
            # conocido, actualizar el símbolo del operando desconocido en la tabla.
            if len(nodo.hijos) == 2 and etq in ('+', '-', '*', '/', '//', '%', '**'):
                t0, t1 = tipos_hijos[0], tipos_hijos[1]
                h0, h1 = nodo.hijos[0], nodo.hijos[1]
                if t0 == '?' and t1 != '?' and not h0.hijos:
                    sim = self.tabla.buscar(h0.etiqueta)
                    if sim and sim.tipo == '?':
                        sim.tipo = t1
                if t1 == '?' and t0 != '?' and not h1.hijos:
                    sim = self.tabla.buscar(h1.etiqueta)
                    if sim and sim.tipo == '?':
                        sim.tipo = t0

            return tipo_resultado

        if etq in ('ternario', 'lambda', 'await',
                   'decorador', 'comprensión', 'índice', 'slice'):
            self._visitar_hijos(nodo)
            return '?'

        # Operadores de acceso a atributos: .nombre
        if etq.startswith('.'):
            self._visitar_hijos(nodo)
            return '?'

        # Post/pre incremento
        if etq.startswith('post') or etq.startswith('pre'):
            self._visitar_hijos(nodo)
            return '?'

        # ── Identificador hoja ────────────────────────────────────────────────
        if not nodo.hijos:
            return self._visitar_identificador(nodo)

        # Nodo genérico con hijos
        self._visitar_hijos(nodo)
        return '?'

    # ══════════════════════════════════════════════════════════════════════════
    #  VISITANTES ESPECIALIZADOS
    # ══════════════════════════════════════════════════════════════════════════

    def _visitar_hijos(self, nodo: Nodo):
        for hijo in nodo.hijos:
            self._visitar(hijo)

    def _visitar_identificador(self, nodo: Nodo) -> str:
        nombre = nodo.etiqueta

        # Literales no son identificadores
        if not nombre or nombre[0] in ('"', "'", '0', '1', '2', '3', '4',
                                        '5', '6', '7', '8', '9', '-'):
            return _inferir_tipo(nodo)

        # Palabras especiales que no son variables
        if nombre in ('ε', 'True', 'False', 'None', 'pass', 'break',
                       'continue', '...', '*', '/', 'or', 'and', 'not',
                       'is', 'in', 'lambda'):
            return '?'

        # Builtin → marcar como usado y listo
        if nombre in _BUILTINS:
            return '?'

        # Parámetro con tipo (sintaxis: "param nombre:tipo")
        if nombre.startswith('param '):
            return '?'

        simbolo = self.tabla.buscar(nombre)
        if simbolo is None:
            self._error(f"'{nombre}' usado sin declarar", nodo.linea)
            # Registrar como desconocido para no repetir el error
            self.tabla.declarar(Simbolo(nombre, '?', 'variable', nodo.linea, usado=True))
        else:
            self.tabla.marcar_usado(nombre)
            return simbolo.tipo

        return '?'

    def _visitar_import(self, nodo: Nodo) -> str:
        """Registra nombres importados en la tabla de símbolos."""
        for hijo in nodo.hijos:
            etq = hijo.etiqueta
            # "módulo sys"  →  nombre = sys
            # "módulo os.path as osp"  →  alias = osp
            if etq.startswith('módulo '):
                partes = etq[len('módulo '):]
                if ' as ' in partes:
                    alias = partes.split(' as ')[-1].strip()
                    nombre = alias
                else:
                    # Para "import os.path" el nombre accesible es "os"
                    nombre = partes.split('.')[0].strip()
                if nombre and nombre not in _BUILTINS:
                    self.tabla.declarar(
                        Simbolo(nombre, 'module', 'modulo', nodo.linea, usado=True)
                    )
            elif etq == '*':
                pass  # from x import * → no podemos saber qué se importa
            else:
                # from x import nombre / nombre as alias
                nombre = etq.split(' as ')[-1].strip() if ' as ' in etq else etq.strip()
                if nombre and nombre not in _BUILTINS:
                    self.tabla.declarar(
                        Simbolo(nombre, '?', 'importado', nodo.linea, usado=True)
                    )
        return '?'

    def _visitar_func(self, nodo: Nodo) -> str:
        etq    = nodo.etiqueta
        nombre = etq.split()[-1]   # "func foo" → "foo"  /  "async func foo" → "foo"

        # Advertir si redefine un builtin protegido
        if nombre in _BUILTINS_PROTEGIDOS:
            self._advertencia(f"'{nombre}' redefine un builtin de Python", nodo.linea)

        # Redeclaración en el mismo ámbito
        if self.tabla.buscar_ambito_actual(nombre):
            self._advertencia(f"función '{nombre}' ya declarada en este ámbito", nodo.linea)
        else:
            self.tabla.declarar(Simbolo(nombre, 'function', 'funcion', nodo.linea, usado=True))

        # Nuevo ámbito para el cuerpo
        self.tabla.entrar_ambito()
        ctx_prev = self.ctx.copia()
        self.ctx.en_funcion  = True
        self.ctx.nombre_func = nombre

        # Registrar parámetros
        for hijo in nodo.hijos:
            if hijo.etiqueta == 'bloque':
                break
            self._registrar_param(hijo, nodo.linea)

        # Visitar el cuerpo (bloque)
        for hijo in nodo.hijos:
            if hijo.etiqueta == 'bloque':
                self._visitar(hijo)

        # Advertir parámetros no usados
        for nombre_p, sim in self.tabla.ambitos[-1].items():
            if sim.categoria == 'parametro' and not sim.usado:
                if sim.tipo != '?':
                    self._advertencia(
                        f"parámetro '{nombre_p}' de '{nombre}' nunca usado",
                        sim.linea
                    )

        self.tabla.salir_ambito()
        self.ctx = ctx_prev
        return 'function'

    def _registrar_param(self, nodo: Nodo, linea: int):
        """Extrae nombre de un nodo de parámetro y lo declara."""
        etq = nodo.etiqueta.strip()
        if etq in ('bloque', 'ε', ''):
            return
        # "param nombre"  /  "param nombre:tipo"  /  "*nombre"  /  "**nombre"
        if etq.startswith('param '):
            partes = etq[len('param '):]
            nombre = partes.split(':')[0].strip()
        elif etq.startswith('*') or etq.startswith('**'):
            nombre = etq.lstrip('*')
        elif etq in ('/', '*'):
            return  # separadores posicionales
        else:
            nombre = etq.split(':')[0].strip()

        if not nombre or nombre in _BUILTINS:
            return

        tipo = '?'
        # Tipo desde anotación
        if ':' in etq:
            tipo_str = etq.split(':', 1)[1].strip()
            tipo = tipo_str if tipo_str else '?'
        # Tipo desde hijo (valor por defecto → inferencia)
        if nodo.hijos:
            tipo_inf = _inferir_tipo(nodo.hijos[0])
            if tipo == '?' and tipo_inf != '?':
                tipo = tipo_inf

        self.tabla.declarar(Simbolo(nombre, tipo, 'parametro', linea))

    def _visitar_class(self, nodo: Nodo) -> str:
        nombre = nodo.etiqueta.split()[-1]  # "class Foo" → "Foo"

        if nombre in _BUILTINS_PROTEGIDOS:
            self._advertencia(f"'{nombre}' redefine un builtin de Python", nodo.linea)

        if self.tabla.buscar_ambito_actual(nombre):
            self._advertencia(f"clase '{nombre}' ya declarada en este ámbito", nodo.linea)
        else:
            self.tabla.declarar(Simbolo(nombre, 'class', 'clase', nodo.linea, usado=True))

        self.tabla.entrar_ambito()
        ctx_prev = self.ctx.copia()
        self.ctx.en_clase = True

        # Registrar 'self' y 'cls' automáticamente en el ámbito de clase
        self.tabla.declarar(Simbolo('self', nombre, 'parametro', nodo.linea, usado=True))
        self.tabla.declarar(Simbolo('cls',  nombre, 'parametro', nodo.linea, usado=True))

        # Visitar bases y cuerpo
        for hijo in nodo.hijos:
            if hijo.etiqueta == 'bloque':
                self._visitar(hijo)
            else:
                self._visitar(hijo)  # bases

        self.tabla.salir_ambito()
        self.ctx = ctx_prev
        return 'class'

    def _visitar_asignacion(self, nodo: Nodo) -> str:
        etq = nodo.etiqueta

        # ── Anotación de tipo: x: int = valor ────────────────────────────────
        if etq == 'anotación':
            if len(nodo.hijos) >= 2:
                izq   = nodo.hijos[0]
                hint  = nodo.hijos[1]
                tipo  = _tipo_desde_anotacion(hint)
                valor = nodo.hijos[2] if len(nodo.hijos) > 2 else None
                self._declarar_objetivo(izq, tipo, nodo.linea)
                if valor:
                    self._visitar(valor)
            return '?'

        # ── Asignación normal / aumentada ────────────────────────────────────
        if not nodo.hijos:
            return '?'

        izq = nodo.hijos[0]
        der = nodo.hijos[1] if len(nodo.hijos) > 1 else None

        # Visitar lado derecho primero (para detectar uso antes de declarar)
        tipo_der = self._visitar(der) if der else '?'

        # Inferir tipo: primero desde la estructura del nodo, luego desde _visitar
        tipo = _inferir_tipo(der) if der else '?'
        if tipo == '?':
            tipo = tipo_der  # _visitar puede propagar el tipo desde subexpresiones

        # Declarar / actualizar el lado izquierdo
        self._declarar_objetivo(izq, tipo, nodo.linea)
        return tipo

    def _declarar_objetivo(self, nodo: Nodo, tipo: str, linea: int):
        """
        Declara o actualiza la variable del lado izquierdo de una asignación.
        Maneja: nombre simple, tupla_target (a, b = ...), acceso a atributo/índice.
        """
        if nodo is None or nodo.etiqueta == 'ε':
            return

        etq = nodo.etiqueta

        # Tupla de targets: a, b = 1, 2
        if etq == 'tupla_target':
            for hijo in nodo.hijos:
                self._declarar_objetivo(hijo, '?', linea)
            return

        # Acceso a atributo o índice → visitar (el objeto ya debe existir)
        if etq.startswith('.') or etq == 'índice' or etq == 'slice':
            self._visitar(nodo)
            return

        # Nombre simple
        nombre = etq
        if not nombre or nombre in _BUILTINS or not nombre[0].isalpha() and nombre[0] != '_':
            self._visitar(nodo)
            return

        if nombre in _BUILTINS_PROTEGIDOS:
            self._advertencia(f"'{nombre}' redefine un builtin de Python", linea)

        existente = self.tabla.buscar_ambito_actual(nombre)
        if existente:
            # Reasignación en el mismo ámbito → actualizar tipo si se conoce
            if tipo != '?' and existente.tipo != tipo:
                existente.tipo = tipo
        else:
            # Nueva variable
            extr_ambito = self.tabla.buscar(nombre)
            if extr_ambito and extr_ambito.categoria == 'variable':
                # Shadowing de variable en ámbito exterior → advertencia
                if self.tabla.profundidad() > 1:
                    self._advertencia(
                        f"'{nombre}' oculta una variable del ámbito exterior (línea {extr_ambito.linea})",
                        linea
                    )
            self.tabla.declarar(Simbolo(nombre, tipo, 'variable', linea))

    def _visitar_for(self, nodo: Nodo) -> str:
        ctx_prev = self.ctx.copia()
        self.ctx.en_bucle = True

        var_nodo  = None
        tipo_iter = '?'
        cuerpo    = []

        for hijo in nodo.hijos:
            if hijo.etiqueta == 'init':
                if hijo.hijos:
                    var_nodo = hijo.hijos[0]
            elif hijo.etiqueta == 'iterable':
                tipo_iter = self._visitar(hijo)
                tipo_iter = _TIPO_ELEMENTO_ITERABLE.get(tipo_iter, '?')
            else:
                cuerpo.append(hijo)  # bloque y else del for

        # Declarar la variable de iteración ANTES de visitar el cuerpo
        if var_nodo is not None:
            self._declarar_objetivo(var_nodo, tipo_iter, nodo.linea)
            self.tabla.marcar_usado(var_nodo.etiqueta)

        for hijo in cuerpo:
            self._visitar(hijo)

        self.ctx = ctx_prev
        return '?'

    def _visitar_with(self, nodo: Nodo) -> str:
        for hijo in nodo.hijos:
            if hijo.etiqueta == 'with_item':
                if hijo.hijos:
                    self._visitar(hijo.hijos[0])  # expresión de contexto
                    if len(hijo.hijos) > 1:
                        # alias del with ... as alias
                        alias = hijo.hijos[1]
                        self._declarar_objetivo(alias, '?', nodo.linea)
                        self.tabla.marcar_usado(alias.etiqueta)
            elif hijo.etiqueta == 'bloque':
                self._visitar(hijo)
            else:
                self._visitar(hijo)
        return '?'

    def _visitar_try(self, nodo: Nodo) -> str:
        for hijo in nodo.hijos:
            self._visitar(hijo)
        return '?'

    def _visitar_except(self, nodo: Nodo) -> str:
        """Registra la variable de excepción (except ValueError as e)."""
        for hijo in nodo.hijos:
            if hijo.etiqueta.startswith('as '):
                nombre_exc = hijo.etiqueta[3:].strip()
                if nombre_exc and nombre_exc not in _BUILTINS:
                    self.tabla.declarar(
                        Simbolo(nombre_exc, 'Exception', 'variable', nodo.linea, usado=True)
                    )
            else:
                self._visitar(hijo)
        return '?'

    def _visitar_llamada(self, nodo: Nodo) -> str:
        etq = nodo.etiqueta

        # Extraer nombre de la función
        if etq.endswith('(...)'):
            nombre = etq[:-5]
        elif etq.startswith('llamada '):
            nombre = etq[len('llamada '):]
        else:
            nombre = etq

        # Limpiar accesos encadenados: obj.metodo → solo verificar obj
        nombre_base = nombre.split('.')[0] if '.' in nombre else nombre

        if nombre_base not in _BUILTINS:
            sim = self.tabla.buscar(nombre_base)
            if sim is None:
                self._error(f"'{nombre_base}' usado sin declarar", nodo.linea)
                self.tabla.declarar(
                    Simbolo(nombre_base, '?', 'variable', nodo.linea, usado=True)
                )
            else:
                self.tabla.marcar_usado(nombre_base)

        # Visitar argumentos
        self._visitar_hijos(nodo)
        # Retornar tipo de retorno conocido si es builtin
        return _TIPO_RETORNO_BUILTIN.get(nombre_base, '?')


# ══════════════════════════════════════════════════════════════════════════════
#  FUNCIÓN PÚBLICA
# ══════════════════════════════════════════════════════════════════════════════

def analizar_semantico(arbol: Nodo) -> Tuple['TablaSimbolos', List[str], List[str]]:
    """Interfaz pública: recibe el AST y devuelve (tabla, advertencias, errores)."""
    return AnalizadorSemantico().analizar(arbol)
