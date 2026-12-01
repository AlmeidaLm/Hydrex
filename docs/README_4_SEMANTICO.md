# Seção #4 — Analisador Semântico

Referência no código: [hydrex.py (linhas 716–1057)](file:///home/lucas-almeida/Downloads/Hydrex/hydrex.py#L716-L1057)

O analisador semântico percorre a AST para garantir a coerência de tipos, escopos, mutabilidade, assinatura de rotinas e regras da linguagem Hydrex antes da geração de código LLVM IR. Além de validar, ele **anota** os nós de expressão com `tipo_inferido`.

---

## 1. Tabela de Símbolos e Escopos

### `Simbolo`
Dataclass que representa uma entrada na tabela de símbolos:
- `nome: str`
- `categoria: str` (`"VAR"`, `"CONST"` ou `"PARAM"`)
- `tipo: TipoNo`
- `mutavel: bool` (`True` para variáveis/parâmetros, `False` para constantes `fixo`)
- `global_scope: bool`

### `SemanticAnalyzer`
- **`__init__()`**: Mantém pilha de escopos `self.escopos` (iniciada com o escopo global `[{}]`), dicionário de moldes `self.moldes`, dicionário de rotinas `self.rotinas`, `self.rotina_atual` e flag `self.encontrou_devolver`.
- **`entrar_escopo()` / `sair_escopo()`**: Empilha e desempilha dicionários de símbolos ao entrar/sair de rotinas e blocos (`caso`, `senao`, `ciclo`, `varrer`).
- **`declarar(sim, linha)`**: Insere `sim` no escopo atual (`escopos[-1]`). Impede redeclaração no mesmo escopo.
- **`buscar(nome, linha)`**: Procura `nome` do escopo mais interno para o mais externo. Lança erro se não declarado.
- **`validar_tipo_existe(tipo, linha)`**: Aceita tipos básicos (`num`, `dec`, `txt`, `bit`, `vazio`), valida listas (`tamanho > 0` e tipo de elemento válido recursivamente) e verifica se nomes customizados existem em `self.moldes`.

---

## 2. Análise do Programa e Rotinas

### `analisar(prog)`
Executa a validação global em **4 passagens**:
1. Registra todos os `DeclMolde` em `self.moldes`, verificando nomes e campos duplicados.
2. Valida os tipos de todos os campos de cada molde (permitindo referências entre moldes declarados em qualquer ordem).
3. Registra todas as `DeclRotina` em `self.rotinas` (verificando duplicidade e validando tipos de parâmetros e retorno) e exige o ponto de entrada `rotina principal || -> vazio`.
4. Registra variáveis e constantes globais (`DeclVar`, `DeclConst`) e analisa o corpo de cada rotina via `analisar_rotina(decl)`.

### `analisar_rotina(rot)`
- Define `self.rotina_atual = rot` e `self.encontrou_devolver = False`.
- Abre um escopo para os parâmetros e declara cada `Parametro` como mutável.
- Analisa cada sentença de `rot.corpo` com `analisar_sentenca`.
- Se o tipo de retorno não for `vazio`, exige que exista ao menos uma sentença `devolver` (`self.encontrou_devolver == True`).

---

## 3. Validação de Sentenças (`analisar_sentenca`)

- **`DeclVar`**: Valida tipo e declara símbolo mutável.
- **`DeclConst`**: Valida tipo, infere tipo do valor inicial (`inferir_expr`), exige compatibilidade exata e declara símbolo imutável (`mutavel=False`).
- **`Atribuicao`**: Verifica existência e mutabilidade do símbolo base, resolve tipo do `alvo` e exige `t_alvo == t_expr`.
- **`Incremento`**: Proíbe em constantes e exige tipo `num` ou `dec`.
- **`Capturar`**: Proíbe em constantes e aceita apenas tipos básicos (`num`, `dec`, `txt`, `bit`).
- **`Emitir`**: Infere cada expressão e exige que todas sejam de tipos básicos imprimíveis (`num`, `dec`, `txt`, `bit`).
- **`Caso`**: Exige condição `bit` e analisa `entao` e `senao` em escopos isolados.
- **`Ciclo`**: Exige condição `bit` e analisa `corpo` em escopo isolado.
- **`Varrer`**: Exige que `var_nome` seja variável mutável do tipo `num`, que `inicio` e `fim` sejam `num`, e analisa `corpo` em escopo isolado.
- **`ChamadaRotina`**: Delega para `inferir_chamada_rotina`.
- **`Devolver`**: Marca `encontrou_devolver = True`. Se a rotina for `vazio`, proíbe expressão; caso contrário, exige expressão com tipo idêntico ao retorno declarado.

---

## 4. Resolução de Alvos, Chamadas e Inferência de Expressões

### `resolver_alvo(alvo)`
Percorre `alvo.acessos` a partir do tipo do símbolo base:
- `"index"`: Exige que o tipo corrente seja `lista`, que o índice seja `num` e, se o índice for literal inteiro, valida limites `[0 .. tamanho - 1]` em tempo de compilação.
- `"campo"`: Exige que o tipo corrente seja um molde registrado e que o campo exista nele.
- Grava `alvo.tipo_inferido` e retorna o tipo final.

### `inferir_chamada_rotina(chamada)`
Verifica se a rotina existe, se a quantidade de argumentos coincide com a de parâmetros e se o tipo de cada argumento é igual ao do parâmetro correspondente. Grava `chamada.tipo_inferido`.

### `inferir_expr(expr)`
Infere, valida e anota `tipo_inferido` para todos os nós de expressão:
- **`Literal`**: Retorna `TipoNo(expr.tipo_nome)`.
- **`Alvo`**: Chama `resolver_alvo`.
- **`ChamadaRotina`**: Chama `inferir_chamada_rotina` e proíbe uso de rotinas `vazio` dentro de expressões.
- **`ChamadaNativa`**:
  - `tamanho`: exige `lista` → retorna `num`.
  - `para_num`: exige `txt` → retorna `num`.
  - `para_dec`: exige `num` ou `txt` → retorna `dec`.
  - `raiz`: exige `num` ou `dec` → retorna `dec`.
- **`UnOp`**: `minus` exige `num` ou `dec` (mantém o tipo); `nao` exige `bit` (retorna `bit`).
- **`BinOp`**:
  - `+`, `-`, `*`, `/`: exige dois operandos iguais `num` ou `dec`.
  - `%`: exige dois operandos `num` → retorna `num`.
  - `^`: exige operandos numéricos (`num` ou `dec`) → retorna `dec`.
  - `<`, `>`, `<=`, `>=`: exige operandos iguais `num` ou `dec` → retorna `bit`.
  - `=?`, `!=?`: exige operandos iguais de tipo básico (`num`, `dec`, `bit`, `txt`) → retorna `bit`.
  - `e`, `ou`: exige dois operandos `bit` → retorna `bit`.
