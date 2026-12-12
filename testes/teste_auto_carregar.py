# O automático liga sozinho ao fim do carregamento do lote; npcgen.auto desliga e a escolha fica guardada.
import json, os, sys, tempfile, types
troca = tempfile.mkdtemp()
alarmes = []
def mod(nome, **kw):
    m = types.ModuleType(nome); m.__dict__.update(kw); sys.modules[nome] = m; return m
class Zone:
    def on_loading_screen_animation_finished(self): return "carregou"
mod("zone", Zone=Zone)
mod("alarms", add_alarm_real_time=lambda *a, **k: alarmes.append(a) or len(alarmes),
    cancel_alarm=lambda h: alarmes.append(("cancelou", h)))
mod("clock", interval_in_real_seconds=lambda s: s)
executados = []
cmds = mod("sims4.commands", execute=lambda c, conn: executados.append((c, conn)),
           CheatOutput=lambda c: print, Command=lambda *a, **k: (lambda f: f),
           CommandType=types.SimpleNamespace(Live=1, Cheat=2))
sims4 = mod("sims4", commands=cmds)
avisos = []
info = types.SimpleNamespace(first_name="b")
mod("services", client_manager=lambda: types.SimpleNamespace(get_first_client=lambda: types.SimpleNamespace(id=7)),
    active_sim_info=lambda: info)
src = open(sys.argv[1], encoding="utf-8").read()
src = src.replace("PASTA_TROCA =", "PASTA_TROCA = %r  #" % troca, 1)
g = {"__name__": "npcgen", "__file__": os.path.join(troca, "x", "npcgen.py")}
try:
    exec(compile(src, "npcgen.py", "exec"), g)
except ImportError as e:
    print("import faltando no falso:", e); raise
g["_notificar"] = lambda i, t, x: avisos.append(t)
cfg = os.path.join(troca, "config.json")
z = Zone()
assert z.on_loading_screen_animation_finished() == "carregou"
assert g["_ALARME"] is not None and ("death.toggle false", 7) in executados and avisos == ["npcgen ligado"]
saida = []
g["alternar_auto"](saida.append)          # desliga
assert g["_ALARME"] is None and json.load(open(cfg))["auto"] is False
z.on_loading_screen_animation_finished()  # trocar de lote / reabrir: continua desligado
assert g["_ALARME"] is None and len(avisos) == 1
g["alternar_auto"](saida.append)          # liga de novo
assert g["_ALARME"] is not None and json.load(open(cfg))["auto"] is True
z.on_loading_screen_animation_finished()
assert g["_ALARME"] is not None and len(avisos) == 2
# recarregar o script não empilha ganchos
g["_instalar_gancho_de_carregamento"]()
assert Zone.on_loading_screen_animation_finished._original.__name__ == "on_loading_screen_animation_finished"
print("OK: automático liga sozinho ao carregar o lote")
