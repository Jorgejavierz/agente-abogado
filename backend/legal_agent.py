import json
import unicodedata
import requests

from backend.config import llm_client as default_llm_client, MODEL_NAME, FAISS_SERVER
from backend.juris_search import Jurisprudencia
from backend.prompt import LABOR_LAWYER_PROMPT
from backend.core.formatter import ResponseFormatter
from backend.core.context_builder import ContextBuilder
from backend.faiss_index.search import buscar_en_faiss as faiss_buscar_local


class LaborLawyerAgent:
    """
    Agente jurídico especializado en derecho argentino.
    Integra FAISS, jurisprudencia, doctrina, casos, memoria y prompt jurídico.
    """

    def __init__(self, db, llm_client=None):
        self.db = db
        self.llm_client = llm_client or default_llm_client
        self.buscador = Jurisprudencia()
        self.context_builder = ContextBuilder()

    # ============================================================
    # Utilidades
    # ============================================================
    def normalizar(self, texto: str) -> str:
        texto = texto.lower()
        return "".join(
            c for c in unicodedata.normalize("NFD", texto)
            if unicodedata.category(c) != "Mn"
        )

    # ============================================================
    # FAISS
    # ============================================================
    def guardar_en_faiss(self, texto: str, respuesta: str):
        try:
            requests.post(
                f"{FAISS_SERVER}/guardar",
                json={"texto": texto, "respuesta": respuesta},
                timeout=10,
            )
        except Exception as e:
            print(f"Error al guardar en FAISS: {e}")

    def buscar_en_faiss(self, texto: str, k: int = 5):
        """
        Búsqueda FAISS local.
        En consultas laborales: varias queries + prioridad a ley_20744.
        """
        t = self.normalizar(texto)
        es_laboral = any(
            palabra in t
            for palabra in [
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
            ]
        )

        if es_laboral:
            consultas = [
                texto,
                "despido sin justa causa indemnización",
                "indemnización por antigüedad despido",
                "preaviso despido artículo ley contrato de trabajo",
            ]
        else:
            consultas = [texto]

        todos = []
        vistos = set()
        try:
            for q in consultas:
                for r in faiss_buscar_local(q, k=15):
                    clave = (r.get("documento"), (r.get("texto") or "")[:100])
                    if clave in vistos:
                        continue
                    vistos.add(clave)
                    todos.append(r)
        except Exception as e:
            print(f"Error al buscar en FAISS local: {e}")
            return []

        if not todos:
            return []

        fuentes_laborales = ("ley_20744", "ley 20744")

        if es_laboral:
            prioritarios = []
            otros = []
            for r in todos:
                doc = (r.get("documento") or "").lower()
                if any(f in doc for f in fuentes_laborales):
                    prioritarios.append(r)
                else:
                    otros.append(r)
            return (prioritarios + otros)[:k]

        return todos[:k]

    # ============================================================
    # Explicación doctrinal
    # ============================================================
    def explicar_concepto(self, texto: str) -> dict:
        antecedentes = self.buscar_en_faiss(texto)
        if antecedentes:
            return {
                "explicacion": f"Se encontraron {len(antecedentes)} antecedentes similares en FAISS.",
                "fuente": "Base FAISS local",
                "antecedentes": antecedentes,
            }

        fallos = self.buscador.buscar_fallos(consulta=texto, top_k=3)
        if fallos:
            f0 = fallos[0]
            fuente = (
                f"{f0.get('tribunal', 'Tribunal no especificado')} - "
                f"{f0.get('fecha', 'Fecha no disponible')} ({f0.get('origen')})"
            )
            return {
                "explicacion": f"Se hallaron {len(fallos)} antecedentes jurisprudenciales.",
                "fuente": fuente,
                "antecedentes": fallos,
            }

        return {
            "explicacion": "No se encontraron antecedentes documentales claros.",
            "fuente": "Sin fuente disponible",
            "antecedentes": [],
        }

    # ============================================================
    # Clasificación simple
    # ============================================================
    def _clasificar(self, texto: str) -> str:
        t = texto.lower()
        if "contrato" in t:
            return "Revisión de contrato"
        if "conflicto" in t or "despido" in t:
            return "Conflicto laboral"
        return "Consulta general"

    # ============================================================
    # Generación de informe narrativo (fallback si falla el LLM)
    # ============================================================
    def _generar_informe(self, consulta: str, fallos: list) -> str:
        informe = "⚖️ Informe Jurídico Automatizado\n\n"
        informe += f"1. Consulta recibida:\n{consulta}\n\n"

        informe += "2. Explicación doctrinal:\n"
        if fallos:
            informe += f"Se hallaron {len(fallos)} antecedentes jurisprudenciales.\n"
        else:
            informe += "No se hallaron antecedentes.\n"
        informe += "Fuente: FAISS y portal oficial\n\n"

        informe += "3. Jurisprudencia relevante:\n"
        if fallos:
            for fallo in fallos:
                informe += f"- {fallo.get('titulo', 'Sin título')} (Fuente: {fallo.get('origen', 'N/D')})\n"
        else:
            informe += "No se encontraron antecedentes.\n"

        informe += "\n4. Fallos relacionados:\n"
        informe += f"{len(fallos)} antecedentes encontrados.\n\n"
        informe += "5. Clasificación del caso:\nConflicto laboral\n\n"
        informe += "6. Recomendaciones:\nNo se generaron recomendaciones.\n\n"
        informe += (
            "7. Conclusión:\nEste informe es una aproximación automatizada basada en el "
            "contexto disponible. No reemplaza la revisión jurídica especializada.\n"
        )
        return informe

    # ============================================================
    # Lógica principal
    # ============================================================
    def responder(self, texto: str) -> dict:
        clasificacion = self._clasificar(texto)
        antecedentes_faiss = self.buscar_en_faiss(texto)
        fallos_relacionados = self.buscador.buscar_fallos(consulta=texto, top_k=5)
        normativa_relacionada = self.buscador.buscar_legislacion(consulta=texto, limit=5)

        print("\n=== NORMATIVA ===")
        print(normativa_relacionada)
        print("=================\n")

        doctrina = self.explicar_concepto(texto)
        historial = self.db.listar_memoria(limit=5)
        casos = self.db.listar_casos(limit=5)

        contexto = self.context_builder.construir_contexto(
            historial=historial,
            casos=casos,
            antecedentes_faiss=antecedentes_faiss,
            fallos=fallos_relacionados,
            normativa=normativa_relacionada,
        )

        prompt_final = LABOR_LAWYER_PROMPT.format(
            historial=contexto["historial"],
            casos=contexto["casos"],
            faiss=contexto["faiss"],
            jurisprudencia=contexto["jurisprudencia"],
            normativa=contexto["normativa"],
        ) + f"\n\n=== CONSULTA DEL USUARIO ===\n{texto}\n"

        informe = None

        print("\n=== ESTADISTICAS DE CONTEXTO ===")
        print("FAISS:", len(antecedentes_faiss))
        for a in antecedentes_faiss:
            print(" -", a.get("documento"), "|", (a.get("texto") or "")[:80])
        print("Jurisprudencia:", len(fallos_relacionados))
        print("Normativa:", len(normativa_relacionada))
        print("Longitud prompt:", len(prompt_final))
        print("================================\n")

        try:
            resp = self.llm_client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": prompt_final},
                    {"role": "user", "content": texto},
                ],
                temperature=0.2,
                max_tokens=1500,
            )
            informe = resp.choices[0].message.content
            print("\n=== RESPUESTA DEL LLM ===")
            print("Respuesta recibida correctamente")
            print("=========================\n")
        except Exception:
            import traceback
            print("\n" + "=" * 80)
            print("ERROR LLM")
            print("=" * 80)
            traceback.print_exc()
            print("=" * 80 + "\n")

        if not informe:
            informe = self._generar_informe(texto, fallos_relacionados)

        informe = ResponseFormatter.formatear_respuesta(informe or "")

        self.db.guardar_memoria(
            tipo=clasificacion,
            texto=texto,
            resultado=informe,
            fallos_relacionados=fallos_relacionados,
        )

        if clasificacion in ["Revisión de contrato", "Conflicto laboral"]:
            self.db.guardar_caso(
                tipo=clasificacion,
                texto=texto,
                normativa="Normativa aplicable pendiente de extracción.",
                jurisprudencia=json.dumps(fallos_relacionados, ensure_ascii=False),
                resultado=informe,
            )

        return {
            "consulta": texto,
            "clasificacion": clasificacion,
            "explicacion_doctrinal": doctrina["explicacion"],
            "fuente_doctrina": doctrina["fuente"],
            "fallos_relacionados": fallos_relacionados,
            "antecedentes_faiss": antecedentes_faiss,
            "informe": informe,
            "conclusion": (
                "Este informe es una aproximación automatizada basada únicamente en el contexto disponible. "
                "No reemplaza la revisión jurídica especializada."
            ),
        }