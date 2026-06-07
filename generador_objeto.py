# =============================================================================
#  generador_objeto.py
#  Generación de Código Objeto — Ensamblador Educativo Ficticio
#
#  Convierte una lista de InstruccionTAC en código ensamblador simplificado
#  con arquitectura ficticia basada en registros (R0–R7 + SP/FP).
#
#  Formato de salida:
#      MOV  R1, a       ; cargar variable
#      ADD  R1, R2      ; operación binaria
#      MOV  x, R1       ; almacenar resultado
#      JMP  ETIQUETA    ; salto incondicional
#      JZ   ETIQUETA    ; salto si cero (falso)
#      CALL func, n     ; llamada a función con n parámetros
#      PUSH R1          ; pasar parámetro
#      RET  R1          ; retornar valor
#      NEG  R1          ; negación unaria
#      NOT  R1          ; negación lógica
# =============================================================================

from __future__ import annotations
from typing import Dict, List, Optional

from generador_intermedio import InstruccionTAC


# ─────────────────────────────────────────────────────────────────────────────
#  Tabla de operadores TAC → mnemónico ensamblador educativo
# ─────────────────────────────────────────────────────────────────────────────

_OP_ARIT: Dict[str, str] = {
    "+":  "ADD",
    "-":  "SUB",
    "*":  "MUL",
    "/":  "DIV",
    "//": "IDIV",
    "%":  "MOD",
    "**": "POW",
    "&":  "AND",
    "|":  "OR",
    "^":  "XOR",
    "<<": "SHL",
    ">>": "SHR",
}

_OP_REL: Dict[str, str] = {
    "==": "CMP_EQ",
    "!=": "CMP_NE",
    "<":  "CMP_LT",
    "<=": "CMP_LE",
    ">":  "CMP_GT",
    ">=": "CMP_GE",
}

_OP_LOG: Dict[str, str] = {
    "AND": "LAND",
    "OR":  "LOR",
}


# ─────────────────────────────────────────────────────────────────────────────
#  Generador de Código Objeto
# ─────────────────────────────────────────────────────────────────────────────

class GeneradorObjeto:
    """
    Traduce una lista de InstruccionTAC a ensamblador educativo ficticio.

    Uso:
        gen    = GeneradorObjeto(lista_tac)
        lineas = gen.generar()   # list[str]
    """

    # Registros disponibles (R0 es acumulador implícito, R1-R6 de propósito
    # general, R7 es temporal de comparaciones)
    _REGISTROS = ["R1", "R2", "R3", "R4", "R5", "R6"]

    def __init__(self, instrucciones: List[InstruccionTAC]):
        self._tac       = instrucciones
        self._lineas:   List[str] = []
        # Mapa variable/temporal → registro asignado
        self._reg_map:  Dict[str, str] = {}
        self._reg_pool  = list(self._REGISTROS)
        self._reg_lru:  List[str] = []   # orden de uso (LRU)

    # ── API pública ───────────────────────────────────────────────────────────

    def generar(self) -> List[str]:
        """Genera y devuelve las líneas del ensamblador educativo."""
        self._lineas  = []
        self._reg_map = {}
        self._reg_pool = list(self._REGISTROS)
        self._reg_lru  = []

        self._emit_comentario("Código objeto generado por el compilador educativo")
        self._emit_comentario("Arquitectura ficticia de registros (R1–R6, SP, FP)")
        self._emit_blank()
        self._emit_seccion("data")
        self._emit_blank()
        self._emit_seccion("text")
        self._emit_blank()

        for instr in self._tac:
            self._traducir(instr)

        return self._lineas

    # ── Emisores de líneas ────────────────────────────────────────────────────

    def _emit(self, linea: str):
        self._lineas.append(linea)

    def _emit_blank(self):
        self._lineas.append("")

    def _emit_comentario(self, txt: str):
        self._lineas.append(f"; {txt}")

    def _emit_instr(self, mnemonico: str, *operandos: str):
        """Emite una instrucción con sangría."""
        ops = ", ".join(operandos)
        self._lineas.append(f"    {mnemonico:<8} {ops}".rstrip())

    def _emit_label(self, etiqueta: str):
        self._emit_blank()
        self._lineas.append(f"{etiqueta}:")

    def _emit_seccion(self, nombre: str):
        self._lineas.append(f".{nombre}")

    # ── Asignación de registros (LRU sencillo) ────────────────────────────────

    def _get_reg(self, nombre: str) -> str:
        """
        Devuelve el registro asignado a 'nombre'.
        Si no tiene registro, asigna uno (desalojando el LRU si es necesario).
        """
        if nombre in self._reg_map:
            reg = self._reg_map[nombre]
            # Actualizar LRU
            if reg in self._reg_lru:
                self._reg_lru.remove(reg)
            self._reg_lru.append(reg)
            return reg

        # Asignar nuevo registro
        if self._reg_pool:
            reg = self._reg_pool.pop(0)
        else:
            # Desalojar el menos recientemente usado
            reg = self._reg_lru.pop(0)
            # Guardar la variable desalojada en memoria (STORE)
            victima = next((k for k, v in self._reg_map.items() if v == reg), None)
            if victima:
                self._emit_instr("STORE", reg, victima)
                del self._reg_map[victima]

        self._reg_map[nombre] = reg
        self._reg_lru.append(reg)
        return reg

    def _cargar(self, valor: Optional[str]) -> str:
        """
        Asegura que 'valor' está en un registro y devuelve el registro.
        Si es constante, emite MOV Rx, #constante.
        """
        if valor is None:
            return "R0"

        if valor in self._reg_map:
            return self._get_reg(valor)

        # Constante numérica / booleana
        if self._es_constante(valor):
            reg = self._get_reg(f"#{valor}")
            self._emit_instr("MOV", reg, f"#{valor}")
            return reg

        # Variable / temporal → cargar desde memoria
        reg = self._get_reg(valor)
        self._emit_instr("LOAD", reg, valor)
        return reg

    @staticmethod
    def _es_constante(valor: str) -> bool:
        if valor in ("True", "False", "None"):
            return True
        try:
            float(valor)
            return True
        except ValueError:
            return False

    # ── Traducción instrucción por instrucción ────────────────────────────────

    def _traducir(self, instr: InstruccionTAC):
        op = instr.op

        # ── Etiqueta ──────────────────────────────────────────────────────────
        if op == "LABEL":
            self._emit_blank()
            self._emit_label(instr.etiqueta)
            # Al entrar en una nueva sección limpiamos el mapa de registros
            # (enfoque conservador para bloques / funciones)
            if instr.etiqueta and instr.etiqueta.startswith("FUNC_"):
                self._reg_map.clear()
                self._reg_lru.clear()
                self._reg_pool = list(self._REGISTROS)
                # Prólogo de función
                self._emit_instr("PUSH", "FP")
                self._emit_instr("MOV",  "FP", "SP")
            return

        # ── GOTO ──────────────────────────────────────────────────────────────
        if op == "GOTO":
            self._emit_instr("JMP", instr.etiqueta)
            return

        # ── IF_FALSE ──────────────────────────────────────────────────────────
        if op == "IF_FALSE":
            reg_cond = self._cargar(instr.arg1)
            self._emit_instr("CMP",  reg_cond, "#0")
            self._emit_instr("JE",   instr.etiqueta)   # salta si == 0 (falso)
            return

        # ── IF_TRUE ───────────────────────────────────────────────────────────
        if op == "IF_TRUE":
            reg_cond = self._cargar(instr.arg1)
            self._emit_instr("CMP",  reg_cond, "#0")
            self._emit_instr("JNE",  instr.etiqueta)   # salta si != 0 (verdadero)
            return

        # ── PARAM ─────────────────────────────────────────────────────────────
        if op == "PARAM":
            reg = self._cargar(instr.arg1)
            self._emit_instr("PUSH", reg)
            return

        # ── CALL ──────────────────────────────────────────────────────────────
        if op == "CALL":
            self._emit_instr("CALL", instr.arg1, instr.arg2 or "0")
            if instr.resultado:
                reg_res = self._get_reg(instr.resultado)
                self._emit_instr("MOV", reg_res, "RET")   # convención: retorno en RET
            return

        # ── RETURN ────────────────────────────────────────────────────────────
        if op == "RETURN":
            if instr.arg1:
                reg = self._cargar(instr.arg1)
                self._emit_instr("MOV", "RET", reg)
            # Epílogo de función
            self._emit_instr("MOV",  "SP", "FP")
            self._emit_instr("POP",  "FP")
            self._emit_instr("RET")
            self._reg_map.clear()
            self._reg_lru.clear()
            self._reg_pool = list(self._REGISTROS)
            return

        # ── COPY ──────────────────────────────────────────────────────────────
        if op == "COPY":
            reg_src = self._cargar(instr.arg1)
            reg_dst = self._get_reg(instr.resultado)
            if reg_src != reg_dst:
                self._emit_instr("MOV", reg_dst, reg_src)
            return

        # ── Negación unaria ───────────────────────────────────────────────────
        if op == "NEG":
            reg = self._cargar(instr.arg1)
            reg_dst = self._get_reg(instr.resultado)
            self._emit_instr("MOV", reg_dst, reg)
            self._emit_instr("NEG", reg_dst)
            return

        if op == "NOT":
            reg = self._cargar(instr.arg1)
            reg_dst = self._get_reg(instr.resultado)
            self._emit_instr("MOV", reg_dst, reg)
            self._emit_instr("NOT", reg_dst)
            return

        # ── Operaciones binarias aritméticas ──────────────────────────────────
        if op in _OP_ARIT:
            mnem    = _OP_ARIT[op]
            reg1    = self._cargar(instr.arg1)
            reg2    = self._cargar(instr.arg2)
            reg_dst = self._get_reg(instr.resultado)
            self._emit_instr("MOV", reg_dst, reg1)
            self._emit_instr(mnem,  reg_dst, reg2)
            return

        # ── Operaciones relacionales ──────────────────────────────────────────
        if op in _OP_REL:
            mnem    = _OP_REL[op]
            reg1    = self._cargar(instr.arg1)
            reg2    = self._cargar(instr.arg2)
            reg_dst = self._get_reg(instr.resultado)
            self._emit_instr("CMP",  reg1, reg2)
            self._emit_instr(mnem,   reg_dst)   # resultado booleano en reg_dst
            return

        # ── Operaciones lógicas ───────────────────────────────────────────────
        if op in _OP_LOG:
            mnem    = _OP_LOG[op]
            reg1    = self._cargar(instr.arg1)
            reg2    = self._cargar(instr.arg2)
            reg_dst = self._get_reg(instr.resultado)
            self._emit_instr("MOV", reg_dst, reg1)
            self._emit_instr(mnem,  reg_dst, reg2)
            return

        # ── Instrucción desconocida: emitir comentario ────────────────────────
        self._emit_comentario(f"[sin traducción] {instr}")
