# =============================================================================
#  generador_intermedio.py
#  Generación de Código Intermedio — Código de Tres Direcciones (TAC)
#
#  Recorre el AST producido por el analizador sintáctico y emite instrucciones
#  de tres direcciones (Three-Address Code).
#
#  Cada instrucción TAC tiene la forma:
#       resultado = arg1  op  arg2
#  o formas especiales: LABEL, GOTO, IF_FALSE, CALL, PARAM, RETURN, COPY.
# =============================================================================

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional


# ─────────────────────────────────────────────────────────────────────────────
#  Instrucción TAC
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class InstruccionTAC:
    """Una instrucción de código de tres direcciones."""
    op:        str                    # operador o tipo de instrucción
    arg1:      Optional[str] = None   # primer operando
    arg2:      Optional[str] = None   # segundo operando
    resultado: Optional[str] = None   # destino del resultado
    etiqueta:  Optional[str] = None   # para LABEL / GOTO / IF_FALSE / IF_TRUE

    def __str__(self) -> str:
        o = self.op

        # ── Etiqueta ──────────────────────────────────────────────────────────
        if o == "LABEL":
            return f"{self.etiqueta}:"

        # ── Salto incondicional ───────────────────────────────────────────────
        if o == "GOTO":
            return f"    GOTO {self.etiqueta}"

        # ── Salto condicional ─────────────────────────────────────────────────
        if o == "IF_FALSE":
            return f"    IF_FALSE {self.arg1} GOTO {self.etiqueta}"
        if o == "IF_TRUE":
            return f"    IF_TRUE  {self.arg1} GOTO {self.etiqueta}"

        # ── Llamada a función ─────────────────────────────────────────────────
        if o == "PARAM":
            return f"    PARAM {self.arg1}"
        if o == "CALL":
            if self.resultado:
                return f"    {self.resultado} = CALL {self.arg1}, {self.arg2}"
            return f"    CALL {self.arg1}, {self.arg2}"
        if o == "RETURN":
            if self.arg1:
                return f"    RETURN {self.arg1}"
            return f"    RETURN"

        # ── Copia simple ──────────────────────────────────────────────────────
        if o == "COPY":
            return f"    {self.resultado} = {self.arg1}"

        # ── Operación unaria ──────────────────────────────────────────────────
        if o in ("NEG", "NOT"):
            return f"    {self.resultado} = {o} {self.arg1}"

        # ── Operación binaria (forma general) ─────────────────────────────────
        if self.resultado and self.arg1 and self.arg2:
            return f"    {self.resultado} = {self.arg1} {o} {self.arg2}"

        # ── Fallback ──────────────────────────────────────────────────────────
        partes = [f"    {o}"]
        if self.arg1:      partes.append(self.arg1)
        if self.arg2:      partes.append(self.arg2)
        if self.resultado: partes.append(f"-> {self.resultado}")
        return " ".join(partes)


# ─────────────────────────────────────────────────────────────────────────────
#  Generador de Código Intermedio
# ─────────────────────────────────────────────────────────────────────────────

class GeneradorIntermedio:
    """
    Recorre el AST (objetos Nodo del módulo sintactico.py) y produce
    una lista de InstruccionTAC.

    Uso:
        gen = GeneradorIntermedio()
        tac = gen.generar(codigo_fuente)   # lista[InstruccionTAC]
    """

    def __init__(self):
        self._temp_cnt  = 0   # contador de temporales  t0, t1, …
        self._label_cnt = 0   # contador de etiquetas   L0, L1, …
        self._codigo:  List[InstruccionTAC] = []

    # ── API pública ───────────────────────────────────────────────────────────

    def generar(self, fuente: str) -> List[InstruccionTAC]:
        """Genera el TAC a partir del código fuente Python."""
        from sintactico import analizar_sintactico
        from analizador import analizar_completo

        tokens_full, _ = analizar_completo(fuente)
        arbol, errores  = analizar_sintactico(tokens_full)

        self._temp_cnt  = 0
        self._label_cnt = 0
        self._codigo    = []

        self._visitar(arbol)
        return self._codigo

    def generar_desde_ast(self, arbol) -> List[InstruccionTAC]:
        """Genera el TAC directamente desde un nodo AST ya construido."""
        self._temp_cnt  = 0
        self._label_cnt = 0
        self._codigo    = []
        self._visitar(arbol)
        return self._codigo

    # ── Ayudantes internos ────────────────────────────────────────────────────

    def _nuevo_temp(self) -> str:
        nombre = f"t{self._temp_cnt}"
        self._temp_cnt += 1
        return nombre

    def _nueva_etiqueta(self, prefijo: str = "L") -> str:
        nombre = f"{prefijo}{self._label_cnt}"
        self._label_cnt += 1
        return nombre

    def _emit(self, instr: InstruccionTAC):
        self._codigo.append(instr)

    # ── Visitante principal ───────────────────────────────────────────────────

    def _visitar(self, nodo) -> Optional[str]:
        """
        Visita un nodo del AST y devuelve el nombre del temporal/variable
        donde queda almacenado el valor (None si no produce valor).
        """
        if nodo is None:
            return None

        etq = nodo.etiqueta.strip()

        # ── Programa / bloque ────────────────────────────────────────────────
        if etq in ("programa", "bloque"):
            for hijo in nodo.hijos:
                self._visitar(hijo)
            return None

        # ── Declaración de variable (decl ...) ───────────────────────────────
        if etq.startswith("decl "):
            # "decl nombre = valor" o solo "decl nombre"
            partes = etq.split(None, 2)   # ["decl", "nombre", "=", ...]
            nombre = partes[1] if len(partes) > 1 else "?"
            if nodo.hijos:
                val = self._visitar(nodo.hijos[0])
                self._emit(InstruccionTAC("COPY", arg1=val, resultado=nombre))
            return None

        # ── Asignación ───────────────────────────────────────────────────────
        if etq.startswith("asig "):
            nombre = etq[5:].strip()
            if nodo.hijos:
                val = self._visitar(nodo.hijos[0])
                self._emit(InstruccionTAC("COPY", arg1=val, resultado=nombre))
            return None

        # ── Expresión binaria ─────────────────────────────────────────────────
        if etq in ("+", "-", "*", "/", "%", "//", "**",
                   "==", "!=", "<", "<=", ">", ">=",
                   "and", "or", "&", "|", "^", "<<", ">>"):
            op_tac = etq.upper() if etq in ("and", "or") else etq
            if len(nodo.hijos) >= 2:
                izq = self._visitar(nodo.hijos[0])
                der = self._visitar(nodo.hijos[1])
            else:
                izq = self._visitar(nodo.hijos[0]) if nodo.hijos else "?"
                der = "?"
            t = self._nuevo_temp()
            self._emit(InstruccionTAC(op_tac, arg1=izq, arg2=der, resultado=t))
            return t

        # ── Negación / not unario ─────────────────────────────────────────────
        if etq in ("-u", "not"):
            op = "NEG" if etq == "-u" else "NOT"
            val = self._visitar(nodo.hijos[0]) if nodo.hijos else "?"
            t = self._nuevo_temp()
            self._emit(InstruccionTAC(op, arg1=val, resultado=t))
            return t

        # ── Literales ─────────────────────────────────────────────────────────
        if etq.startswith(("num:", "str:", "bool:", "none:")):
            return etq.split(":", 1)[1]

        # ── Identificador (hoja) ──────────────────────────────────────────────
        if etq.startswith("id:"):
            return etq[3:]

        # ── Nodos hoja sin prefijo (identificadores sueltos, literales) ───────
        if not nodo.hijos:
            return etq if etq else None

        # ── Definición de función ─────────────────────────────────────────────
        if etq.startswith("func "):
            nombre_func = etq[5:].split("(")[0].strip()
            lbl_func    = f"FUNC_{nombre_func}"
            lbl_fin     = self._nueva_etiqueta(f"FIN_{nombre_func}_")

            self._emit(InstruccionTAC("LABEL", etiqueta=lbl_func))
            for hijo in nodo.hijos:
                self._visitar(hijo)
            self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
            return None

        # ── Return ────────────────────────────────────────────────────────────
        if etq == "return":
            val = self._visitar(nodo.hijos[0]) if nodo.hijos else None
            self._emit(InstruccionTAC("RETURN", arg1=val))
            return None

        # ── Llamada a función ─────────────────────────────────────────────────
        if etq.startswith("llamada "):
            nombre_func = etq[8:].split("(")[0].strip()
            # Emitir PARAM para cada argumento
            args = []
            for hijo in nodo.hijos:
                v = self._visitar(hijo)
                if v:
                    args.append(v)
                    self._emit(InstruccionTAC("PARAM", arg1=v))
            t = self._nuevo_temp()
            self._emit(InstruccionTAC(
                "CALL", arg1=nombre_func,
                arg2=str(len(args)), resultado=t
            ))
            return t

        # ── If / elif / else ──────────────────────────────────────────────────
        if etq.startswith("if") or etq == "condición":
            return self._visitar_if(nodo)

        # ── While ─────────────────────────────────────────────────────────────
        if etq.startswith("while"):
            return self._visitar_while(nodo)

        # ── For ───────────────────────────────────────────────────────────────
        if etq.startswith("for"):
            return self._visitar_for(nodo)

        # ── Nodo genérico: visitar hijos y devolver el último valor ───────────
        ultimo = None
        for hijo in nodo.hijos:
            ultimo = self._visitar(hijo)
        return ultimo

    # ── Estructuras de control ────────────────────────────────────────────────

    def _visitar_if(self, nodo) -> None:
        """
        Genera TAC para if/elif/else.
        Estructura esperada de hijos: [condición, bloque_then, bloque_else?]
        """
        lbl_sino  = self._nueva_etiqueta("SINO_")
        lbl_fin   = self._nueva_etiqueta("FIN_IF_")

        hijos = nodo.hijos

        # Buscar el hijo "condición" (puede ser el primero o tener etiqueta)
        idx_cond  = 0
        idx_then  = 1
        idx_else  = 2 if len(hijos) > 2 else None

        # Condición
        cond_nodo = hijos[idx_cond] if hijos else None
        cond_val  = self._visitar(cond_nodo) if cond_nodo else "?"

        self._emit(InstruccionTAC("IF_FALSE", arg1=cond_val, etiqueta=lbl_sino))

        # Bloque then
        if idx_then < len(hijos):
            self._visitar(hijos[idx_then])

        self._emit(InstruccionTAC("GOTO", etiqueta=lbl_fin))
        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_sino))

        # Bloque else (opcional)
        if idx_else is not None and idx_else < len(hijos):
            self._visitar(hijos[idx_else])

        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
        return None

    def _visitar_while(self, nodo) -> None:
        """Genera TAC para while."""
        lbl_inicio = self._nueva_etiqueta("WHILE_INI_")
        lbl_fin    = self._nueva_etiqueta("WHILE_FIN_")

        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_inicio))

        hijos = nodo.hijos
        cond_nodo = hijos[0] if hijos else None
        cond_val  = self._visitar(cond_nodo) if cond_nodo else "?"

        self._emit(InstruccionTAC("IF_FALSE", arg1=cond_val, etiqueta=lbl_fin))

        if len(hijos) > 1:
            self._visitar(hijos[1])

        self._emit(InstruccionTAC("GOTO", etiqueta=lbl_inicio))
        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
        return None

    def _visitar_for(self, nodo) -> None:
        """
        Genera TAC para for.
        Intenta manejar 'for var in range(...)' y 'for var in iterable'.
        """
        lbl_inicio = self._nueva_etiqueta("FOR_INI_")
        lbl_fin    = self._nueva_etiqueta("FOR_FIN_")

        # Emitir bloque de inicialización si existe (hijo "init")
        hijos = nodo.hijos
        for hijo in hijos:
            if hijo.etiqueta == "init":
                self._visitar(hijo)
                break

        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_inicio))

        # Condición (hijo "cond")
        cond_val = None
        for hijo in hijos:
            if hijo.etiqueta == "cond":
                cond_val = self._visitar(hijo)
                break

        if cond_val:
            self._emit(InstruccionTAC("IF_FALSE", arg1=cond_val, etiqueta=lbl_fin))

        # Cuerpo del for
        for hijo in hijos:
            if hijo.etiqueta == "bloque":
                self._visitar(hijo)
                break

        # Incremento (hijo "inc")
        for hijo in hijos:
            if hijo.etiqueta == "inc":
                self._visitar(hijo)
                break

        self._emit(InstruccionTAC("GOTO", etiqueta=lbl_inicio))
        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
        return None
