"""Descubre agentes en `agents/*/agent.yaml` y los convierte en `SubAgent` de deepagents.

Un agente nuevo se crea copiando `agents/_template/`. Este modulo no debe tocarse
para agregar agentes; si necesita cambiar para que un agente funcione, es una señal
de que ese agente pide algo fuera de lo que agent.yaml puede expresar.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from deepagents import SubAgent
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend
from deepagents.backends.protocol import BackendProtocol
from deepagents.middleware.filesystem import FilesystemPermission

from infra import llm
from infra import mcp as infra_mcp
from rag import retrieve as rag_retrieve

AGENTS_DIR = Path(__file__).resolve().parent.parent / "agents"


def _load_tool(agent_dir: Path, ref: str) -> Any:
    """Resuelve una referencia "modulo:funcion" contra los archivos del agente."""
    module_name, func_name = ref.split(":", 1)
    module_path = agent_dir / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(
        f"agents.{agent_dir.name}.{module_name}", module_path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"No se pudo cargar {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, func_name)


def _skills_dir(agent_dir: Path, skills_field: str | None) -> Path | None:
    """Carpeta de skills del agente si tiene al menos una subcarpeta con SKILL.md."""
    if not skills_field:
        return None
    skills_dir = agent_dir / skills_field
    return skills_dir if any(skills_dir.glob("*/SKILL.md")) else None


def _load_skills(agent_dir: Path, skills_field: str | None) -> list[str]:
    """Fuente de skills para deepagents: una ruta del backend virtual que contiene las
    carpetas de skills (no una ruta por skill). `skills_backend()` la monta desde disco."""
    if _skills_dir(agent_dir, skills_field) is None:
        return []
    return [f"/skills/{agent_dir.name}/"]


def skills_backend() -> CompositeBackend:
    """Backend de los agentes: archivos en el estado del run (como el default) y, en
    /skills/<agente>/, la carpeta de skills de cada agente leida desde disco.
    Solo lectura: ver SKILLS_SOLO_LECTURA."""
    rutas: dict[str, BackendProtocol] = {}
    for agent_dir in _agent_dirs():
        config = yaml.safe_load((agent_dir / "agent.yaml").read_text(encoding="utf-8")) or {}
        if skills_dir := _skills_dir(agent_dir, config.get("skills")):
            rutas[f"/skills/{agent_dir.name}/"] = FilesystemBackend(
                root_dir=skills_dir, virtual_mode=True
            )
    return CompositeBackend(default=StateBackend(), routes=rutas)


# Sin esto write_file/edit_file sobre /skills/ escribirian los archivos reales del repo.
SKILLS_SOLO_LECTURA = [
    FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny")
]


def _build_rag_tool(rag_field: dict[str, Any]) -> Callable[[str], str]:
    """Ver rag/README.md. `agent.yaml` solo declara `collection` (+ `k`
    opcional); la tool que llama a `rag.retrieve.search` la arma el loader."""
    collection = rag_field["collection"]
    k = rag_field.get("k", 4)

    def buscar_documentos(query: str) -> str:
        """Busca en la base documental de este agente y devuelve pasajes con su fuente.

        Usar para responder algo que dependa de un documento propio del dominio,
        no de conocimiento general. Cada resultado trae su `fuente`: si se cita
        en la respuesta, citar tambien esa fuente.
        """
        results = rag_retrieve.search(collection, query, k=k)
        if not results:
            return "Sin resultados."
        return "\n\n".join(f"[fuente: {r.source}]\n{r.content}" for r in results)

    return buscar_documentos


def _build_subagent(agent_dir: Path) -> SubAgent:
    config_path = agent_dir / "agent.yaml"
    config = yaml.safe_load(config_path.read_text())

    prompt_path = agent_dir / config["prompt"]
    system_prompt = prompt_path.read_text()

    tools = [_load_tool(agent_dir, ref) for ref in config.get("tools", [])]
    if rag_field := config.get("rag"):
        tools.append(_build_rag_tool(rag_field))
    if mcp_servers := config.get("mcp_servers"):
        tools.extend(infra_mcp.load_mcp_tools(mcp_servers))
    skills = _load_skills(agent_dir, config.get("skills"))
    require_approval = config.get("require_approval", [])

    subagent: SubAgent = {
        "name": config["name"],
        "description": config["description"],
        "system_prompt": system_prompt,
        "tools": tools,
    }
    # Sin model en el yaml, el subagente hereda el del orquestador (infra/llm.py).
    if "model" in config:
        subagent["model"] = config["model"]
    subagent["middleware"] = [*llm.respaldo(), llm.PodarCapturas()]
    if skills:
        subagent["skills"] = skills
    if require_approval:
        subagent["interrupt_on"] = {tool: True for tool in require_approval}
    return subagent


def load_subagents() -> list[SubAgent]:
    """Un `SubAgent` por cada `agents/<nombre>/agent.yaml`, salvo `_template`."""
    return [_build_subagent(agent_dir) for agent_dir in _agent_dirs()]


def _agent_dirs() -> list[Path]:
    return [
        d
        for d in sorted(AGENTS_DIR.iterdir())
        if d.is_dir() and not d.name.startswith("_") and (d / "agent.yaml").exists()
    ]
