# Compilador Hydrex (`hydrexc.py`) — Manual de Instalação e Execução

**Disciplina:** Compiladores  
**Etapa:** 3.2 – Desenvolvimento (Front-End, Back-End LLVM IR e Testes)  
**Linguagem Alvo:** Hydrex (`.hyd`)  
**Representação Intermediária:** LLVM IR (`.ll`)  

---

## 1. Arquitetura do Compilador

O compilador `hydrexc.py` foi implementado em Python 3 utilizando arquitetura de múltiplas fases sem dependências externas de bibliotecas Python:

1. **Analisador Léxico (`tokenize`):** Reconhece tokens via expressões regulares com regra de casamento mais longo (*maximal munch*), trata comentários de bloco `$& ... &$`, palavras reservadas e rastreia linhas exatas.
2. **Analisador Sintático (`Parser`):** Analisador descendente recursivo determinístico $LL(1)$ que valida a gramática da Hydrex e constrói a Árvore Sintática Abstrata (AST).
3. **Analisador Semântico (`SemanticAnalyzer`):** Gerencia pilha de tabelas de símbolos (escopos global, de rotina e de blocos), valida unicidade de declarações, mutabilidade (`var` vs `fixo`), dimensões de `lista{T, N}`, campos de `molde`, assinatura de rotinas e compatibilidade estrita de tipos.
4. **Gerador de Código Intermediário (`LLVMCodeGen`):** Traduz a AST tipada para **LLVM IR** textual e invoca o `clang` do sistema para gerar o executável nativo (`programa` no Linux ou `programa.exe` no Windows).

---

## 2. Pré-Requisitos e Instalação

Para executar o compilador, são necessários **Python 3.8+** e o **LLVM/Clang** instalados no sistema operacional.

### 2.1. Instalação no Windows (10/11)

1. Abra o **PowerShell** como Administrador e instale o Python e o LLVM via `winget`:
   ```powershell
   winget install -e --id Python.Python.3.12
   winget install -e --id LLVM.LLVM
   ```
2. Feche e reabra o terminal para atualizar a variável de ambiente `PATH`.
3. Verifique a instalação:
   ```powershell
   python --version
   clang --version
   ```

### 2.2. Instalação no Linux (Ubuntu / Debian)

1. Atualize os repositórios e instale o `python3` e o `clang`:
   ```bash
   sudo apt update
   sudo apt install -y python3 clang
   ```
2. Conceda permissão de execução ao compilador:
   ```bash
   chmod +x hydrexc.py
   ```
3. Verifique a instalação:
   ```bash
   python3 --version
   clang --version
   ```

---

## 3. Como Executar o Compilador (Linha de Comando)

O compilador atende integralmente às especificações de entrada e saída padrão (`stdin` / `stdout`):

* **Entrada (`stdin`):** Recebe o código-fonte `.hyd`.
* **Saída (`stdout`) em caso de erro:** Imprime a fase do erro (`Léxico`, `Sintático` ou `Semântico`), a linha exata da ocorrência e encerra com código de retorno `1` (sem gerar executável).
* **Saída (`stdout`) em caso de sucesso:** Imprime o código **LLVM IR** completo gerado e produz o binário executável (`programa` no Linux ou `programa.exe` no Windows, ou outro nome especificado via `-o <nome>`).

### 3.1. Comandos no Linux

```bash
# Compilar um programa válido (imprime LLVM IR e gera ./programa)
python3 hydrexc.py < exemplos/iniciante_ok.hyd

# Executar o binário gerado
./programa

# Compilar especificando nome de saída customizado
python3 hydrexc.py -o meu_teste < exemplos/avancado_ok.hyd
./meu_teste

# Testar detecção de erro (imprime erro e linha no stdout)
python3 hydrexc.py < exemplos/iniciante_erro.hyd
```

### 3.2. Comandos no Windows (CMD e PowerShell)

**No Prompt de Comando (CMD):**
```cmd
:: Compilar programa válido (imprime LLVM IR e gera programa.exe)
python hydrexc.py < exemplos\iniciante_ok.hyd

:: Executar o binário gerado
programa.exe

:: Testar detecção de erro
python hydrexc.py < exemplos\iniciante_erro.hyd
```

**No PowerShell:**
```powershell
# Compilar programa válido garantindo codificação UTF-8
Get-Content -Raw -Encoding UTF8 exemplos\iniciante_ok.hyd | python hydrexc.py

# Executar o binário gerado
.\programa.exe

# Testar detecção de erro
Get-Content -Raw -Encoding UTF8 exemplos\iniciante_erro.hyd | python hydrexc.py
```

---

## 4. Suíte de Exemplos (Sucesso e Erro)

A pasta `exemplos/` contém os 6 códigos-fonte exigidos pelos itens **3.2.d**, **3.2.e** e **3.2.f**:

| Arquivo | Nível | Resultado Esperado | Descrição do Caso de Teste |
| :--- | :--- | :--- | :--- |
| `iniciante_ok.hyd` | Iniciante (3.2.d) | **Sucesso** | Declaração de tipos básicos (`num`, `dec`, `txt`, `bit`), derivados (`molde`, `lista`), operadores aritméticos/lógicos/unários, entrada (`capturar`) e saída (`emitir`). |
| `iniciante_erro.hyd` | Iniciante (3.2.d) | **Erro Semântico (Linha 5)** | Tentativa de soma direta entre tipos incompatíveis (`num` e `dec`) sem conversão explícita via `para_dec`. |
| `intermediario_ok.hyd` | Intermediário (3.2.e) | **Sucesso** | Atribuição (`#=`), incrementos (`incr`), laço condicional (`ciclo`), laço contado (`varrer de..ate`) e estrutura condicional (`caso`/`senao`). |
| `intermediario_erro.hyd` | Intermediário (3.2.e) | **Erro Sintático (Linha 4)** | Encadeamento inválido de operadores relacionais não associativos (`x < 10 < 20`). |
| `avancado_ok.hyd` | Avançado (3.2.f) | **Sucesso** | Constante global (`fixo`), variável global (`var`), rotina com parâmetros compostos (`lista`) e escopo local isolado. |
| `avancado_erro.hyd` | Avançado (3.2.f) | **Erro Semântico (Linha 4)** | Tentativa de modificação de uma constante imutável declarada com `fixo`. |