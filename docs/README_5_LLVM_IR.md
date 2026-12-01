# Seção #5 — Gerador de Código Intermediário (LLVM IR)

Referência no código: [hydrex.py (linhas 1059–1605)](file:///home/lucas-almeida/Downloads/Hydrex/hydrex.py#L1059-L1605)

A classe `LLVMCodeGen` traduz a AST validada em **LLVM IR** textual compatível com `clang`, incluindo comentários com a linha original do `.hyd` antes de cada sentença. Também suporta **geração parcial** até a linha de um erro de compilação.

---

## 1. Estado, Tipos e Pool de Strings

- **`__init__(moldes, codigo_fonte="")`**: Inicializa listas de saída (`header_lines`, `global_lines`, `func_lines`), contadores (`reg_count`, `label_count`, `str_count`), `string_pool`, pilha de variáveis `escopos_var` (mapeando nomes para `(ponteiro_llvm, TipoNo)`) e controle de interrupção (`linha_limite`, `parou_por_erro`, `msg_interrupcao`).
- **`novo_reg()` / `novo_label(prefixo)`**: Geram nomes únicos de registradores SSA (`%r1`, `%r2`, ...) e rótulos de blocos básicos (`caso_then_1`, `ciclo_cond_2`, ...).
- **`llvm_tipo(t)`**: Mapeia tipos Hydrex para LLVM IR:
  - `num` → `i64`
  - `dec` → `double`
  - `bit` → `i1`
  - `txt` → `ptr`
  - `vazio` → `void`
  - `lista{elem, N}` → `[N x <elem>]`
  - molde → `%NomeMolde`
- **`registrar_string_literal(texto)`**: Codifica a string em UTF-8 terminada em `\00` (escapando bytes de controle, `"` e `\`), reutiliza entradas já registradas no `string_pool` e emite uma constante global `@.str_N` no cabeçalho.
- **`buscar_ptr(nome)`**: Localiza o ponteiro LLVM e o `TipoNo` de uma variável/parâmetro do escopo mais interno ao global.

---

## 2. Cabeçalho, Globais e Modos de Geração (`gerar` vs `gerar_parcial`)

- **`_emitir_cabecalho_e_globais(prog, linha_limite=None)`**:
  - Declara funções da libc/LLVM usadas em runtime (`@printf`, `@scanf`, `@strtol`, `@strtod`, `@sqrt`, `@strcmp`, `@malloc`, `@llvm.pow.f64`) e formatos padrão (`@.fmt_num_in`, `@.fmt_dec_in`, `@.fmt_txt_in`, `@.fmt_num_out`, `@.fmt_dec_out`, `@.fmt_txt_out`, `@.fmt_nl`, `@.str_verdade`, `@.str_falso`, `@.str_vazia`).
  - Emite definições de tipos de moldes (`%Molde = type { ... }`).
  - Emite variáveis globais (`@nome = global ...`) e constantes globais (`@nome = constant ...`). Quando `linha_limite` está ativo, ignora declarações a partir dessa linha.
- **`formatar_constante_global(expr, tipo)`**: Converte literais (e literais negativos com `minus`) para constantes globais LLVM (`double` em notação científica, `getelementptr inbounds (...)` para strings constantes, etc.).
- **`gerar(prog)`**: Gera o módulo LLVM IR completo para um programa válido.
- **`gerar_parcial(prog, linha_erro, msg_erro)`**: Define `linha_limite = linha_erro` e gera o LLVM IR apenas até a linha imediatamente anterior ao erro, inserindo o comentário `; [Compilação interrompida na linha X: ...]` no ponto da falha.

---

## 3. Geração de Rotinas e Sentenças

- **`emit(linha)`**: Adiciona uma instrução indentada em `self.func_lines`.
- **`gerar_rotina(rot)`**:
  - Reinicia `reg_count`, abre escopo local, mapeia `principal` para `i32 @main()`, cria o bloco `entry:`, aloca espaço (`alloca`) para cada parâmetro e copia os argumentos recebidos.
  - Itera pelas sentenças de `rot.corpo` chamando `gerar_sentenca`, respeitando retorno antecipado ou interrupção por erro (`parou_por_erro`).
  - Se a rotina não tiver terminado nem sido interrompida por erro, emite `ret i32 0` (para `main`) ou `ret void` (para rotinas `vazio`).
- **`gerar_sentenca(sent, is_main)`**:
  - Verifica se `sent.linha >= self.linha_limite` para interromper a geração parcial.
  - Emite comentário `; [Linha N .hyd] <código>` antes das instruções da sentença.
  - **`DeclVar` / `DeclConst`**: Faz `alloca` na stack e inicializa (`@.str_vazia`, `zeroinitializer` ou valor da constante).
  - **`Atribuicao`**: Avalia `expr` e emite `store` no ponteiro do alvo.
  - **`Incremento`**: Carrega valor, aplica `add`/`sub` (`i64`) ou `fadd`/`fsub` (`double`) com `1`/`1.0` e grava de volta.
  - **`Capturar`**: Chama `@scanf` conforme o tipo (`txt` aloca buffer de 256 bytes via `@malloc`; `bit` lê `i64` e compara `icmp ne ... 0`).
  - **`Emitir`**: Para cada expressão, chama `@printf` com o formato adequado (`bit` usa `select i1` entre `"verdade"` e `"falso"`) e imprime quebra de linha ao final.
  - **`Caso`**: Cria blocos `caso_then`, `caso_else` e `caso_fim` com `br` condicional.
  - **`Ciclo`**: Cria blocos `ciclo_cond`, `ciclo_corpo` e `ciclo_fim`.
  - **`Varrer`**: Inicializa variável de controle, compara `icmp sle` no bloco `varrer_cond`, executa `varrer_corpo`, incrementa em `1` e volta à condição.
  - **`ChamadaRotina` / `Devolver`**: Executa a chamada ou emite `ret` com o valor convertido.

---

## 4. Endereçamento de Alvos e Expressões

- **`gerar_ptr_alvo(alvo)`**: Parte do ponteiro base e aplica `getelementptr inbounds` para cada acesso `#indice` (em listas) ou `@campo` (em moldes), atualizando o tipo corrente até retornar o ponteiro final.
- **`gerar_expr(expr)`**:
  - **`Literal`**: Retorna constantes imediatas para `num`/`dec`/`bit`, ou obtém ponteiro para string literal via `getelementptr inbounds [N x i8], ptr @.str_K, i64 0, i64 0`.
  - **`Alvo`**: Obtém o ponteiro com `gerar_ptr_alvo` e emite `load`.
  - **`ChamadaRotina`**: Avalia argumentos e emite `call`.
  - **`ChamadaNativa`**: `tamanho` retorna constante do tamanho da lista; `para_num` chama `@strtol`; `para_dec` usa `sitofp` ou `@strtod`; `raiz` converte para `double` se necessário e chama `@sqrt`.
  - **`UnOp`**: `minus` emite `sub i64 0, val` ou `fneg double`; `nao` emite `xor i1 val, true`.
  - **`BinOp`**: Emite instruções inteiras (`add`, `sub`, `mul`, `sdiv`, `srem`, `icmp`), ponto flutuante (`fadd`, `fsub`, `fmul`, `fdiv`, `fcmp`), potenciação (`@llvm.pow.f64`), comparação de strings (`@strcmp` + `icmp`) e lógica (`and`, `or`).
