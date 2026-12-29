
from backend.core.formatter import ResponseFormatter


class ContextBuilder:
    """
    Construye el contexto del agente jurídico.

    Separa:
    - Historial conversacional.
    - Casos anteriores.
    - Documentación recuperada mediante FAISS.
    - Jurisprudencia.
    - Legislación.

    Importante:
    El historial y los casos son antecedentes de trabajo,
    no fuentes jurídicas verificadas.
    """

    def __init__(
        self,
        max_historial=5,
        max_casos=5,
        max_fallos=5,
        max_normas=5,
        max_documentos=5,
        max_chars_documento=5000,
    ):
        self.max_historial = max_historial
        self.max_casos = max_casos
        self.max_fallos = max_fallos
        self.max_normas = max_normas
        self.max_documentos = max_documentos
        self.max_chars_documento = max_chars_documento

    @staticmethod
    def _valor(objeto, *claves, default="No informado"):
        """Obtiene el primer valor disponible entre varias claves."""

        if not isinstance(objeto, dict):
            return default

        for clave in claves:
            valor = objeto.get(clave)

            if valor is not None and str(valor).strip():
                return str(valor).strip()

        return default

    @staticmethod
    def _orden_cronologico(registros, limite):
        """
        La DB devuelve primero los registros más recientes.
        Seleccionamos los más recientes y los mostramos
        del más antiguo al más nuevo.
        """

        if not registros:
            return []

        return list(reversed(registros[:limite]))

    @staticmethod
    def _limpiar(texto):
        return ResponseFormatter.limpiar_texto(str(texto or ""))

    # =========================================================
    # HISTORIAL
    # =========================================================

    def construir_historial(self, historial):

        if not historial:
            return "No hay historial conversacional previo."

        registros = self._orden_cronologico(
            historial,
            self.max_historial
        )

        partes = []

        for registro in registros:

            consulta = self._valor(
                registro,
                "texto",
                "consulta",
                default="Consulta no disponible"
            )

            respuesta = self._valor(
                registro,
                "resultado",
                "respuesta",
                default="Respuesta no disponible"
            )

            partes.append(
                f"Consulta anterior:\n{consulta}\n\n"
                f"Respuesta anterior:\n{respuesta[:1000]}"
            )

        return "\n\n---\n\n".join(partes)

    # =========================================================
    # CASOS
    # =========================================================

    def construir_casos(self, casos):

        if not casos:
            return "No hay casos anteriores registrados."

        registros = self._orden_cronologico(
            casos,
            self.max_casos
        )

        partes = []

        for caso in registros:

            partes.append(
                f"Identificador: {self._valor(caso, 'id')}\n"
                f"Tipo: {self._valor(caso, 'tipo')}\n"
                f"Consulta: {self._valor(caso, 'texto')}\n"
                f"Resultado anterior: "
                f"{self._valor(caso, 'resultado')[:1000]}\n"
                f"Normativa registrada: "
                f"{self._valor(caso, 'normativa')}\n"
                f"Fecha: {self._valor(caso, 'timestamp')}"
            )

        return "\n\n---\n\n".join(partes)

    # =========================================================
    # DOCUMENTACIÓN FAISS
    # =========================================================

    def construir_faiss(self, antecedentes):

        if not antecedentes:
            return "No se recuperaron documentos desde FAISS."

        partes = []

        for i, documento in enumerate(
            antecedentes[:self.max_documentos],
            start=1
        ):

            fuente = self._valor(
                documento,
                "documento",
                "fuente"
            )

            contenido = self._valor(
                documento,
                "texto",
                default=""
            )

            distancia = documento.get("distancia")

            partes.append(
                f"[D{i}]\n"
                f"Fuente declarada: {fuente}\n"
                f"Distancia FAISS: {distancia}\n"
                f"Contenido:\n"
                f"{contenido[:self.max_chars_documento]}"
            )

        return "\n\n---\n\n".join(partes)

    # =========================================================
    # JURISPRUDENCIA
    # =========================================================

    def construir_jurisprudencia(self, fallos):

        if not fallos:
            return "No se recuperaron fallos jurisprudenciales."

        partes = []

        for i, fallo in enumerate(
            fallos[:self.max_fallos],
            start=1
        ):

            partes.append(
                f"[J{i}]\n"
                f"Título: {self._valor(fallo, 'titulo')}\n"
                f"Tribunal: {self._valor(fallo, 'tribunal')}\n"
                f"Fecha: {self._valor(fallo, 'fecha')}\n"
                f"Origen: {self._valor(fallo, 'origen')}\n"
                f"Identificador: "
                f"{self._valor(fallo, 'id', 'uuid')}\n"
                f"Enlace: {self._valor(fallo, 'link', 'url')}\n"
                f"Contenido:\n"
                f"{self._valor(fallo, 'contenido', 'texto', default='')[:self.max_chars_documento]}"
            )

        return "\n\n---\n\n".join(partes)

    # =========================================================
    # NORMATIVA
    # =========================================================

    def construir_normativa(self, normas):

        if not normas:
            return "No se recuperó normativa desde las fuentes consultadas."

        partes = []

        for i, norma in enumerate(
            normas[:self.max_normas],
            start=1
        ):

            partes.append(
                f"[N{i}]\n"
                f"Título: {self._valor(norma, 'titulo')}\n"
                f"Número de norma: "
                f"{self._valor(norma, 'numero', 'numero_norma')}\n"
                f"Jurisdicción: "
                f"{self._valor(norma, 'jurisdiccion')}\n"
                f"Origen: {self._valor(norma, 'origen')}\n"
                f"Fecha: {self._valor(norma, 'fecha')}\n"
                f"Enlace: {self._valor(norma, 'link', 'url')}\n"
                f"Contenido:\n"
                f"{self._valor(norma, 'contenido', 'texto', default='')[:self.max_chars_documento]}"
            )

        return "\n\n---\n\n".join(partes)

    # =========================================================
    # CONTEXTO FINAL
    # =========================================================

    def construir_contexto(
        self,
        historial=None,
        casos=None,
        antecedentes_faiss=None,
        fallos=None,
        normativa=None,
    ):

        return {
            "historial": self._limpiar(
                self.construir_historial(historial or [])
            ),

            "casos": self._limpiar(
                self.construir_casos(casos or [])
            ),

            "faiss": self._limpiar(
                self.construir_faiss(antecedentes_faiss or [])
            ),

            "jurisprudencia": self._limpiar(
                self.construir_jurisprudencia(fallos or [])
            ),

            "normativa": self._limpiar(
                self.construir_normativa(normativa or [])
            ),
        }
