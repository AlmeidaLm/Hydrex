#!/usr/bin/env python3
"""
Executor interativo e CLI da suíte de testes da linguagem Hydrex (.hyd).
Permite rodar todos os testes ou escolher um arquivo específico, exibindo:
- Em caso de erro: a linha exata destacada no código .hyd + separador + diagnóstico no IR.
- Em caso de sucesso: separador + código intermediário LLVM IR comentado com as linhas do .hyd.
"""

import os
import re
import sys
import glob
import platform
import subprocess


def exibir_contexto_erro(codigo: str, linha_erro: int, raio: int = 2):
    linhas = codigo.splitlines()
    inicio = max(1, linha_erro - raio)
    fim = min(len(linhas), linha_erro + raio)
    print("  Trecho do código-fonte (.hyd):")
    for num in range(inicio, fim + 1):
        marcador = "-->" if num == linha_erro else "   "
        print(f"  {marcador} {num:3d} | {linhas[num - 1]}")


def executar_teste(caminho_hyd: str, compilador: str, pasta_testes: str, is_windows: bool) -> bool:
    nome_arquivo = os.path.basename(caminho_hyd)
    nome_base = os.path.splitext(nome_arquivo)[0]
    bin_saida = os.path.join(pasta_testes, nome_base + (".exe" if is_windows else ""))

    print(f"\n>>> Arquivo: {nome_arquivo}")

    with open(caminho_hyd, "r", encoding="utf-8") as f:
        codigo = f.read()

    proc = subprocess.run(
        [sys.executable, compilador, "--debug-ir", "-o", bin_saida],
        input=codigo,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    if proc.returncode == 0:
        print(f"  [SUCESSO] Executável gerado: {os.path.basename(bin_saida)}")
        print("  Código intermediário LLVM IR (completo):")
        print("=======================")
        for linha in proc.stdout.strip().splitlines():
            print(f"  {linha}")
        print("=======================")
        return True
    else:
        stdout_str = proc.stdout.strip()
        stderr_str = proc.stderr.strip()

        if "=======================" in stdout_str:
            partes = stdout_str.split("=======================", 1)
            msg_erro = partes[0].strip()
            bloco_ir = partes[1].strip() if len(partes) > 1 else ""
        else:
            msg_erro = stderr_str or stdout_str
            bloco_ir = stdout_str if stderr_str and stdout_str else ""

        print("  [ERRO DE COMPILAÇÃO]")
        for linha in msg_erro.splitlines():
            print(f"    {linha}")

        # Extrai o número da linha da mensagem "Erro ... na linha X:" e mostra no .hyd
        m = re.search(r"na linha (\d+):", msg_erro)
        if m:
            linha_erro = int(m.group(1))
            exibir_contexto_erro(codigo, linha_erro)
            print(f"  Código intermediário LLVM IR (parcial até a linha {linha_erro}):")
        else:
            print("  Código intermediário LLVM IR (parcial):")

        print("=======================")
        if bloco_ir:
            for linha in bloco_ir.splitlines():
                print(f"  {linha}")
        else:
            print("  ; Nenhum código intermediário gerado devido ao erro acima.")
        print("=======================")
        return False


def main():
    pasta_script = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(pasta_script) == "testes":
        pasta_raiz = os.path.dirname(pasta_script)
        pasta_testes = pasta_script
    else:
        pasta_raiz = pasta_script
        pasta_testes = os.path.join(pasta_raiz, "testes")

    compilador = os.path.join(pasta_raiz, "hydrex.py")
    if not os.path.exists(compilador):
        print(f"[FALHA] Compilador não encontrado em: {compilador}")
        sys.exit(1)

    arquivos_hyd = sorted(glob.glob(os.path.join(pasta_testes, "*.hyd")))
    if not arquivos_hyd:
        print(f"Nenhum arquivo .hyd encontrado em: {pasta_testes}")
        sys.exit(0)

    is_windows = platform.system() == "Windows"
    selecionados: list[str] = []

    # Modo 1: Argumento via linha de comando (ex: python3 rodar-testes.py iniciante_ok.hyd)
    if len(sys.argv) > 1:
        alvo = sys.argv[1]
        if alvo.lower() in ("todos", "all", "0"):
            selecionados = arquivos_hyd
        else:
            if not alvo.endswith(".hyd"):
                alvo += ".hyd"
            caminho_alvo = os.path.join(pasta_testes, alvo)
            if not os.path.exists(caminho_alvo):
                print(f"[FALHA] Arquivo de teste não encontrado: {alvo}")
                sys.exit(1)
            selecionados = [caminho_alvo]
    else:
        # Modo 2: Menu interativo
        print("=" * 65)
        print("SUÍTE DE TESTES HYDREX")
        print("=" * 65)
        print("  [0] Executar TODOS os testes")
        for idx, arq in enumerate(arquivos_hyd, start=1):
            print(f"  [{idx}] {os.path.basename(arq)}")
        print("-" * 65)

        escolha = input("Escolha o número ou nome do teste (Enter = 0): ").strip()
        if escolha == "" or escolha == "0" or escolha.lower() == "todos":
            selecionados = arquivos_hyd
        elif escolha.isdigit() and 1 <= int(escolha) <= len(arquivos_hyd):
            selecionados = [arquivos_hyd[int(escolha) - 1]]
        else:
            nome_busca = escolha if escolha.endswith(".hyd") else escolha + ".hyd"
            caminho_busca = os.path.join(pasta_testes, nome_busca)
            if not os.path.exists(caminho_busca):
                print(f"[FALHA] Teste inválido: '{escolha}'")
                sys.exit(1)
            selecionados = [caminho_busca]

    print("\n" + "=" * 65)
    ok_count = 0
    err_count = 0
    for arq in selecionados:
        if executar_teste(arq, compilador, pasta_testes, is_windows):
            ok_count += 1
        else:
            err_count += 1

    print("\n" + "=" * 65)
    print(f"RESUMO: {ok_count} compilado(s) com sucesso | {err_count} com erro de compilação.")
    print("=" * 65)


if __name__ == "__main__":
    main()