"""Excepciones tipadas del sistema - Jerarquía clara para manejo de errores.

Principio: Cada capa tiene sus excepciones específicas, facilitan debugging y handling.
"""


class SistemaAgentesError(Exception):
    """Excepción base del sistema - Todas las excepciones heredan de esta."""
    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            return f"{self.message} | Details: {self.details}"
        return self.message


# ============================================
# Configuration Errors
# ============================================
class ConfigurationError(SistemaAgentesError):
    """Error en configuración del sistema (settings, .env, validaciones)."""
    pass


class ModelConfigurationError(ConfigurationError):
    """Error específico en configuración de modelos LLM."""
    pass


# ============================================
# Model Errors
# ============================================
class ModelError(SistemaAgentesError):
    """Error en interacción con modelos LLM (Ollama, timeouts, respuestas)."""
    pass


class ModelTimeoutError(ModelError):
    """Timeout al llamar a modelo LLM."""
    pass


class ModelUnavailableError(ModelError):
    """Modelo no disponible en Ollama (no descargado, nombre incorrecto)."""
    pass


class ModelResponseError(ModelError):
    """Respuesta inválida o inesperada del modelo."""
    pass


# ============================================
# Tool Errors
# ============================================
class ToolError(SistemaAgentesError):
    """Error en ejecución de herramientas (@tool functions)."""
    pass


class ToolExecutionError(ToolError):
    """Error durante ejecución de la herramienta (excepción en código Python)."""
    pass


class ToolValidationError(ToolError):
    """Error de validación de parámetros de entrada/salida."""
    pass


class ToolNotFoundError(ToolError):
    """Herramienta solicitada no existe o no está registrada."""
    pass


# ============================================
# MCP Errors
# ============================================
class MCPError(SistemaAgentesError):
    """Error en protocolo MCP (conexión, descubrimiento, llamada)."""
    pass


class MCPConnectionError(MCPError):
    """No se puede conectar al servidor MCP."""
    pass


class MCPToolDiscoveryError(MCPError):
    """Error descubriendo tools del servidor MCP."""
    pass


class MCPToolCallError(MCPError):
    """Error llamando a tool MCP remoto."""
    pass


# ============================================
# Persistence Errors
# ============================================
class PersistenceError(SistemaAgentesError):
    """Error en capa de persistencia (SQLite, migraciones, queries)."""
    pass


class DatabaseConnectionError(PersistenceError):
    """Error conectando a base de datos."""
    pass


class MigrationError(PersistenceError):
    """Error en migraciones Alembic."""
    pass


class RecordNotFoundError(PersistenceError):
    """Registro no encontrado en BD."""
    pass


# ============================================
# Agent Errors
# ============================================
class AgentError(SistemaAgentesError):
    """Error en agentes (creación, configuración, ejecución)."""
    pass


class AgentCreationError(AgentError):
    """Error instanciando agente (parámetros inválidos, modelo no disponible)."""
    pass


class AgentExecutionError(AgentError):
    """Error durante ejecución del agente (loop, delegación, herramientas)."""
    pass


class AgentNotFoundError(AgentError):
    """Agente no registrado en el registry."""
    pass


# ============================================
# Task Errors
# ============================================
class TaskError(SistemaAgentesError):
    """Error en tareas (creación, validación, ejecución)."""
    pass


class TaskCreationError(TaskError):
    """Error creando tarea (dependencias circulares, agente no asignado)."""
    pass


class TaskExecutionError(TaskError):
    """Error durante ejecución de tarea (timeout, output inválido)."""
    pass


class TaskDependencyError(TaskError):
    """Error en dependencias entre tareas (ciclos, tarea previa fallida)."""
    pass


# ============================================
# Crew Errors
# ============================================
class CrewError(SistemaAgentesError):
    """Error en crews (ensamblaje, ejecución, flujo)."""
    pass


class CrewAssemblyError(CrewError):
    """Error armando el crew (agentes/tareas incompatibles)."""
    pass


class CrewExecutionError(CrewError):
    """Error durante ejecución del crew."""
    pass


class CrewFlowError(CrewError):
    """Error en CrewAI Flow (transiciones, estado)."""
    pass