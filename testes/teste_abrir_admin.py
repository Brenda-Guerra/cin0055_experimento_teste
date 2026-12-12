import asyncio, sys, webbrowser
sys.path.insert(0, sys.argv[1])
abertos = []
webbrowser.open = lambda url: abertos.append(url)
src = open(sys.argv[1] + "/servidor.py", encoding="utf-8").read()
ini = src.index("# Abre /admin no navegador"); fim = src.index("async def ao_iniciar")
import logging, os
g = {"os": os, "asyncio": asyncio, "PORTA": 8080, "log": logging.getLogger()}
exec(src[ini:fim], g)
g["asyncio"].sleep = lambda t, _s=asyncio.sleep: _s(0)
asyncio.run(g["abrir_admin_no_navegador"]())
assert abertos == ["http://localhost:8080/admin"] and g["ABRIR_ADMIN"]
print("OK: abre /admin")
