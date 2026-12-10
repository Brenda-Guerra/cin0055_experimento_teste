"""Link público para a página: um túnel gratuito do Cloudflare (sem conta).

Precisa do programa cloudflared. No Windows:
    winget install --id Cloudflare.cloudflared
(ou baixe em https://github.com/cloudflare/cloudflared/releases e ponha o
caminho do .exe em CLOUDFLARED no .env). O link muda a cada vez que o
servidor inicia.
"""
import asyncio
import logging
import os
import re
import shutil
import socket

log = logging.getLogger("tunel")
LINK = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def ip_local() -> str:
    """IP do computador na rede local (para o link sem túnel)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class Tunel:
    def __init__(self, porta: int):
        self.porta = porta
        self.link: str | None = None
        self.erro: str | None = None
        self._proc = None

    def programa(self) -> str | None:
        return os.getenv("CLOUDFLARED") or shutil.which("cloudflared")

    async def abrir(self) -> None:
        if os.getenv("TUNEL", "1") == "0":
            self.erro = "túnel desligado (TUNEL=0)"
            return
        exe = self.programa()
        if not exe:
            self.erro = "cloudflared não instalado (winget install --id Cloudflare.cloudflared)"
            log.warning("Sem link público: %s", self.erro)
            return
        try:
            self._proc = await asyncio.create_subprocess_exec(
                exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{self.porta}",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except OSError as e:
            self.erro = f"não consegui abrir o cloudflared: {e}"
            log.warning(self.erro)
            return
        asyncio.create_task(self._ler())

    async def _ler(self) -> None:
        while self._proc and self._proc.stdout:
            linha = await self._proc.stdout.readline()
            if not linha:
                break
            texto = linha.decode(errors="ignore")
            achado = LINK.search(texto)
            if achado and not self.link:
                self.link = achado.group(0)
                log.info("Link público da página: %s", self.link)
        if not self.link:
            self.erro = "o cloudflared fechou sem dar um link (internet? firewall?)"
            log.warning(self.erro)

    async def fechar(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), 5)
            except asyncio.TimeoutError:
                self._proc.kill()
