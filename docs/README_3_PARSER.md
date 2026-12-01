# Seção #3 — Analisador Sintático (Parser LL(1) Descendente Recursivo)

Referência no código: [hydrex.py (linhas 328–714)](file:///home/lucas-almeida/Downloads/Hydrex/hydrex.py#L328-L714)

A classe `Parser` consome a lista de `Token` produzida pelo analisador léxico e constrói a AST (`Programa`). Utiliza técnica **LL(1) descendente recursiva**, onde cada construção da gramática possui um método dedicado e a precedência de operadores é codificada na hierarquia de chamadas.

---

## 1. Infraestrutura e Controle de Tokens

- **`__init__(tokens)`**: Inicializa `self.tokens`, o cursor `self.pos = 0`, `self.decls_parciais = []` e `self.rotina_em_curso = None` (usados para recuperação parcial em caso de erro).
- **`obter_ast_parcial()`**: Retorna um `Programa` contendo todas as declarações já concluídas em `decls_parciais` mais a `rotina_em_curso` (se alguma rotina estava sendo analisada quando ocorreu o erro).
- **`atual()`**: Retorna o token na posição `self.pos` sem consumi-lo (lookahead de 1 token).
- **`consumir(tipo_esperado, msg=None)`**: Verifica se `atual().tipo == tipo_esperado`. Em caso positivo, avança `self.pos` e retorna o token; caso contrário, lança `HydrexError("Sintático", tok.linha, ...)`.

---

## 2. Análise de Nível Superior e Declarações

- **`parse()`**: Loop principal até `EOF`. Despacha `MOLDE`, `FIXO`, `VAR` e `ROTINA` para seus respectivos parsers e armazena cada nó em `self.decls_parciais`. Qualquer outro token no nível global gera erro sintático.
- **`parse_decl_molde()`**: Analisa `molde ID ~> (ID : tipo .)* <~` e retorna `DeclMolde`. Verifica fechamento com `<~`.
- **`parse_decl_var()`**: Analisa `var ID : tipo .` e retorna `DeclVar`.
- **`parse_decl_const()`**: Analisa `fixo ID como tipo #= expr .` e retorna `DeclConst`.
- **`parse_tipo()`**: Reconhece tipos primitivos (`num`, `dec`, `txt`, `bit`), `lista{tipo, INT_LIT}` (recursivo para listas multidimensionais) ou identificadores de moldes (`ID`).
- **`parse_decl_rotina()`**: Analisa `rotina ID |params| -> (vazio | tipo) ~> corpo <~`. Registra `self.rotina_em_curso` antes de entrar no corpo para permitir geração parcial de IR se houver erro sintático interno.
- **`parse_param()`**: Analisa `ID como tipo` e retorna `Parametro`.

---

## 3. Blocos, Sentenças e Alvos

- **`parse_bloco_sentencas(linha_abertura, contexto, destino=None)`**: Lê sentenças em loop até encontrar `BLK_CLOSE` (`<~`). Se encontrar `EOF`, lança erro informando o bloco não fechado. Quando `destino` é passado (ex.: corpo da rotina), preenche a lista diretamente conforme cada sentença é concluída.
- **`parse_sentenca()`**: Olha o token atual e decide qual sentença analisar:
  - `VAR` → `parse_decl_var()`
  - `FIXO` → `parse_decl_const()`
  - `ID` → `parse_atribuicao()`
  - `INCR` / `DECR` → `parse_incremento()`
  - `CAPTURAR` → `parse_entrada()`
  - `EMITIR` → `parse_saida()`
  - `CASO` → `parse_condicional()`
  - `CICLO` → `parse_ciclo()`
  - `VARRER` → `parse_varrer()`
  - `EXEC` → `parse_chamada_rotina(como_sentenca=True)` seguido de `.`
  - `DEVOLVER` → `parse_devolver()`
- **`parse_alvo()`**: Lê o `ID` base e zero ou mais acessos encadeados: `#indice` (`parse_indice()`) ou `@campo`.
- **`parse_indice()`**: Aceita apenas `INT_LIT`, `ID` ou `( expressao )` após `#`.
- **`parse_atribuicao()`**: `alvo #= expr .` → `Atribuicao`.
- **`parse_incremento()`**: `(incr | decr) alvo .` → `Incremento`.
- **`parse_entrada()`**: `capturar -> alvo .` → `Capturar`.
- **`parse_saida()`**: `emitir <- expr (, expr)* .` → `Emitir`.
- **`parse_condicional()`**: `caso expr ~> bloco <~ [senao ~> bloco <~]` → `Caso`.
- **`parse_ciclo()`**: `ciclo expr ~> bloco <~` → `Ciclo`.
- **`parse_varrer()`**: `varrer ID de expr ate expr ~> bloco <~` → `Varrer`.
- **`parse_chamada_rotina(como_sentenca)`**: `exec ID | [expr (, expr)*] |` → `ChamadaRotina`.
- **`parse_devolver()`**: `devolver [expr] .` → `Devolver`.

---

## 4. Precedência de Expressões (da menor para a maior)

1. **`parse_expressao()`** → chama `parse_ou()`.
2. **`parse_ou()`**: Operador lógico `ou` (associativo à esquerda).
3. **`parse_e()`**: Operador lógico `e` (associativo à esquerda).
4. **`parse_rel()`**: Operadores relacionais `=?`, `!=?`, `<`, `>`, `<=`, `>=`. São **não associativos**: se houver outro operador relacional logo após o operando direito (ex.: `a < b < c`), lança `HydrexError`.
5. **`parse_add()`**: `+` e `-` (associativos à esquerda).
6. **`parse_mul()`**: `*`, `/` e `%` (associativos à esquerda).
7. **`parse_pot()`**: `^` (associativo à **direita**, chamando `parse_pot()` recursivamente).
8. **`parse_un()`**: Operadores unários `minus` e `nao`. Rejeita `-` unário explícito, exigindo a palavra-chave `minus`.
9. **`parse_primaria()`**: Trata literais (`INT_LIT`, `DEC_LIT`, `TXT_LIT` com decodificação de escapes `\"`, `\n`, `\\`, `VERDADE`, `FALSO`), alvos (`ID`), chamadas de rotina (`EXEC`), funções nativas (`tamanho`, `para_num`, `para_dec`, `raiz` com argumentos entre `|...|`) e expressões entre parênteses `( ... )`.
