# backend/core/razonamiento/motor.py
# Compatibilidad: todo el razonamiento pasa por LaborLawyerAgent.

from backend.core.container import container


def razonamiento_juridico(consulta: str):
    """
    Procesa una consulta jurídica usando el agente unificado.
    Se mantiene esta función por si alguna ruta o import antiguo la usa.
    """
    resultado = container.agent.responder(consulta)
    return {
        "tipo": resultado.get("clasificacion", "consulta"),
        "respuesta": resultado,
        "detalle": "Procesado por LaborLawyerAgent.",
    }