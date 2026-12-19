"""Conta features, tools, resources e prompts a partir do código.

Importa o ``server.py`` de cada feature sem passar pelas chaves de API e com
todos os datasets locais ativados, para que as contagens não dependam do
ambiente.
Features com ``enabled=False`` aparecem na lista, mas ficam fora dos totais
de features ligadas. São esses os números que o README mostra.

Uso:
    uv run python scripts/contagens.py           # resumo
    uv run python scripts/contagens.py --tabela  # também tools por feature
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import logging
import os
import pkgutil
from dataclasses import dataclass
from pathlib import Path

# Os datasets só ficam com enabled=True quando listados em MCP_BRASIL_DATASETS,
# que é lido no import de mcp_brasil.settings. Por isso o ambiente vem antes.
_DIR_DATASETS = Path(__file__).resolve().parents[1] / "src" / "mcp_brasil" / "datasets"
os.environ["MCP_BRASIL_DATASETS"] = ",".join(
    sorted(d.name for d in _DIR_DATASETS.iterdir() if (d / "__init__.py").exists())
)

from mcp_brasil._shared.feature import FeatureMeta  # noqa: E402

GRUPOS = ("data", "datasets", "agentes")
META_TOOLS = (
    "listar_features",
    "recomendar_tools",
    "planejar_consulta",
    "executar_lote",
    "listar_datasets_disponiveis",
)


@dataclass
class Contagem:
    grupo: str
    nome: str
    ligada: bool
    tools: int
    resources: int
    prompts: int


async def contar_feature(grupo: str, nome: str) -> Contagem | None:
    modulo = importlib.import_module(f"mcp_brasil.{grupo}.{nome}")
    meta = getattr(modulo, "FEATURE_META", None)
    if not isinstance(meta, FeatureMeta):
        return None
    server = importlib.import_module(f"mcp_brasil.{grupo}.{nome}.server").mcp
    resources = len(await server.list_resources()) + len(await server.list_resource_templates())
    return Contagem(
        grupo=grupo,
        nome=nome,
        ligada=meta.enabled,
        tools=len(await server.list_tools()),
        resources=resources,
        prompts=len(await server.list_prompts()),
    )


async def contar() -> list[Contagem]:
    contagens: list[Contagem] = []
    for grupo in GRUPOS:
        pacote = importlib.import_module(f"mcp_brasil.{grupo}")
        for _, nome, is_pkg in pkgutil.iter_modules(pacote.__path__):
            if not is_pkg or nome.startswith("_"):
                continue
            contagem = await contar_feature(grupo, nome)
            if contagem is not None:
                contagens.append(contagem)
    return contagens


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tabela", action="store_true", help="mostra tools por feature")
    args = parser.parse_args()

    logging.disable(logging.CRITICAL)
    contagens = asyncio.run(contar())
    ligadas = [c for c in contagens if c.ligada]
    desligadas = [c for c in contagens if not c.ligada]

    if args.tabela:
        for c in sorted(contagens, key=lambda c: (c.grupo, c.nome)):
            estado = "" if c.ligada else "  (desligada)"
            print(f"{c.grupo:<9} {c.nome:<22} {c.tools:>3}{estado}")
        print()

    for grupo in GRUPOS:
        do_grupo = [c for c in contagens if c.grupo == grupo]
        fora = sum(1 for c in do_grupo if not c.ligada)
        print(f"{grupo}/: {len(do_grupo)} features ({fora} desligadas)")
    print(f"features ligadas: {len(ligadas)}")
    print(f"tools: {sum(c.tools for c in ligadas)} (mais {len(META_TOOLS)} meta-tools no raiz)")
    print(f"resources: {sum(c.resources for c in ligadas)}")
    print(f"prompts: {sum(c.prompts for c in ligadas)}")
    nomes = ", ".join(c.nome for c in desligadas)
    print(f"desligadas: {nomes} ({sum(c.tools for c in desligadas)} tools)")


if __name__ == "__main__":
    main()
