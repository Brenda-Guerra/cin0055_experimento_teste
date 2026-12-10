"""Empacota e instala o mod do jogo (pasta mod-npcgen/) ao iniciar o servidor."""
import importlib.util
import logging
import os
from pathlib import Path

log = logging.getLogger("mod")


def preparar_mod() -> tuple[str, str | None]:
    """Empacota e instala o mod se o npcgen.py mudou. Devolve (situação, pasta
    de troca achada ou None). Uma falha aqui não impede o servidor de subir."""
    if os.getenv("EMPACOTAR_MOD", "1") == "0":
        return "empacotamento automático desligado (EMPACOTAR_MOD=0)", None
    caminho = Path(__file__).resolve().parent / "mod-npcgen" / "empacotar.py"
    try:
        spec = importlib.util.spec_from_file_location("empacotar", caminho)
        emp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(emp)
        r = emp.empacotar(os.getenv("SIMS_MODS") or None, os.getenv("PYTHON37") or None)
    except Exception as e:  # inclui ErroEmpacotar e arquivo ausente
        log.warning("Mod NÃO foi empacotado: %s", e)
        return f"⚠️ não consegui atualizar o mod: {e}", None
    if not r.mudou:
        log.info("Mod já estava atualizado (%s).", r.ts4script)
        return "mod já estava atualizado", str(r.troca)
    if not r.compilado_com:
        log.warning("Mod instalado SEM compilar: falta o Python 3.7 (o jogo não vai carregá-lo).")
        return "⚠️ mod instalado SEM compilar: falta o Python 3.7 (ponha o caminho em PYTHON37)", str(r.troca)
    log.info("Mod atualizado em %s (compilado com %s).", r.ts4script, r.compilado_com)
    return "mod ATUALIZADO agora: reinicie o jogo para ele valer", str(r.troca)
