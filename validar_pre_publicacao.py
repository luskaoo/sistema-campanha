"""Validação local do Anotar antes de publicar.

Execute com o Python do ambiente de desenvolvimento (Python 3, dependências
de requirements.txt, Playwright e Microsoft Edge). Não usa VPS, credenciais
de produção ou banco de dados real. O teste termina no primeiro erro.
    python validar_pre_publicacao.py
    python validar_pre_publicacao.py --full-ui
A opção --full-ui inclui fluxos adicionais de transferência e registro v2.
"""
from pathlib import Path
import argparse
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
TESTES = [
    ("test_dashboard_ui.py", ()),
    ("test_cores_revisita.py", ()),
    ("test_auditoria_registros.py", ()),
    ("test_nc_recuperacao.py", ()),
    ("test_instalar_anotar.py", ()),
    ("test_registro_inicio.py", ()),
    ("test_registros_v2.py", ()),
    ("test_rascunho_edicao.py", ()),
    ("test_rascunho_descartar.py", ()),
    ("test_registros_dias_turnos.py", ()),
    ("test_observacoes_lideranca.py", ()),
    ("test_corrigir_territorio.py", ("--browser",)),
    ("test_contato_recente.py", ()),
    ("test_nc_gestao_ui.py", ()),
    ("test_nao_em_casa.py", ("--browser",)),
]


def run(full_ui=False):
    with TemporaryDirectory(prefix="anotar-pre-publicacao-") as tmp:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        # Todos os testes criam seus próprios bancos temporários. Este caminho
        # ainda protege a produção caso alguma importação ocorra antes disso.
        env["DB_PATH"] = str(Path(tmp)/"protecao.sqlite")
        env["ANOTAR_PUBLIC_URL"] = "http://127.0.0.1"
        # Também aceita as dependências isoladas já preparadas no checkout
        # local, sem exigir instalações globais adicionais.
        local = [str(ROOT/d) for d in (".qa-card-deps",".qa-nc-python")
                 if (ROOT/d).is_dir()]
        env["PYTHONPATH"] = os.pathsep.join(
            [p for p in [env.get("PYTHONPATH"), *local] if p])
        testes = list(TESTES)
        if full_ui:
            # Cada fluxo modifica suas fichas fictícias; processos distintos garantem independência.
            testes.extend(("test_registros_v2.py",(flag,)) for flag in ("--browser","--transfer-ui","--turno-ui"))
        for i, (arquivo, flags) in enumerate(testes, 1):
            print(f"[{i}/{len(testes)}] {arquivo} {' '.join(flags)}", flush=True)
            r = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT/arquivo), *flags],
                               cwd=ROOT, env=env)
            if r.returncode:
                print(f"PUBLICAÇÃO NÃO VALIDADA: {arquivo} (código {r.returncode}).", flush=True)
                return r.returncode
        print("ANOTAR_PRE_PUBLICACAO_OK", flush=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full-ui", action="store_true", help="Inclui todos os fluxos extras da interface v2.")
    args = parser.parse_args()
    sys.exit(run(args.full_ui))
