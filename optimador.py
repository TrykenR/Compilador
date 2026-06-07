from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from generador_intermedio import InstruccionTAC


# ─────────────────────────────────────────────────────────────────────────────
#  Estadísticas de optimación
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class EstadisticasOptimacion:
    """Contadores de cuántas mejoras aplicó cada técnica."""
    plegado_ctes: int = 0
    simplif_alg:  int = 0
    prop_copias:  int = 0
    inlineado:    int = 0
    elim_cse:     int = 0
    elim_muerto:  int = 0

    @property
    def total(self) -> int:
        return (self.plegado_ctes + self.simplif_alg + self.prop_copias
                + self.inlineado + self.elim_cse + self.elim_muerto)


# ─────────────────────────────────────────────────────────────────────────────
#  Ayudantes de constantes
# ─────────────────────────────────────────────────────────────────────────────

def _es_cte(v: Optional[str]) -> bool:
    if v is None:
        return False
    if v in ("True", "False", "None"):
        return True
    try:
        float(v)
        return True
    except ValueError:
        return False


def _val_cte(v: str):
    if v == "True":  return True
    if v == "False": return False
    if v == "None":  return None
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return v


def _str_cte(val) -> str:
    if isinstance(val, bool):
        return "True" if val else "False"
    if val is None:
        return "None"
    if isinstance(val, float) and val == int(val):
        return str(int(val))
    return str(val)


_OPS_ARIT = {
    "+":  lambda a, b: a + b,
    "-":  lambda a, b: a - b,
    "*":  lambda a, b: a * b,
    "/":  lambda a, b: a / b  if b != 0 else None,
    "//": lambda a, b: a // b if b != 0 else None,
    "%":  lambda a, b: a % b  if b != 0 else None,
    "**": lambda a, b: a ** b,
}
_OPS_REL = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<":  lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">":  lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}
_OPS_LOG = {
    "AND": lambda a, b: bool(a) and bool(b),
    "OR":  lambda a, b: bool(a) or  bool(b),
}
_TODOS_OPS = {**_OPS_ARIT, **_OPS_REL, **_OPS_LOG}

# Ops que "producen" un valor calculable (no son saltos/labels/calls)
_OPS_VALOR = set(_TODOS_OPS) | {"NEG", "NOT", "COPY"}


# ─────────────────────────────────────────────────────────────────────────────
#  Ayudante: es temporal generado por el compilador (t0, t1, t2 …)
# ─────────────────────────────────────────────────────────────────────────────

def _es_temp(nombre: Optional[str]) -> bool:
    if not nombre:
        return False
    if nombre.startswith("t") and nombre[1:].isdigit():
        return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
#  Clase principal
# ─────────────────────────────────────────────────────────────────────────────

class Optimizador:
    """
    Optimador de código intermedio TAC.

    Uso:
        opt      = Optimizador(lista_tac)
        tac_opt  = opt.optimizar()
        stats    = opt.stats
    """

    def __init__(self, instrucciones: List[InstruccionTAC]):
        self._original = list(instrucciones)
        self.stats = EstadisticasOptimacion()

    # ── API pública ───────────────────────────────────────────────────────────

    def optimizar(self) -> List[InstruccionTAC]:
        self.stats = EstadisticasOptimacion()
        codigo = list(self._original)

        for _ in range(12):          # punto fijo: repetir hasta convergencia
            n_antes = len(codigo)

            codigo = self._plegado_constantes(codigo)
            codigo = self._simplif_algebraica(codigo)
            codigo = self._propagacion_copias(codigo)
            codigo = self._inlinear_temporales(codigo)
            codigo = self._elim_cse(codigo)
            codigo = self._elim_muerto(codigo)

            if len(codigo) == n_antes:
                break

        return codigo

    # =========================================================================
    #  Pasada 1 — Plegado de constantes
    # =========================================================================

    def _plegado_constantes(self, codigo: List[InstruccionTAC]) -> List[InstruccionTAC]:
        """
        Evalúa en tiempo de compilación operaciones cuyos dos operandos son
        literales conocidos.
            t0 = 3 * 60   →   t0 = 180
            t1 = not True →   t1 = False
        """
        resultado = []
        for instr in codigo:
            plegada = self._plegar_uno(instr)
            if plegada is not instr:
                self.stats.plegado_ctes += 1
            resultado.append(plegada)
        return resultado

    def _plegar_uno(self, instr: InstruccionTAC) -> InstruccionTAC:
        op, a1, a2, res = instr.op, instr.arg1, instr.arg2, instr.resultado

        # Binaria con ambos operandos constantes
        if op in _TODOS_OPS and _es_cte(a1) and _es_cte(a2):
            try:
                val = _TODOS_OPS[op](_val_cte(a1), _val_cte(a2))
                if val is not None:
                    return InstruccionTAC("COPY", arg1=_str_cte(val), resultado=res)
            except Exception:
                pass

        # Unaria NEG / NOT sobre constante
        if op == "NEG" and _es_cte(a1):
            try:
                return InstruccionTAC("COPY", arg1=_str_cte(-_val_cte(a1)), resultado=res)
            except Exception:
                pass
        if op == "NOT" and _es_cte(a1):
            try:
                return InstruccionTAC("COPY", arg1=_str_cte(not _val_cte(a1)), resultado=res)
            except Exception:
                pass

        return instr

    # =========================================================================
    #  Pasada 2 — Simplificación algebraica
    # =========================================================================

    def _simplif_algebraica(self, codigo: List[InstruccionTAC]) -> List[InstruccionTAC]:
        """
        Reglas identidad y absorción:
            x + 0 → x    x - 0 → x    x * 1 → x    x * 0 → 0
            x / 1 → x    x ** 1 → x   x ** 0 → 1   0 + x → x
            1 * x → x    0 * x → 0
        """
        resultado = []
        for instr in codigo:
            s = self._simplif_uno(instr)
            if s is not instr:
                self.stats.simplif_alg += 1
            resultado.append(s)
        return resultado

    @staticmethod
    def _simplif_uno(instr: InstruccionTAC) -> InstruccionTAC:
        op, a1, a2, res = instr.op, instr.arg1, instr.arg2, instr.resultado

        def cero(v): return v in ("0", "0.0", "False")
        def uno(v):  return v in ("1", "1.0", "True")

        if op == "+":
            if a2 and cero(a2): return InstruccionTAC("COPY", arg1=a1, resultado=res)
            if a1 and cero(a1): return InstruccionTAC("COPY", arg1=a2, resultado=res)
        if op == "-":
            if a2 and cero(a2): return InstruccionTAC("COPY", arg1=a1, resultado=res)
        if op == "*":
            if a2 and uno(a2):  return InstruccionTAC("COPY", arg1=a1, resultado=res)
            if a1 and uno(a1):  return InstruccionTAC("COPY", arg1=a2, resultado=res)
            if a2 and cero(a2): return InstruccionTAC("COPY", arg1="0", resultado=res)
            if a1 and cero(a1): return InstruccionTAC("COPY", arg1="0", resultado=res)
        if op == "/" and a2 and uno(a2):
            return InstruccionTAC("COPY", arg1=a1, resultado=res)
        if op == "**":
            if a2 and uno(a2):  return InstruccionTAC("COPY", arg1=a1, resultado=res)
            if a2 and cero(a2): return InstruccionTAC("COPY", arg1="1", resultado=res)

        return instr

    # =========================================================================
    #  Pasada 3 — Propagación de copias
    # =========================================================================

    def _propagacion_copias(self, codigo: List[InstruccionTAC]) -> List[InstruccionTAC]:
        """
        Cuando existe  t = x  (COPY), sustituye usos de t por x en lo que sigue,
        siempre que x no haya sido redefinida entre medias.

        Ejemplo:
            t2 = id2 + t1        t2 = id2 + t1
            id1 = t2        →    id1 = id2 + t1   (después del inlineado)
        """
        tabla: Dict[str, str] = {}
        resultado = []

        for instr in codigo:
            # Sustituir operandos por sus alias
            a1 = tabla.get(instr.arg1, instr.arg1) if instr.arg1 else instr.arg1
            a2 = tabla.get(instr.arg2, instr.arg2) if instr.arg2 else instr.arg2

            if a1 != instr.arg1 or a2 != instr.arg2:
                self.stats.prop_copias += 1

            nueva = InstruccionTAC(instr.op, arg1=a1, arg2=a2,
                                   resultado=instr.resultado,
                                   etiqueta=instr.etiqueta)
            resultado.append(nueva)

            # Registrar / invalidar tabla
            if nueva.op == "COPY" and nueva.resultado:
                tabla[nueva.resultado] = nueva.arg1
            elif nueva.resultado:
                tabla.pop(nueva.resultado, None)
                tabla = {k: v for k, v in tabla.items()
                         if v != nueva.resultado}

            if nueva.op in ("CALL", "GOTO", "IF_FALSE", "IF_TRUE", "LABEL"):
                tabla.clear()

        return resultado

    # =========================================================================
    #  Pasada 4 — Inlineado de temporales (la clave de la reducción)
    # =========================================================================

    def _inlinear_temporales(self, codigo: List[InstruccionTAC]) -> List[InstruccionTAC]:
        """
        Si un temporal tN:
          (a) es definido por UNA sola instrucción,
          (b) es usado EXACTAMENTE UNA vez en todo el código,
          (c) ese uso es como arg1 o arg2 de la instrucción INMEDIATAMENTE
              siguiente (sin saltos/labels entre ellas), y
          (d) la instrucción que lo define es una operación de valor (no salto/call),

        entonces sustituimos el uso por la expresión completa que lo genera
        y eliminamos la instrucción original.

        Ejemplo (el de la imagen):
            t0 = real(60)            → desaparece (llamada: se mantiene)
            t1 = id3 * t0            t1 = id3 * 60.0      ← t0 se inlinea
            t2 = id2 + t1      →     id1 = id2 + t1       ← t2 se inlinea
            id1 = t2                                        ← desaparece

        Para operaciones binarias el inline convierte la instrucción destino
        en la operación fuente directamente, sin necesidad del temporal.
        """
        # ── Contar definiciones y usos de cada temporal ───────────────────────
        n_def:  Dict[str, int] = {}
        n_uso:  Dict[str, int] = {}
        def_idx: Dict[str, int] = {}    # índice donde se define tN

        for i, instr in enumerate(codigo):
            if instr.resultado:
                n_def[instr.resultado] = n_def.get(instr.resultado, 0) + 1
                def_idx[instr.resultado] = i
            for v in (instr.arg1, instr.arg2):
                if v:
                    n_uso[v] = n_uso.get(v, 0) + 1

        # ── Decidir qué temporales se pueden inlinear ─────────────────────────
        # Candidatos: tN definido exactamente 1 vez, usado exactamente 1 vez
        candidatos: Set[str] = set()
        for nombre in list(n_def):
            if (n_def.get(nombre, 0) == 1
                    and n_uso.get(nombre, 0) == 1
                    and _es_temp(nombre)):
                candidatos.add(nombre)

        if not candidatos:
            return codigo

        # ── Aplicar inlineado ─────────────────────────────────────────────────
        eliminar: Set[int]          = set()    # índices a suprimir
        reemplazos: Dict[int, InstruccionTAC] = {}  # índice → instrucción nueva

        codigo_list = list(codigo)

        for nombre in candidatos:
            idx_d = def_idx.get(nombre)
            if idx_d is None:
                continue

            instr_def = codigo_list[idx_d]

            # La definidora debe ser una op de valor (no salto/call/label)
            if instr_def.op in ("CALL", "PARAM", "RETURN",
                                 "GOTO", "IF_FALSE", "IF_TRUE", "LABEL"):
                continue

            # Buscar el único uso: tiene que ser la instrucción contigua
            # (permitimos saltar instrucciones ya marcadas para eliminar)
            idx_uso = None
            for j in range(idx_d + 1, len(codigo_list)):
                if j in eliminar:
                    continue
                instr_j = codigo_list[j]
                # Saltos/labels entre medio → no se puede inlinear de forma segura
                if instr_j.op in ("GOTO", "IF_FALSE", "IF_TRUE", "LABEL",
                                   "CALL", "PARAM", "RETURN"):
                    break
                if instr_j.arg1 == nombre or instr_j.arg2 == nombre:
                    idx_uso = j
                    break
                # Si la instrucción redefine algún arg de la definidora → peligro
                if (instr_j.resultado and
                        instr_j.resultado in (instr_def.arg1, instr_def.arg2)):
                    break

            if idx_uso is None:
                continue

            instr_uso = reemplazos.get(idx_uso, codigo_list[idx_uso])

            # ── Caso A: el uso es en una COPY  (id1 = tN) ────────────────────
            #   Sustituimos la COPY por la instrucción que define tN,
            #   pero con resultado = id1.
            if instr_uso.op == "COPY" and instr_uso.arg1 == nombre:
                nueva_uso = InstruccionTAC(
                    instr_def.op,
                    arg1=instr_def.arg1, arg2=instr_def.arg2,
                    resultado=instr_uso.resultado,
                    etiqueta=instr_def.etiqueta
                )
                reemplazos[idx_uso] = nueva_uso
                eliminar.add(idx_d)
                self.stats.inlineado += 1
                continue

            # ── Caso B: el uso es como operando de una op binaria/unaria ──────
            #   Si la definidora es COPY (tN = x), sustituir tN por x en uso.
            if instr_def.op == "COPY":
                valor_inline = instr_def.arg1
                a1 = valor_inline if instr_uso.arg1 == nombre else instr_uso.arg1
                a2 = valor_inline if instr_uso.arg2 == nombre else instr_uso.arg2
                nueva_uso = InstruccionTAC(
                    instr_uso.op, arg1=a1, arg2=a2,
                    resultado=instr_uso.resultado,
                    etiqueta=instr_uso.etiqueta
                )
                reemplazos[idx_uso] = nueva_uso
                eliminar.add(idx_d)
                self.stats.inlineado += 1
                continue

            # ── Caso C: la definidora es una op binaria/unaria ────────────────
            #   Solo inlineamos si el uso destino es COPY (id = tN) — ya cubierto
            #   en caso A — o si queremos colapsar dos ops en una.
            #   Para mantener el TAC válido (máx. 1 op por instrucción),
            #   aquí solo tratamos el subcase donde la definidora es COPY
            #   (ya manejado) o la usuaria es COPY (ya manejado).
            #   Si ambas son ops, no inlineamos (el TAC no admitiría 2 ops anidadas).

        # ── Construir lista final ─────────────────────────────────────────────
        resultado = []
        for i, instr in enumerate(codigo_list):
            if i in eliminar:
                continue
            resultado.append(reemplazos.get(i, instr))

        return resultado

    # =========================================================================
    #  Pasada 5 — Eliminación de subexpresiones comunes (CSE)
    # =========================================================================

    def _elim_cse(self, codigo: List[InstruccionTAC]) -> List[InstruccionTAC]:
        """
        Si la misma expresión (op, arg1, arg2) ya fue calculada en un temporal
        anterior que sigue vigente, reutilizarlo en lugar de recalcular.
        """
        tabla: Dict[Tuple, str] = {}
        resultado = []

        for instr in codigo:
            if instr.op in ("GOTO", "IF_FALSE", "IF_TRUE", "LABEL",
                            "CALL", "PARAM", "RETURN"):
                tabla.clear()
                resultado.append(instr)
                continue

            clave = None
            if (instr.op not in ("COPY",) and instr.arg1 and instr.arg2
                    and instr.resultado):
                clave = (instr.op, instr.arg1, instr.arg2)

            if clave and clave in tabla:
                prev = tabla[clave]
                resultado.append(InstruccionTAC("COPY", arg1=prev,
                                                resultado=instr.resultado))
                self.stats.elim_cse += 1
            else:
                if clave:
                    tabla[clave] = instr.resultado
                resultado.append(instr)

            # Invalidar subexpresiones cuyo operando fue redefinido
            if instr.resultado:
                tabla = {k: v for k, v in tabla.items()
                         if k[1] != instr.resultado
                         and k[2] != instr.resultado}

        return resultado

    # =========================================================================
    #  Pasada 6 — Eliminación de código muerto
    # =========================================================================

    def _elim_muerto(self, codigo: List[InstruccionTAC]) -> List[InstruccionTAC]:
        """
        Elimina instrucciones cuyo resultado (temporal tN) nunca se lee.
        Se hace en orden inverso para manejar cadenas de muertos.
        """
        # Conjunto de variables vivas (leídas en algún momento posterior)
        vivos: Set[str] = set()

        # Primera pasada: marcar todos los usos
        for instr in codigo:
            for v in (instr.arg1, instr.arg2):
                if v:
                    vivos.add(v)
            # Resultados de saltos/calls se consideran vivos por convención
            if instr.op in ("CALL", "RETURN", "PARAM",
                            "GOTO", "IF_FALSE", "IF_TRUE", "LABEL"):
                if instr.resultado:
                    vivos.add(instr.resultado)

        resultado = []
        for instr in codigo:
            # Eliminar solo si: resultado es temporal, no está en vivos,
            # y la instrucción no tiene efectos secundarios
            if (_es_temp(instr.resultado)
                    and instr.resultado not in vivos
                    and instr.op not in ("CALL", "PARAM", "RETURN",
                                         "GOTO", "IF_FALSE", "IF_TRUE", "LABEL")):
                self.stats.elim_muerto += 1
                continue
            resultado.append(instr)

        return resultado
    