
import json
import logging
import unicodedata

from backend.config import (
    llm_client as default_llm_client,
    MODEL_NAME,
)
from backend.juris_search import Jurisprudencia
from backend.prompt import LABOR_LAWYER_PROMPT
from backend.core.formatter import ResponseFormatter
from backend.core.context_builder import ContextBuilder
from backend.faiss_index.search import (
    buscar_en_faiss as faiss_buscar_local,
)


logger = logging.getLogger("backend.legal_agent")


class LaborLawyerAgent:
    """
    Agente jurídico especializado en derecho argentino.

    Coordina:
    - Recuperación documental FAISS.
    - Búsqueda de jurisprudencia.
    - Búsqueda normativa.
    - Construcción de contexto.
    - Generación mediante LLM.
    - Persistencia de memoria y casos.

    La recuperación de documentos no implica por sí sola
    que sus contenidos estén jurídicamente verificados.
    """

    def __init__(self, db, llm_client=None):

        self.db = db
        self.llm_client = llm_client or default_llm_client

        self.buscador = Jurisprudencia()
        self.context_builder = ContextBuilder()

    # =========================================================
    # UTILIDADES
    # =========================================================

    @staticmethod
    def normalizar(texto: str) -> str:

        texto = str(texto or "").lower()

        return "".join(
            caracter
            for caracter in unicodedata.normalize("NFD", texto)
            if unicodedata.category(caracter) != "Mn"
        )

    @staticmethod
    def _es_resultado_util(resultado):

        """
        Descarta respuestas de error o mensajes de ausencia
        que algunos conectores devuelven como si fueran
        documentos.
        """

        if not isinstance(resultado, dict):
            return False

        titulo = str(
            resultado.get("titulo", "")
        ).strip().lower()

        mensajes_invalidos = (
            "sin resultados",
            "sin normativa",
            "sin fallos",
            "no disponible",
            "error interno",
            "error de búsqueda",
            "no se pudo conectar",
        )

        if any(mensaje in titulo for mensaje in mensajes_invalidos):
            return False

        contenido = str(
            resultado.get("contenido")
            or resultado.get("texto")
            or ""
        ).strip()

        return bool(
            titulo
            or contenido
            or resultado.get("link")
            or resultado.get("url")
        )

    @classmethod
    def _filtrar_resultados(cls, resultados):

        if not isinstance(resultados, list):
            return []

        return [
            resultado
            for resultado in resultados
            if cls._es_resultado_util(resultado)
        ]

    # =========================================================
    # CLASIFICACIÓN
    # =========================================================

    def _clasificar(self, texto: str) -> str:

        t = self.normalizar(texto)

        if any(
            palabra in t
            for palabra in (
                "contrato",
                "convenio",
                "clausula",
            )
        ):
            return "Revisión de contrato"

        if any(
            palabra in t
            for palabra in (
                "despido",
                "indemnizacion",
                "conflicto laboral",
                "reclamo laboral",
            )
        ):
            return "Conflicto laboral"

        return "Consulta general"

    # =========================================================
    # FAISS
    # =========================================================

    def buscar_en_faiss(self, texto: str, k: int = 5):

        """
        Recupera documentación mediante FAISS.

        Para consultas laborales agrega consultas auxiliares.
        La priorización por nombre de archivo es solamente
        orientativa y no constituye validación jurídica.
        """

        t = self.normalizar(texto)

        es_laboral = any(
            palabra in t
            for palabra in (
                "despido",
                "indemnizacion",
                "preaviso",
                "trabajo",
                "laboral",
                "sueldo",
                "salario",
                "contrato de trabajo",
                "lct",
                "20.744",
                "20744",
            )
        )

        if es_laboral:

            consultas = [
                texto,
                "despido sin justa causa indemnización",
                "indemnización por antigüedad despido",
                "preaviso despido ley contrato de trabajo",
            ]

        else:
            consultas = [texto]

        todos = []
        vistos = set()

        for consulta in consultas:

            try:

                resultados = faiss_buscar_local(
                    consulta,
                    k=15
                )

            except Exception:
                logger.exception(
                    "Error durante la búsqueda FAISS."
                )
                continue

            for resultado in resultados or []:

                clave = (
                    resultado.get("documento"),
                    (resultado.get("texto") or "")[:150],
                )

                if clave in vistos:
                    continue

                vistos.add(clave)
                todos.append(resultado)

        if not todos:
            return []

        if es_laboral:

            prioritarios = []
            otros = []

            for resultado in todos:

                documento = self.normalizar(
                    resultado.get("documento", "")
                )

                if (
                    "ley_20744" in documento
                    or "ley 20744" in documento
                    or "ley 20.744" in documento
                ):
                    prioritarios.append(resultado)

                else:
                    otros.append(resultado)

            todos = prioritarios + otros

        return todos[:max(1, min(int(k), 20))]

    # =========================================================
    # EXPLICACIÓN DOCUMENTAL
    # =========================================================

    def explicar_concepto(
        self,
        texto: str,
        antecedentes=None
    ) -> dict:

        """
        Resume el estado de la recuperación documental.

        No genera doctrina ni presenta la recuperación
        semántica como fundamento jurídico verificado.
        """

        antecedentes = antecedentes or []

        if antecedentes:

            return {
                "explicacion": (
                    f"Se recuperaron {len(antecedentes)} "
                    "documentos mediante búsqueda semántica. "
                    "Su pertinencia jurídica requiere análisis."
                ),
                "fuente": "Documentación FAISS local",
                "antecedentes": antecedentes,
            }

        return {
            "explicacion": (
                "No se recuperó documentación suficiente "
                "mediante FAISS para esta consulta."
            ),
            "fuente": "Sin documentación recuperada",
            "antecedentes": [],
        }

    # =========================================================
    # JURISPRUDENCIA
    # =========================================================

    def buscar_jurisprudencia(self, texto: str):

        try:

            resultados = self.buscador.buscar_fallos(
                consulta=texto,
                top_k=5
            )

            return self._filtrar_resultados(resultados)

        except Exception:

            logger.exception(
                "Error al recuperar jurisprudencia."
            )

            return []

    # =========================================================
    # NORMATIVA
    # =========================================================

    def buscar_normativa(self, texto: str):

        try:

            resultados = self.buscador.buscar_legislacion(
                consulta=texto,
                limit=5
            )

            return self._filtrar_resultados(resultados)

        except Exception:

            logger.exception(
                "Error al recuperar normativa."
            )

            return []

    # =========================================================
    # CONSTRUCCIÓN DEL PROMPT
    # =========================================================

    def construir_prompt(
        self,
        texto,
        historial,
        casos,
        antecedentes_faiss,
        fallos,
        normativa,
    ):

        contexto = self.context_builder.construir_contexto(
            historial=historial,
            casos=casos,
            antecedentes_faiss=antecedentes_faiss,
            fallos=fallos,
            normativa=normativa,
        )

        prompt = LABOR_LAWYER_PROMPT.format(
            historial=contexto["historial"],
            casos=contexto["casos"],
            faiss=contexto["faiss"],
            jurisprudencia=contexto["jurisprudencia"],
            normativa=contexto["normativa"],
        )

        return prompt

    # =========================================================
    # GENERACIÓN LLM
    # =========================================================

    def generar_respuesta(self, prompt, texto):

        """
        Genera una respuesta utilizando el proveedor LLM
        configurado en config.py.

        Devuelve None si no existe una respuesta válida.
        """

        respuesta = self.llm_client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": prompt,
                },
                {
                    "role": "user",
                    "content": texto,
                },
            ],
            temperature=0.2,
            max_tokens=2000,
        )

        if not respuesta.choices:
            return None

        contenido = respuesta.choices[0].message.content

        if not contenido or not contenido.strip():
            return None

        return ResponseFormatter.formatear_respuesta(
            contenido
        )

    # =========================================================
    # RESPUESTA DE CONTINGENCIA
    # =========================================================

    def generar_respuesta_fallida(
        self,
        texto,
        error_generacion=True,
    ):

        """
        No inventa un informe jurídico cuando el proveedor
        de IA no está disponible.
        """

        mensaje = (
            "No fue posible generar el análisis jurídico "
            "solicitado debido a un problema en el servicio "
            "de inteligencia artificial."
            if error_generacion
            else
            "No fue posible generar el análisis solicitado."
        )

        return (
            "ESTADO: GENERACIÓN NO COMPLETADA\n\n"
            f"CONSULTA RECIBIDA:\n{texto}\n\n"
            f"DETALLE:\n{mensaje}\n\n"
            "No se ha generado una conclusión jurídica. "
            "Los documentos recuperados no deben interpretarse "
            "como un análisis jurídico validado. "
            "Intentá nuevamente cuando el servicio esté disponible."
        )

    # =========================================================
    # PERSISTENCIA
    # =========================================================

    def guardar_resultado(
        self,
        texto,
        clasificacion,
        informe,
        fallos,
        normativa,
    ):

        """
        Guarda únicamente respuestas generadas correctamente.

        La persistencia no debe impedir que se entregue
        una respuesta válida al usuario.
        """

        try:

            self.db.guardar_memoria(
                tipo=clasificacion,
                texto=texto,
                resultado=informe,
                fallos_relacionados=fallos,
            )

        except Exception:

            logger.exception(
                "No se pudo guardar la memoria del agente."
            )

        if clasificacion in (
            "Revisión de contrato",
            "Conflicto laboral",
        ):

            try:

                self.db.guardar_caso(
                    tipo=clasificacion,
                    texto=texto,
                    normativa=json.dumps(
                        normativa,
                        ensure_ascii=False,
                    ),
                    jurisprudencia=json.dumps(
                        fallos,
                        ensure_ascii=False,
                    ),
                    resultado=informe,
                )

            except Exception:

                logger.exception(
                    "No se pudo guardar el caso jurídico."
                )

    # =========================================================
    # LÓGICA PRINCIPAL
    # =========================================================

    def responder(self, texto: str) -> dict:

        texto = str(texto or "").strip()

        if not texto:
            raise ValueError(
                "La consulta no puede estar vacía."
            )

        clasificacion = self._clasificar(texto)

        # -----------------------------------------------------
        # 1. Recuperar documentación
        # -----------------------------------------------------

        antecedentes_faiss = self.buscar_en_faiss(
            texto,
            k=5,
        )

        fallos_relacionados = self.buscar_jurisprudencia(
            texto
        )

        normativa_relacionada = self.buscar_normativa(
            texto
        )

        doctrina = self.explicar_concepto(
            texto,
            antecedentes=antecedentes_faiss,
        )

        # -----------------------------------------------------
        # 2. Recuperar antecedentes de trabajo
        # -----------------------------------------------------

        try:

            historial = self.db.listar_memoria(
                limit=5
            ) or []

        except Exception:

            logger.exception(
                "No se pudo recuperar el historial."
            )

            historial = []

        try:

            casos = self.db.listar_casos(
                limit=5
            ) or []

        except Exception:

            logger.exception(
                "No se pudieron recuperar los casos."
            )

            casos = []

        # -----------------------------------------------------
        # 3. Construir contexto
        # -----------------------------------------------------

        prompt_final = self.construir_prompt(
            texto=texto,
            historial=historial,
            casos=casos,
            antecedentes_faiss=antecedentes_faiss,
            fallos=fallos_relacionados,
            normativa=normativa_relacionada,
        )

        logger.info(
            "Contexto jurídico preparado: FAISS=%s, "
            "jurisprudencia=%s, normativa=%s, prompt_chars=%s",
            len(antecedentes_faiss),
            len(fallos_relacionados),
            len(normativa_relacionada),
            len(prompt_final),
        )

        # -----------------------------------------------------
        # 4. Generar respuesta
        # -----------------------------------------------------

        informe = None
        generacion_exitosa = False

        try:

            informe = self.generar_respuesta(
                prompt=prompt_final,
                texto=texto,
            )

            generacion_exitosa = bool(informe)

        except Exception:

            logger.exception(
                "Error al generar respuesta mediante LLM."
            )

        if not generacion_exitosa:

            informe = self.generar_respuesta_fallida(
                texto
            )

        # -----------------------------------------------------
        # 5. Guardar únicamente generación exitosa
        # -----------------------------------------------------

        if generacion_exitosa:

            self.guardar_resultado(
                texto=texto,
                clasificacion=clasificacion,
                informe=informe,
                fallos=fallos_relacionados,
                normativa=normativa_relacionada,
            )

        # -----------------------------------------------------
        # 6. Respuesta estructurada
        # -----------------------------------------------------

        return {
            "consulta": texto,

            "clasificacion": clasificacion,

            "explicacion_doctrinal": (
                doctrina["explicacion"]
            ),

            "fuente": doctrina["fuente"],
            "fuente_doctrina": doctrina["fuente"],

            "fallos_relacionados": (
                fallos_relacionados
            ),

            "jurisprudencia_relevante": (
                fallos_relacionados
            ),

            "normativa_relevante": (
                normativa_relacionada
            ),

            "antecedentes_faiss": (
                antecedentes_faiss
            ),

            "informe": informe,

            "recomendaciones": (
                "Revisar las fuentes documentales, "
                "la jurisdicción y la vigencia normativa "
                "antes de utilizar el análisis profesionalmente."
                if generacion_exitosa
                else
                "Reintentar el análisis cuando el servicio "
                "de inteligencia artificial esté disponible."
            ),

            "conclusion": (
                "El análisis generado requiere revisión "
                "profesional y verificación de las fuentes "
                "jurídicas citadas."
                if generacion_exitosa
                else
                "No se generó una conclusión jurídica."
            ),

            "estado_generacion": (
                "exitosa"
                if generacion_exitosa
                else "fallida"
            ),

            "cantidad_fuentes": {
                "documentos": len(antecedentes_faiss),
                "jurisprudencia": len(fallos_relacionados),
                "normativa": len(normativa_relacionada),
            },
        }
