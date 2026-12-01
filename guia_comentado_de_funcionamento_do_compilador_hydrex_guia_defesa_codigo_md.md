# Guia Técnico Comentado: Arquitetura e Funcionamento do Compilador Hydrex (`hydrexc.py`)

Este documento serve como guia de estudo e consulta rápida para a apresentação da **Etapa 3.2 (Desenvolvimento)**, explicando como cada módulo do compilador opera internamente, quais estruturas de dados são utilizadas e como os erros são detectados com precisão de linha.

---

## Visão Geral do Pipeline de Compilação

O compilador `hydrexc.py` segue a arquitetura clássica de **Front-End** (análise) e **Back-End** (síntese), operando em memória até a geração do código intermediário **LLVM IR**:

```text
Código Fonte (.hyd) via stdin
        │
        ▼
[ 1. Analisador Léxico (tokenize) ]       ──► Erro Léxico + Linha
        │  Lista de Tokens
        ▼
[ 2. Analisador Sintático (Parser LL(1)) ] ──► Erro Sintático + Linha
        │  Árvore Sintática Abstrata (AST)
        ▼
[ 3. Analisador Semântico ]                ──► Erro Semântico + Linha
        │  AST Validada e Tipada + Tabela de Moldes
        ▼
[ 4. Gerador de Código (LLVMCodeGen) ]     ──► Código Intermediário (.ll)
        │
        ▼
[ 5. Clang (LLVM Back-End Nativo) ]        ──► Executável (programa / programa.exe)
```

---

## Etapa 1: Analisador Léxico (`tokenize`)

### O que faz?
Transforma a string bruta do código-fonte em uma sequência linear de objetos `Token(tipo, valor, linha)`, descartando espaços e comentários `$& ... &$`.

### Como funciona no código (comentado):
```python
def tokenize(codigo: str) -> List[Token]:
    tokens: List[Token] = []
    pos = 0      # Cursor atual na string de entrada
    linha = 1    # Contador de linhas para reporte de erros
    n = len(codigo)

    while pos < n:
        ch = codigo[pos]

        # 1. Ignora espaços horizontais
        if ch in " \t\r":
            pos += 1
            continue

        # 2. Incrementa contador de linha a cada quebra
        if ch == "\n":
            linha += 1
            pos += 1
            continue

        # 3. Tratamento de comentários de bloco ($& ... &$)
        if codigo.startswith("$&", pos):
            linha_inicio = linha
            fim = codigo.find("&$", pos + 2)
            if fim == -1:
                # Se chegar ao EOF sem fechar, aponta a linha onde o comentário abriu
                raise HydrexError("Léxico", linha_inicio, "Comentário '$&' não fechado antes do fim do arquivo.")
            bloco_coment = codigo[pos:fim + 2]
            linha += bloco_coment.count("\n") # Soma quebras de linha internas ao comentário
            pos = fim + 2
            continue

        # 4. Casamento mais longo (Maximal Munch) via Regex compilada
        match = MASTER_REGEX.match(codigo, pos)
        if not match:
            raise HydrexError("Léxico", linha, f"Caractere ou sequência inválida: '{codigo[pos]}'")

        tipo = match.lastgroup
        valor = match.group(tipo)

        # 5. Promoção de Identificador para Palavra Reservada
        if tipo == "ID" and valor in KEYWORDS:
            tipo = valor.upper()

        tokens.append(Token(tipo, valor, linha))
        pos = match.end()

    tokens.append(Token("EOF", "", linha))
    return tokens
```

### Pontos-chave para explicar ao professor:
* **Ordem das Expressões Regulares (`TOKEN_SPECS`):** `DEC_LIT` (`[0-9]+\.[0-9]+`) vem **antes** de `INT_LIT` (`[0-9]+`), e `ASSIGN` (`#=`) vem **antes** de `HASH` (`#`). Isso garante que o regex sempre faça o **casamento mais longo**, evitando que `3.14` seja lido como `3`, `.` e `14`, ou que `#=` seja quebrado em `#` e `=`.
* **Rastreamento de Linhas:** Mesmo dentro de comentários multilinha `$& ... &$`, o compilador conta quantos `\n` existem (`bloco_coment.count("\n")`) para que erros nas linhas seguintes apontem o número correto.

---

## Etapa 2: Árvore Sintática Abstrata (AST) e Analisador Sintático (`Parser`)

### O que faz?
Verifica se a sequência de tokens obedece à gramática livre de contexto da Hydrex e constrói a **AST** usando `dataclasses` (ex: `DeclRotina`, `Atribuicao`, `BinOp`, `Varrer`).

### Técnica Utilizada: Descendente Recursivo $LL(1)$
Cada regra da gramática EBNF corresponde a um método `parse_<regra>()` na classe `Parser`. Como toda sentença na Hydrex começa com uma palavra-chave única (`var`, `fixo`, `caso`, `ciclo`, `varrer`, `capturar`, `emitir`, `exec`, `devolver`, `incr`, `decr`) ou um identificador (`ID` seguido de `#=`), o parser decide qual caminho seguir olhando apenas **1 token à frente** (`self.atual()`).

### Como funciona a precedência de operadores (comentado):
A precedência é implementada em **cascata de métodos** — quanto mais profundo o método na pilha de chamadas, **maior a precedência** do operador:

```python
# Nível 8 (Menor precedência): Disjunção lógica ('ou')
def parse_ou(self) -> Any:
    node = self.parse_e() # Chama o nível 7 primeiro
    while self.atual().tipo == "OU":
        op = self.consumir("OU")
        dir_node = self.parse_e()
        node = BinOp("ou", node, dir_node, op.linha) # Associatividade à esquerda (laço while)
    return node

# Nível 6: Relacionais ('=?', '!=?', '<', '>', '<=', '>=') - NÃO ASSOCIATIVOS
def parse_rel(self) -> Any:
    node = self.parse_add()
    if self.atual().tipo in ("EQ", "NEQ", "LT", "GT", "LE", "GE"): # 'if' em vez de 'while'
        op = self.consumir(self.atual().tipo)
        dir_node = self.parse_add()
        if self.atual().tipo in ("EQ", "NEQ", "LT", "GT", "LE", "GE"):
            raise HydrexError("Sintático", self.atual().linha, "Operadores relacionais são não associativos...")
        node = BinOp(op.valor, node, dir_node, op.linha)
    return node

# Nível 3: Exponenciação ('^') - ASSOCIATIVA À DIREITA
def parse_pot(self) -> Any:
    node = self.parse_un()
    if self.atual().tipo == "POW":
        op = self.consumir("POW")
        dir_node = self.parse_pot() # Chamada recursiva à direita garante 2 ^ 3 ^ 2 = 2 ^ (3 ^ 2)
        node = BinOp("^", node, dir_node, op.linha)
    return node
```

### Pontos-chave para explicar ao professor:
* **Associatividade na prática:** Operadores associativos à esquerda (`+`, `-`, `*`, `/`, `e`, `ou`) usam laço `while`; a exponenciação (`^`), associativa à direita, usa recursão (`self.parse_pot()`); operadores relacionais usam `if` e bloqueiam encadeamentos como `a < b < c`.
* **Desambiguação de `alvo`:** O método `parse_alvo()` lê um `ID` e entra em um `while self.atual().tipo in ("HASH", "AT")`, permitindo encadeamento arbitrário como `lote#0@valor` ou matrizes `m#i#j`.

---

## Etapa 3: Analisador Semântico (`SemanticAnalyzer`)

### O que faz?
Garante que o programa faz sentido lógico e respeita o sistema de tipos estático antes da geração de código. Opera em **duas passadas** sobre a AST.

### Como funciona no código (comentado):
```python
class SemanticAnalyzer:
    def __init__(self):
        # Pilha de escopos: índice 0 é o escopo global; novos dicionários são empilhados em rotinas e blocos
        self.escopos: List[Dict[str, Simbolo]] = [{}]
        self.moldes: Dict[str, Dict[str, Tuple[int, TipoNo]]] = {} # Mapa: NomeMolde -> {campo: (índice, Tipo)}
        self.rotinas: Dict[str, DeclRotina] = {}                   # Mapa: NomeRotina -> Nó da AST
```

#### As Duas Passadas:
1. **1ª Passada (Assinaturas e Tipos Compostos):**
   * Registra todos os `molde` e todas as `rotina` antes de analisar os corpos das funções. Isso permite que uma rotina chame outra declarada mais abaixo no arquivo (ou faça chamadas recursivas) sem erro de "identificador não declarado".
   * Valida a existência obrigatória de `rotina principal || -> vazio`.
2. **2ª Passada (Escopos, Mutabilidade e Tipagem):**
   * **Controle de Escopo:** Ao entrar em uma `rotina`, `caso`, `senao`, `ciclo` ou `varrer`, chama `self.entrar_escopo()` (empilha um novo dicionário); ao sair, chama `self.sair_escopo()`. A busca (`self.buscar`) percorre a pilha do topo para a base (`reversed(self.escopos)`), permitindo sombreamento (*shadowing*) de variáveis globais por locais.
   * **Mutabilidade (`fixo` vs `var`):** Cada `Simbolo` possui a flag booleana `mutavel`. Se uma sentença `Atribuicao`, `Incremento` ou `Capturar` tentar alterar um símbolo com `mutavel == False`, dispara `Erro Semântico`.
   * **Tipagem Estrita:** `inferir_expr()` calcula o `TipoNo` de baixo para cima na AST e anota o tipo diretamente no nó (`expr.tipo_inferido`), facilitando o trabalho do gerador LLVM IR.

---

## Etapa 4: Gerador de Código Intermediário (`LLVMCodeGen`)

### O que faz?
Percorre a AST tipada e emite instruções em **LLVM IR** (formato SSA — *Static Single Assignment*), gerenciando registradores virtuais (`%r1`, `%r2`...), rótulos de desvio (`caso_then_1`, `ciclo_cond_2`...) e alocação de memória.

### Como funciona no código (comentado):

#### 1. Variáveis em Memória (`alloca`, `load`, `store`)
Em LLVM IR, registradores virtuais (`%r1`) são imutáveis (SSA). Para suportar variáveis mutáveis da Hydrex (`var x : num.`), o gerador aloca espaço na pilha (*stack frame*) da função:
```python
# Declaração: var x : num.
%r1 = alloca i64                  ; Reserva 8 bytes na pilha e guarda o ponteiro em %r1
store i64 0, ptr %r1              ; Inicializa com 0

# Leitura: x + 1
%r2 = load i64, ptr %r1           ; Carrega o valor atual da memória para o registrador %r2
%r3 = add i64 %r2, 1              ; Soma 1

# Escrita: x #= x + 1.
store i64 %r3, ptr %r1            ; Grava o novo valor de volta no endereço %r1
```

#### 2. Cálculo de Endereços em Vetores e Moldes (`getelementptr`)
Para acessar `lote#i@valor`, o método `gerar_ptr_alvo()` encadeia instruções `getelementptr` (GEP), que calculam deslocamentos de ponteiros com segurança de tipos:
```llvm
; 1. Calcula endereço do elemento 'i' no vetor [10 x %Amostra]
%r1 = getelementptr inbounds [10 x %Amostra], ptr %lote, i64 0, i64 %idx_i

; 2. Calcula endereço do campo 1 ('valor') dentro da struct %Amostra
%r2 = getelementptr inbounds %Amostra, ptr %r1, i32 0, i32 1
```

#### 3. Controle de Fluxo (`br` condicional e incondicional)
Estruturas como `caso`, `ciclo` e `varrer` são convertidas em **Blocos Básicos** (*Basic Blocks*) conectados por instruções de salto (`br`):
```llvm
  %cond = icmp slt i64 %i, 10
  br i1 %cond, label %ciclo_corpo_1, label %ciclo_fim_1

ciclo_corpo_1:
  ; ... instruções internas ...
  br label %ciclo_cond_1          ; Volta para reavaliar a condição

ciclo_fim_1:
  ; ... continuação do programa ...
```

#### 4. Entrada, Saída e Funções Matemáticas
O compilador declara no topo do arquivo `.ll` as funções padrão da biblioteca C (`@printf`, `@scanf`, `@strtol`, `@strtod`, `@malloc`) e da biblioteca matemática (`@sqrt`, `@llvm.pow.f64`), vinculando-as automaticamente na chamada final ao `clang`.

---

## Etapa 5: Interface CLI e Geração do Executável (`main`)

```python
# 1. Lê o código-fonte da entrada padrão (stdin)
codigo_fonte = sys.stdin.read()

# 2. Executa Léxico -> Sintático -> Semântico -> Gerador LLVM
try:
    tokens = tokenize(codigo_fonte)
    ast = Parser(tokens).parse()
    sem = SemanticAnalyzer()
    sem.analisar(ast)
    llvm_ir = LLVMCodeGen(sem.moldes).gerar(ast)
except HydrexError as err:
    # Em caso de erro, imprime na saída padrão (stdout) e encerra com código 1
    print(str(err))
    sys.exit(1)

# 3. Sem erros: imprime o LLVM IR na saída padrão (stdout)
print(llvm_ir)

# 4. Grava o IR em arquivo temporário e invoca o clang para gerar o executável nativo
subprocess.run([clang_exe, "-Wno-override-module", ll_path, "-o", output_bin], ...)
```

---

## Perguntas Frequentes da Banca (Respostas Rápidas)

1. **"Como você garante que `a < minus b` não confunde com `<~`?"**
   > O operador unário de negação aritmética é a palavra reservada `minus`, e o caractere `~` existe exclusivamente nos tokens compostos `~>` e `<~`. Não há nenhuma sobreposição léxica.
2. **"Por que usar `alloca` + `load`/`store` em vez de registradores diretos no LLVM IR?"**
   > Porque o LLVM IR exige formato SSA (cada registrador só recebe atribuição uma vez). Alocar variáveis locais na pilha com `alloca` permite reatribuições (`#=`), laços e modificações dentro de condicionais sem precisar calcular manualmente nós $\phi$ (*phi-nodes*), deixando o código gerado legível e correto (e o próprio `clang` otimiza isso para registradores via `mem2reg` se desejado).
3. **"Como o compilador trata variáveis locais com o mesmo nome de variáveis globais?"**
   > Tanto o `SemanticAnalyzer` quanto o `LLVMCodeGen` mantêm uma pilha de dicionários (`escopos`). A busca sempre ocorre do topo (escopo mais interno) para a base (escopo global), garantindo sombreamento (*shadowing*) automático.