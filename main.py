#!/usr/bin/env python3
"""Punto de entrada principal - CLI (Typer) + API Server (FastAPI).

Uso:
    python main.py run "Arquitectura microservicios"           # Ejecuta crew
    python main.py run "Tema" --pipeline full                 # Pipeline completo
    python main.py api                                        # Inicia servidor API
    python main.py health                                     # Health check
    python main.py agents list                                # Lista agentes
    python main.py mcp list                                   # Lista servidores MCP
"""
import asyncio
import json
import sys
from typing import Optional, List
from pathlib import Path

# Windows: evitar UnicodeEncodeError (cp1252) al redirigir stdout a archivo/pipe
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.syntax import Syntax
from rich import print as rprint

from src.config.settings import settings
from src.core.logging import setup_logging
from src.config.llms import llm_fast, llm_reasoning, llm_code, check_ollama_health, LLMConfig
from src.crews.flujo_principal import ejecutar_flujo, list_flows, list_pipelines
from src.crews.crew_builder import list_crew_presets, build_crew_from_config
from src.agents.registry import agent_registry, list_agent_types
from src.tasks.fabrica_tareas import list_pipelines as list_task_pipelines
from src.tools.mcp_client import mcp_client, check_mcp_servers
from src.tools.herramientas import list_available_tools
from src.api.main import create_app
from src.core.persistence import persistence

app = typer.Typer(
    name="harmonia",
    help="Harmonia · Sistema Agentes local-first (agentes que colaboran)",
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()
setup_logging()


# ============================================
# Main Commands
# ============================================
@app.command()
def run(
    tema: str = typer.Argument(..., help="Tema u objetivo para el crew"),
    pipeline: str = typer.Option("standard", "--pipeline", "-p", help="Pipeline a usar"),
    model: str = typer.Option("reasoning", "--model", "-m", help="Modelo por defecto: fast, reasoning, code"),
    use_mcp: bool = typer.Option(False, "--mcp/--no-mcp", help="Usar tools MCP (requiere Node.js/npx)"),
    verbose: bool = typer.Option(True, "--verbose/--quiet", help="Output verboso"),
    save_output: bool = typer.Option(True, "--save/--no-save", help="Guardar outputs en archivos"),
    config_file: str = typer.Option("", "--config", "-c", help="Archivo JSON con config extra"),
):
    """Ejecuta un crew completo con el tema dado."""
    console.print(Panel.fit(
        f"[*] [bold cyan]Iniciando crew[/bold cyan]\n"
        f"Tema: [yellow]{tema}[/yellow]\n"
        f"Pipeline: [green]{pipeline}[/green] | Modelo: [blue]{model}[/blue]",
        border_style="green",
    ))

    # Cargar config extra si existe
    extra_config = {}
    if config_file and Path(config_file).exists():
        extra_config = json.loads(Path(config_file).read_text())

    # Validar pipeline
    if pipeline not in list_task_pipelines():
        console.print(f"[red]❌ Pipeline '{pipeline}' no existe[/red]")
        console.print(f"Disponibles: {', '.join(list_task_pipelines().keys())}")
        raise typer.Exit(1)

    # Config para el flow (pipeline va como parámetro, no en config)
    flow_config = {
        "agent_models": {k: model for k in ["investigador", "redactor", "revisor_codigo", "planificador", "arquitecto", "tester"]},
        "use_mcp": use_mcp,
        "verbose": verbose,
        **extra_config,
    }

    # Ejecutar con barra de progreso
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Ejecutando crew...", total=None)

        try:
            result = ejecutar_flujo(tema, pipeline=pipeline, config=flow_config)
            progress.update(task, description="✅ Completado")

            # Mostrar resultado
            console.print(Panel.fit(
                f"[bold green]Crew completado exitosamente[/bold green]\n\n"
                f"[bold]Crew ID:[/bold] {result.get('crew_id')}\n"
                f"[bold]Pipeline:[/bold] {result.get('pipeline')}\n"
                f"[bold]Duración:[/bold] {result.get('metrics', {}).get('duration_seconds', 0):.1f}s\n\n"
                f"[bold]Resultado:[/bold]\n{result.get('resultado', 'Sin output')[:1000]}",
                border_style="green",
            ))

            if save_output and result.get('metrics'):
                console.print(f"[dim]Outputs guardados en ./outputs/[/dim]")

        except Exception as e:
            progress.update(task, description="❌ Error")
            console.print(Panel.fit(
                f"[bold red]Error ejecutando crew:[/bold red]\n{str(e)}",
                border_style="red",
            ))
            raise typer.Exit(1)


@app.command()
def api(
    host: str = typer.Option(
        "",
        "--host",
        help="Host (vacío = API_HOST/.env; por defecto 127.0.0.1). "
        "Usa 0.0.0.0 solo para LAN/Docker.",
    ),
    port: int = typer.Option(8000, "--port", help="Puerto para el servidor"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload en desarrollo"),
):
    """Inicia el servidor API REST + WebSocket."""
    host = host or settings.api_host
    console.print(Panel.fit(
        f"[*] [bold cyan]Iniciando Harmonia API[/bold cyan]\n"
        f"Host: [yellow]{host}[/yellow] | Puerto: [green]{port}[/green]",
        border_style="blue",
    ))

    import uvicorn
    api_app = create_app()
    uvicorn.run(api_app, host=host, port=port, reload=reload)


@app.command()
def health():
    """Verifica salud del sistema (Ollama, MCP, BD)."""
    console.print("[yellow][*] Verificando sistema...[/yellow]\n")

    # Ollama
    console.print("[bold]Ollama:[/bold]")
    ollama_health = check_ollama_health()
    for model, status in ollama_health.items():
        icon = "[OK]" if status["status"] == "healthy" else "[ERROR]"
        console.print(f"  {icon} {model}: {status['status']}")
        if "error" in status:
            console.print(f"    [red]Error: {status['error']}[/red]")

    console.print()

    # MCP
    console.print("[bold]MCP Servers:[/bold]")
    mcp_health = check_mcp_servers(start_missing=True)
    for server, connected in mcp_health.items():
        icon = "[OK]" if connected else "[ERROR]"
        console.print(f"  {icon} {server}: {'connected' if connected else 'disconnected'}")

    console.print()

    # Database
    console.print("[bold]Database:[/bold]")
    try:
        stats = asyncio.run(persistence.get_stats())
        console.print(f"  [OK] Connected (SQLite)")
        console.print(f"  Total crews: {stats.get('total_crews', 0)}")
        console.print(f"  Completed: {stats.get('completed_crews', 0)}")
        console.print(f"  Failed: {stats.get('failed_crews', 0)}")
    except Exception as e:
        console.print(f"  [ERROR] Error: {e}")


# ============================================
# Agents Subcommands
# ============================================
agents_app = typer.Typer(help="Gestión de agentes")
app.add_typer(agents_app, name="agents")


@agents_app.command("list")
def agents_list():
    """Lista tipos de agentes disponibles."""
    types = list_agent_types()

    table = Table(title="Tipos de Agentes Disponibles")
    table.add_column("Key", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Role", style="yellow")
    table.add_column("Default Model", style="blue")
    table.add_column("Tags", style="magenta")

    for key, info in types.items():
        table.add_row(
            key,
            info["name"],
            info["role"],
            info["default_model"],
            ", ".join(info["tags"]),
        )

    console.print(table)


@agents_app.command("instances")
def agents_instances():
    """Lista instancias de agentes creadas."""
    instances = agent_registry.list_instances()

    if not instances:
        console.print("[yellow]No hay instancias creadas[/yellow]")
        return

    table = Table(title="Instancias de Agentes")
    table.add_column("Instance ID", style="cyan")
    table.add_column("Type", style="green")
    table.add_column("Role", style="yellow")
    table.add_column("Model", style="blue")
    table.add_column("Tools", style="magenta")

    for inst in instances:
        table.add_row(
            inst["instance_id"],
            inst["factory_key"],
            inst["agent_role"],
            inst["params"].get("modelo", "unknown"),
            ", ".join([t.name for t in inst["params"].get("herramientas", [])]) or "none",
        )

    console.print(table)


@agents_app.command("create")
def agents_create(
    agent_type: str = typer.Argument(..., help="Tipo de agente"),
    instance_id: str = typer.Option("", "--id", help="ID personalizado"),
    model: str = typer.Option("reasoning", "--model", "-m", help="Modelo a usar"),
):
    """Crea una instancia de agente."""
    try:
        factory = agent_registry.get_agent_factory(agent_type)
        kwargs = {"modelo": model}
        iid = instance_id or f"{agent_type}_{len(agent_registry._instances)}"
        agent = agent_registry.create_agent(agent_type, iid, **kwargs)
        console.print(f"[green]✅ Agente creado: {iid} ({agent.role})[/green]")
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")
        raise typer.Exit(1)


# ============================================
# Tasks Subcommands
# ============================================
tasks_app = typer.Typer(help="Gestión de tareas y pipelines")
app.add_typer(tasks_app, name="tasks")


@tasks_app.command("pipelines")
def tasks_pipelines():
    """Lista pipelines disponibles."""
    pipelines = list_task_pipelines()

    table = Table(title="Pipelines Disponibles")
    table.add_column("Name", style="cyan")
    table.add_column("Steps", style="green")
    table.add_column("Agents", style="yellow")
    table.add_column("Tasks", style="blue")

    for name, info in pipelines.items():
        table.add_row(
            name,
            str(info["steps"]),
            ", ".join(info["agents"]),
            ", ".join(info["tasks"]),
        )

    console.print(table)


@tasks_app.command("specs")
def tasks_specs():
    """Lista especificaciones de tareas base."""
    from src.tasks.fabrica_tareas import _TASK_SPECS

    table = Table(title="Task Specs Base")
    table.add_column("Name", style="cyan")
    table.add_column("Agent Role", style="green")
    table.add_column("Priority", style="yellow")
    table.add_column("Tags", style="magenta")

    for key, spec in _TASK_SPECS.items():
        table.add_row(
            key,
            spec.agent_role,
            spec.priority.value,
            ", ".join(spec.tags),
        )

    console.print(table)


# ============================================
# MCP Subcommands
# ============================================
mcp_app = typer.Typer(help="Gestión de servidores MCP")
app.add_typer(mcp_app, name="mcp")


@mcp_app.command("list")
def mcp_list():
    """Lista servidores MCP registrados."""
    servers = mcp_client.list_servers()

    table = Table(title="Servidores MCP")
    table.add_column("Name", style="cyan")
    table.add_column("Command", style="green")
    table.add_column("Enabled", style="yellow")
    table.add_column("Connected", style="blue")

    for s in servers:
        connected = mcp_client.is_connected(s.name)
        table.add_row(
            s.name,
            f"{s.command} {' '.join(s.args)}",
            "✅" if s.enabled else "❌",
            "[OK]" if connected else "[ERROR]",
        )

    console.print(table)


@mcp_app.command("start")
def mcp_start(server: str = typer.Argument(..., help="Nombre del servidor")):
    """Inicia un servidor MCP."""
    try:
        success = mcp_client.start_server(server)
        if success:
            console.print(f"[green]✅ Servidor '{server}' iniciado[/green]")
        else:
            console.print(f"[yellow]⚠️ Servidor '{server}' no se pudo iniciar[/yellow]")
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")
        raise typer.Exit(1)


@mcp_app.command("stop")
def mcp_stop(server: str = typer.Argument(..., help="Nombre del servidor")):
    """Detiene un servidor MCP."""
    mcp_client.stop_server(server)
    console.print(f"[green]✅ Servidor '{server}' detenido[/green]")


@mcp_app.command("tools")
def mcp_tools(server: str = typer.Option("", "--server", "-s", help="Servidor específico")):
    """Lista tools descubiertas en servidores MCP."""
    from src.tools.mcp_tools import discover_mcp_tools

    tools = discover_mcp_tools(server if server else None)

    for srv, tool_list in tools.items():
        console.print(f"\n[bold cyan]{srv}[/bold cyan]")
        for t in tool_list:
            console.print(f"  • {t['name']}: {t['description'][:80]}...")


@mcp_app.command("call")
def mcp_call(
    server: str = typer.Argument(..., help="Servidor MCP"),
    tool: str = typer.Argument(..., help="Nombre de la tool"),
    args: str = typer.Argument("{}", help="Argumentos JSON"),
):
    """Llama a una tool MCP directamente."""
    try:
        arguments = json.loads(args)
        result = mcp_client.call_tool(server, tool, arguments)
        console.print(Syntax(json.dumps(result, indent=2, ensure_ascii=False), "json"))
    except json.JSONDecodeError:
        console.print("[red]❌ Argumentos JSON inválidos[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")
        raise typer.Exit(1)


# ============================================
# Tools Subcommands
# ============================================
tools_app = typer.Typer(help="Herramientas locales")
app.add_typer(tools_app, name="tools")


@tools_app.command("list")
def tools_list(category: str = typer.Option("", "--category", "-c", help="Filtrar por categoría")):
    """Lista tools locales disponibles."""
    tools = list_available_tools(category if category else None)

    table = Table(title=f"Tools Locales{f' ({category})' if category else ''}")
    table.add_column("Name", style="cyan")
    table.add_column("Category", style="green")
    table.add_column("Description", style="yellow")

    for t in tools:
        table.add_row(t["name"], t["category"], t["description"])

    console.print(table)


# ============================================
# Config Subcommands
# ============================================
config_app = typer.Typer(help="Configuración del sistema")
app.add_typer(config_app, name="config")


@config_app.command("show")
def config_show():
    """Muestra configuración actual."""
    console.print(Panel.fit(
        f"[bold]Ollama:[/bold]\n"
        f"  Base URL: {settings.ollama_base_url}\n"
        f"  Fast Model: {settings.ollama_fast_model}\n"
        f"  Reasoning Model: {settings.ollama_reasoning_model}\n"
        f"  Code Model: {settings.ollama_code_model}\n\n"
        f"[bold]API:[/bold]\n"
        f"  Host: {settings.api_host}:{settings.api_port}\n\n"
        f"[bold]Database:[/bold]\n"
        f"  URL: {settings.database_url}\n\n"
        f"[bold]MCP:[/bold]\n"
        f"  Filesystem: {settings.mcp_filesystem_enabled}\n"
        f"  Git: {settings.mcp_git_enabled}\n"
        f"  SQLite: {settings.mcp_sqlite_enabled}\n"
        f"  HTTP: {settings.mcp_http_enabled}\n"
        f"  Docker: {settings.mcp_docker_enabled}",
        title="Configuración Actual",
        border_style="blue",
    ))


@config_app.command("models")
def config_models():
    """Lista modelos configurados en LLMConfig."""
    models = LLMConfig.list_models()

    table = Table(title="Modelos Configurados")
    table.add_column("Key", style="cyan")
    table.add_column("Model", style="green")
    table.add_column("Description", style="yellow")

    for key, info in models.items():
        table.add_row(key, info["model"], info["description"])

    console.print(table)


# ============================================
# DB Subcommands
# ============================================
db_app = typer.Typer(help="Base de datos")
app.add_typer(db_app, name="db")


@db_app.command("stats")
def db_stats():
    """Estadísticas de la base de datos."""
    stats = asyncio.run(persistence.get_stats())

    console.print(Panel.fit(
        f"Total Crews: {stats.get('total_crews', 0)}\n"
        f"Completed: {stats.get('completed_crews', 0)}\n"
        f"Failed: {stats.get('failed_crews', 0)}\n"
        f"Avg Duration: {stats.get('avg_duration_seconds', 0):.1f}s\n"
        f"Agent Executions: {stats.get('total_agent_executions', 0)}\n"
        f"Tool Calls: {stats.get('total_tool_calls', 0)}",
        title="Database Stats",
        border_style="green",
    ))


@db_app.command("init")
def db_init():
    """Inicializa tablas de base de datos (create_all, sin migraciones)."""
    asyncio.run(persistence.init_db())
    console.print("[green]✅ Base de datos inicializada[/green]")


def _alembic_config():
    from alembic.config import Config

    root = Path(__file__).parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    return cfg


@db_app.command("upgrade")
def db_upgrade(revision: str = typer.Argument("head", help="Revisión destino (default: head)")):
    """Aplica migraciones Alembic."""
    from alembic import command

    command.upgrade(_alembic_config(), revision)
    console.print(f"[green]✅ Migraciones aplicadas hasta: {revision}[/green]")


@db_app.command("revision")
def db_revision(
    message: str = typer.Option(..., "--message", "-m", help="Descripción de la migración"),
):
    """Crea migración autogenerada comparando modelos vs BD."""
    from alembic import command

    command.revision(_alembic_config(), message=message, autogenerate=True)
    console.print("[green]✅ Revisión creada en migrations/versions/[/green]")


@db_app.command("stamp")
def db_stamp(revision: str = typer.Argument("head", help="Revisión a marcar")):
    """Marca la BD como si ya estuviera en 'revision' (sin ejecutar SQL)."""
    from alembic import command

    command.stamp(_alembic_config(), revision)
    console.print(f"[green]✅ BD marcada en revisión: {revision}[/green]")


@db_app.command("current")
def db_current():
    """Muestra la revisión Alembic actual."""
    from alembic import command

    command.current(_alembic_config())


@db_app.command("archive")
def db_archive(
    days: int = typer.Option(30, "--days", "-d", help="Archivar completadas de más de N días"),
):
    """Archiva a JSONL y elimina ejecuciones antiguas (crew+agentes+tools)."""
    if days < 1:
        console.print("[red]❌ --days debe ser >= 1[/red]")
        raise typer.Exit(1)

    result = asyncio.run(persistence.archive_executions(older_than_days=days))
    console.print(
        f"[green]✅ Archivadas {result['archived']} ejecuciones → {result['file']}[/green]"
    )


# ============================================
# Entry Point
# ============================================
if __name__ == "__main__":
    app()