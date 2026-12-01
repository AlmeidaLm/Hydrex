# Seção #2 — Nós da Árvore Sintática Abstrata (AST)

Referência no código: [hydrex.py (linhas 148–326)](file:///home/lucas-almeida/Downloads/Hydrex/hydrex.py#L148-L326)

A **AST (Abstract Syntax Tree)** representa a estrutura hierárquica do programa Hydrex após a análise sintática. Todos os nós são definidos com `@dataclass` e armazenam o número da `linha` de origem para rastreamento de erros e geração de comentários no LLVM IR.

---

## 1. Tipos e Declarações

### `TipoNo`
Representa um tipo da linguagem (`num`, `dec`, `txt`, `bit`, `vazio`, `lista` ou o nome de um `molde`).
- **Campos**: `nome: str`, `elem_tipo: Optional[TipoNo] = None`, `tamanho: Optional[int] = None`.
- **`__eq__(other)`**: Compara recursivamente `nome`, `elem_tipo` e `tamanho` para verificar equivalência estrutural de tipos (inclusive listas aninhadas).
- **`__str__()`**: Formata `lista{elem_tipo, tamanho}` para listas ou retorna `nome` diretamente.

### `CampoMolde` e `DeclMolde`
Representam estruturas de dados definidas pelo usuário (`molde Nome ~> ... <~`).
- **`CampoMolde`**: `nome: str`, `tipo: TipoNo`, `linha: int`.
- **`DeclMolde`**: `nome: str`, `campos: List[CampoMolde]`, `linha: int`.

### `DeclVar` e `DeclConst`
- **`DeclVar`**: Declaração de variável mutável (`var nome : tipo.`). Campos: `nome`, `tipo`, `linha`.
- **`DeclConst`**: Declaração de constante imutável (`fixo nome como tipo #= valor.`). Campos: `nome`, `tipo`, `valor`, `linha`.

### `Parametro` e `DeclRotina`
- **`Parametro`**: Parâmetro formal de rotina (`nome como tipo`). Campos: `nome`, `tipo`, `linha`.
- **`DeclRotina`**: Definição de função/rotina (`rotina nome |params| -> retorno ~> corpo <~`). Campos: `nome`, `params`, `retorno`, `corpo`, `linha`.

---

## 2. Alvos e Sentenças

### `Alvo`
Representa uma variável ou acesso composto (indexação `#` em listas ou acesso `@` a campos de molde).
- **Campos**: `base: str`, `acessos: List[Tuple[str, Any]]` (pares `("index", expr)` ou `("campo", nome_campo)`), `linha: int`, `tipo_inferido: Optional[TipoNo] = None`.

### `Atribuicao`
Sentença `alvo #= expr.`. Campos: `alvo: Alvo`, `expr: Any`, `linha: int`.

### `Incremento`
Sentença `incr alvo.` ou `decr alvo.`. Campos: `op: str` (`"incr"` ou `"decr"`), `alvo: Alvo`, `linha: int`.

### `Capturar` e `Emitir`
- **`Capturar`**: Entrada de dados (`capturar -> alvo.`). Campos: `alvo: Alvo`, `linha: int`.
- **`Emitir`**: Saída de dados (`emitir <- expr1, expr2, ... .`). Campos: `exprs: List[Any]`, `linha: int`.

### Estruturas de Controle (`Caso`, `Ciclo`, `Varrer`)
- **`Caso`**: Condicional `caso cond ~> entao <~ [senao ~> senao <~]`. Campos: `cond`, `entao`, `senao`, `linha`.
- **`Ciclo`**: Laço `while` (`ciclo cond ~> corpo <~`). Campos: `cond`, `corpo`, `linha`.
- **`Varrer`**: Laço contado (`varrer var_nome de inicio ate fim ~> corpo <~`). Campos: `var_nome`, `inicio`, `fim`, `corpo`, `linha`.

### `Devolver`
Retorno de rotina (`devolver [expr].`). Campos: `expr: Optional[Any]`, `linha: int`.

---

## 3. Expressões e Raiz do Programa

### `ChamadaRotina`
Chamada de rotina (`exec nome |arg1, arg2|`), podendo atuar como sentença (`como_sentenca=True`) ou expressão (`como_sentenca=False`). Possui `tipo_inferido: Optional[TipoNo] = None`.

### `ChamadaNativa`
Chamada de função embutida (`tamanho|...|`, `para_num|...|`, `para_dec|...|`, `raiz|...|`). Campos: `nome`, `arg`, `linha`, `tipo_inferido`.

### `BinOp` e `UnOp`
- **`BinOp`**: Operação binária (`+`, `-`, `*`, `/`, `%`, `^`, `<`, `>`, `<=`, `>=`, `=?`, `!=?`, `e`, `ou`). Campos: `op`, `esq`, `dir`, `linha`, `tipo_inferido`.
- **`UnOp`**: Operação unária (`minus` ou `nao`). Campos: `op`, `expr`, `linha`, `tipo_inferido`.

### `Literal`
Valor literal (`num`, `dec`, `txt`, `bit`). Campos: `tipo_nome`, `valor`, `linha`, `tipo_inferido`.

### `Programa`
Nó raiz da AST: contém `declaracoes: List[Any]` com todas as declarações de nível superior (`DeclMolde`, `DeclVar`, `DeclConst`, `DeclRotina`).
