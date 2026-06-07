from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional


def _es_literal_directo(etq: str) -> bool:
    """True si la etiqueta es un literal numérico, cadena, booleano o None."""
    if not etq:
        return False
    if etq in ("True", "False", "None"):
        return True
    # Cadena entre comillas
    if (etq.startswith('"') and etq.endswith('"')) or \
       (etq.startswith("'") and etq.endswith("'")):
        return True
    # Número
    try:
        float(etq)
        return True
    except (ValueError, TypeError):
        pass
    return False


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

    def _nombre_target(self, nodo) -> Optional[str]:
        """
        Extrae el nombre de variable de un nodo target de asignación.
        El parser genera nodos hoja con etiqueta = nombre de la variable.
        Ejemplo: Nodo('x') → 'x',  Nodo('id:x') → 'x'
        """
        if nodo is None:
            return None
        etq = nodo.etiqueta.strip()
        if etq.startswith("id:"):
            return etq[3:]
        # Nodo hoja sin hijos = nombre de variable directamente
        if not nodo.hijos:
            return etq if etq else None
        # Acceso a atributo: obj.attr → no generamos TAC de asignación simple
        return etq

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

        # ── Nodo "condición" wrapper (generado por _if y _while del parser) ─
        # Nodo('condición', [expr_real]) → simplemente visitar la expr interna
        if etq == "condición":
            if nodo.hijos:
                return self._visitar(nodo.hijos[0])
            return None

        # ── Declaración de variable (decl ...) ───────────────────────────────
        if etq.startswith("decl "):
            partes = etq.split(None, 2)
            nombre = partes[1] if len(partes) > 1 else "?"
            if nodo.hijos:
                val = self._visitar(nodo.hijos[0])
                self._emit(InstruccionTAC("COPY", arg1=val, resultado=nombre))
            return None

        # ── Asignación simple: Nodo('asig =', [target, valor]) ───────────────
        # El operador es la etiqueta ("asig ="), hijos[0]=target, hijos[1]=valor
        if etq == "asig =":
            if len(nodo.hijos) >= 2:
                target = nodo.hijos[0]
                valor  = nodo.hijos[1]
                # Extraer nombre del target (puede ser id suelto o nodo id:xxx)
                nombre = self._nombre_target(target)
                val    = self._visitar(valor)
                if nombre:
                    self._emit(InstruccionTAC("COPY", arg1=val, resultado=nombre))
            return None

        # ── Asignación aumentada: Nodo('asig +=', [target, valor]) ──────────
        if etq.startswith("asig ") and len(etq) > 5:
            op_str = etq[5:].strip()   # "+=" / "-=" / "*=" / etc.
            # Quitar el "=" del final para obtener el op aritmético
            op_base = op_str[:-1] if op_str.endswith("=") else op_str
            if len(nodo.hijos) >= 2:
                target = nodo.hijos[0]
                nombre = self._nombre_target(target)
                val_der = self._visitar(nodo.hijos[1])
                if nombre and op_base:
                    t = self._nuevo_temp()
                    self._emit(InstruccionTAC(op_base, arg1=nombre, arg2=val_der, resultado=t))
                    self._emit(InstruccionTAC("COPY", arg1=t, resultado=nombre))
            return None

        # ── Expresión binaria ─────────────────────────────────────────────────
        if etq in ("+", "-", "*", "/", "%", "//", "**",
                   "==", "!=", "<", "<=", ">", ">=",
                   "and", "or", "&", "|", "^", "<<", ">>",
                   "is", "is not", "in", "not in"):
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

        # ── Negación unaria ───────────────────────────────────────────────────
        if etq in ("neg", "-u", "not", "unario not"):
            op = "NOT" if "not" in etq else "NEG"
            val = self._visitar(nodo.hijos[0]) if nodo.hijos else "?"
            t = self._nuevo_temp()
            self._emit(InstruccionTAC(op, arg1=val, resultado=t))
            return t

        # ── Literales numéricos, cadenas, booleanos, None ─────────────────────
        if etq.startswith(("num:", "str:", "bool:", "none:")):
            return etq.split(":", 1)[1]

        # Literales directos (como los genera el parser: '42', '"Hola"', 'True')
        tok_lit = etq.strip('"\'')
        if _es_literal_directo(etq):
            return etq

        # ── Identificador (hoja) ──────────────────────────────────────────────
        if etq.startswith("id:"):
            return etq[3:]

        # ── Identificador suelto (sin prefijo, sin hijos) ─────────────────────
        if not nodo.hijos and etq and not etq.startswith(("func ", "if", "while",
                                                           "for", "elif", "else",
                                                           "return", "llamada",
                                                           "condición", "bloque",
                                                           "param ")):
            # Es un nombre de variable o literal
            return etq

        # ── Definición de función ─────────────────────────────────────────────
        if etq.startswith("func "):
            nombre_func = etq[5:].split("(")[0].strip()
            lbl_func    = f"FUNC_{nombre_func}"
            lbl_fin     = self._nueva_etiqueta(f"FIN_{nombre_func}_")
            self._emit(InstruccionTAC("LABEL", etiqueta=lbl_func))
            for hijo in nodo.hijos:
                # Saltar los nodos param — son declaraciones formales, no código
                if hijo.etiqueta.startswith("param "):
                    continue
                self._visitar(hijo)
            self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
            return None

        # ── Return ────────────────────────────────────────────────────────────
        if etq == "return":
            val = self._visitar(nodo.hijos[0]) if nodo.hijos else None
            self._emit(InstruccionTAC("RETURN", arg1=val))
            return None

        # ── Llamada a función ─────────────────────────────────────────────────
        # El parser genera: Nodo('nombre(...)', args, linea)
        # También puede ser Nodo('llamada nombre', args)
        if etq.endswith("(...)") or etq.startswith("llamada "):
            if etq.endswith("(...)"):
                # Quitar los "(..." del final para obtener el nombre
                nombre_func = etq[:-5].strip()
                # Si el nombre tiene punto (método), extraer solo el último segmento
                # Ejemplo: ".print" → "print"
                if nombre_func.startswith("."):
                    nombre_func = nombre_func[1:]
            else:
                nombre_func = etq[8:].split("(")[0].strip()

            args = []
            for hijo in nodo.hijos:
                v = self._visitar(hijo)
                if v is not None:
                    args.append(v)
                    self._emit(InstruccionTAC("PARAM", arg1=v))
            t = self._nuevo_temp()
            self._emit(InstruccionTAC(
                "CALL", arg1=nombre_func,
                arg2=str(len(args)), resultado=t
            ))
            return t

        # ── If / elif / else ──────────────────────────────────────────────────
        if etq == "if":
            return self._visitar_if(nodo)

        # ── While ─────────────────────────────────────────────────────────────
        if etq == "while":
            return self._visitar_while(nodo)

        # ── For ───────────────────────────────────────────────────────────────
        if etq == "for":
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

        El parser genera:
            Nodo('if', [
                Nodo('condición', [expr]),   # hijos[0]
                Nodo('bloque', [...]),        # hijos[1]  → bloque then
                Nodo('elif', [               # hijos[2..] opcionales
                    Nodo('condición', [expr]),
                    Nodo('bloque', [...])
                ]),
                Nodo('else', [Nodo('bloque',[...])]),  # ultimo hijo opcional
            ])
        """
        lbl_fin = self._nueva_etiqueta("FIN_IF_")

        # Separar hijos: condicion+then al inicio, luego elifs, luego else
        hijos = nodo.hijos
        if not hijos:
            return None

        # hijos[0] = Nodo('condición', [expr])
        # hijos[1] = bloque then
        cond_nodo = hijos[0]
        cond_val  = self._visitar(cond_nodo)   # maneja el wrapper 'condición'

        lbl_sino = self._nueva_etiqueta("SINO_")
        self._emit(InstruccionTAC("IF_FALSE", arg1=cond_val, etiqueta=lbl_sino))

        if len(hijos) > 1:
            self._visitar(hijos[1])   # bloque then

        self._emit(InstruccionTAC("GOTO", etiqueta=lbl_fin))
        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_sino))

        # Procesar elif y else
        for hijo in hijos[2:]:
            h_etq = hijo.etiqueta.strip()

            if h_etq == "elif":
                # Nodo('elif', [Nodo('condición',[expr]), bloque])
                lbl_sino_elif = self._nueva_etiqueta("SINO_")
                cond_elif = self._visitar(hijo.hijos[0]) if hijo.hijos else "?"
                self._emit(InstruccionTAC("IF_FALSE", arg1=cond_elif, etiqueta=lbl_sino_elif))
                if len(hijo.hijos) > 1:
                    self._visitar(hijo.hijos[1])
                self._emit(InstruccionTAC("GOTO", etiqueta=lbl_fin))
                self._emit(InstruccionTAC("LABEL", etiqueta=lbl_sino_elif))

            elif h_etq == "else":
                # Nodo('else', [bloque])
                if hijo.hijos:
                    self._visitar(hijo.hijos[0])

        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
        return None

    def _visitar_while(self, nodo) -> None:
        """
        Genera TAC para while.
        Parser genera: Nodo('while', [Nodo('condición',[expr]), bloque])
        """
        lbl_inicio = self._nueva_etiqueta("WHILE_INI_")
        lbl_fin    = self._nueva_etiqueta("WHILE_FIN_")

        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_inicio))

        hijos    = nodo.hijos
        cond_val = self._visitar(hijos[0]) if hijos else "?"   # 'condición' wrapper
        self._emit(InstruccionTAC("IF_FALSE", arg1=cond_val, etiqueta=lbl_fin))

        if len(hijos) > 1:
            self._visitar(hijos[1])   # bloque cuerpo

        self._emit(InstruccionTAC("GOTO", etiqueta=lbl_inicio))
        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
        return None

    def _visitar_for(self, nodo) -> None:
        """
        Genera TAC para for.
        Parser genera: Nodo('for', [
            Nodo('init', [var]),
            Nodo('iterable', [expr]),
            bloque,
        ])
        Solo manejamos for-range de forma simplificada.
        """
        lbl_inicio = self._nueva_etiqueta("FOR_INI_")
        lbl_fin    = self._nueva_etiqueta("FOR_FIN_")

        hijos = nodo.hijos

        # Extraer variable de iteración e iterable
        init_nodo     = next((h for h in hijos if h.etiqueta == "init"),     None)
        iter_nodo     = next((h for h in hijos if h.etiqueta == "iterable"), None)
        bloque_nodo   = next((h for h in hijos if h.etiqueta == "bloque"),   None)

        var_nombre = None
        if init_nodo and init_nodo.hijos:
            var_nombre = self._nombre_target(init_nodo.hijos[0])

        # Evaluar el iterable (ej. range(10))
        iter_val = None
        if iter_nodo and iter_nodo.hijos:
            iter_val = self._visitar(iter_nodo.hijos[0])

        # Inicializar contador si tenemos variable
        if var_nombre:
            self._emit(InstruccionTAC("COPY", arg1="0", resultado=var_nombre))

        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_inicio))

        # Condición: var < iter_val (simplificación para range)
        if var_nombre and iter_val:
            t_cond = self._nuevo_temp()
            self._emit(InstruccionTAC("<", arg1=var_nombre, arg2=iter_val, resultado=t_cond))
            self._emit(InstruccionTAC("IF_FALSE", arg1=t_cond, etiqueta=lbl_fin))

        # Cuerpo
        if bloque_nodo:
            self._visitar(bloque_nodo)

        # Incremento
        if var_nombre:
            t_inc = self._nuevo_temp()
            self._emit(InstruccionTAC("+", arg1=var_nombre, arg2="1", resultado=t_inc))
            self._emit(InstruccionTAC("COPY", arg1=t_inc, resultado=var_nombre))

        self._emit(InstruccionTAC("GOTO", etiqueta=lbl_inicio))
        self._emit(InstruccionTAC("LABEL", etiqueta=lbl_fin))
        return None
    