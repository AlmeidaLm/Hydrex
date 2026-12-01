# Especificação Formal da Linguagem de Programação Hydrex (`.hyd`)

**Disciplina:** Compiladores  
**Etapa:** 3.1 – Especificação da Linguagem  
**Extensão de Arquivo:** `.hyd`

---

## 1. Visão Geral e Convenções Léxicas

A **Hydrex** (`.hyd`) é uma linguagem de programação imperativa estruturada, fortemente tipada e orientada a fluxo explícito de dados. Sua sintaxe foi projetada com dois objetivos centrais:

1. **Originalidade e Diferenciação Sintática:** cada item da especificação usa construções próprias (operadores direcionais, delimitadores exclusivos, pontuação própria). Quando uma sintaxe de linguagem conhecida é mantida (por exemplo, os operadores matemáticos clássicos), ela aparece em **um único item**, sem repetição nos demais.
2. **Aprendizado Otimizado para LLMs:** toda instrução inicia por uma palavra-chave determinística e encerra-se com ponto final (`.`), garantindo análise sintática determinística $LL(1)$ e alta precisão na geração de código por modelos de linguagem.

### 1.1. Regras Léxicas Fundamentais
* **Extensão de arquivo:** `.hyd`
* **Sensibilidade de caixa:** *case-sensitive* (`Total` difere de `total`).
* **Comentários:** abertos por `$&` e fechados por `&$`, aceitando texto em linha única ou múltiplas linhas. Comentários não podem ser aninhados.
* **Delimitadores de bloco:** abertura com `~>` e fechamento com `<~` (o caractere `~` não é utilizado em nenhum outro contexto da linguagem).
* **Delimitadores de parâmetros e argumentos:** barras verticais `| ... |`.
* **Terminador de sentença:** ponto final (`.`).

### 1.2. Regras de Análise Léxica (desambiguação)
Para garantir um analisador léxico determinístico, valem as regras abaixo:

1. **Casamento mais longo (*maximal munch*):** o lexer sempre consome o maior token possível. Assim, `~>` e `<~` são reconhecidos diretamente como delimitadores de bloco, sem qualquer conflito com o operador relacional `<` nem com a negação aritmética `minus` (`a < minus b` não possui ambiguidade alguma).
2. **Ponto final × ponto decimal:** um literal decimal exige dígitos dos dois lados do ponto (`DEC_LIT ::= DIGITO+ "." DIGITO+`). Portanto, `x #= 0.` é a atribuição do inteiro `0` seguida do terminador, e `x #= 0.5.` é a atribuição do decimal `0.5` seguida do terminador.
3. **Barras verticais:** o lexer emite sempre o token simples `|`. A grafia `||` (lista vazia) corresponde a dois tokens `|` consecutivos, resolvidos pelo analisador sintático. Chamadas aninhadas são, portanto, não ambíguas: `exec f|exec g||.` não fecha `f`, e `exec f|exec g|||.` fecha `g` (vazio) e depois `f`.
4. **Comentário:** o fechamento é exatamente `&$`, sem espaço adicional.
5. **Indexação × atribuição:** `#` isolado é o operador de indexação e `#=` é o operador de atribuição. Pelo casamento mais longo, `leituras#0 #= 5.` é reconhecido sem ambiguidade (`#=` nunca pode ser um índice).

### 1.3. Palavras Reservadas
`var`, `fixo`, `molde`, `rotina`, `devolver`, `vazio`, `exec`, `caso`, `senao`, `ciclo`, `varrer`, `de`, `ate`, `capturar`, `emitir`, `incr`, `decr`, `minus`, `nao`, `e`, `ou`, `verdade`, `falso`, `como`, `num`, `dec`, `txt`, `bit`, `lista`, `tamanho`, `para_num`, `para_dec`, `raiz`.

```hydrex
$&
   Especificacao Oficial Hydrex (.hyd)
   Blocos usam ~> e <~, parametros/argumentos usam | | e sentencas terminam com ponto.
&$
```

---

## 2. Declaração de Tipos Básicos e Derivados (Item 3.1.I)

A declaração de variáveis utiliza a palavra-chave `var`, seguida do identificador, o separador `:` e o tipo explícito. **Esta forma `nome : tipo` é exclusiva do item I** (variáveis e campos de `molde`); nos itens seguintes, parâmetros e constantes usam a palavra `como`.

### 2.1. Tipos Básicos
| Tipo Hydrex | Representação Interna | Domínio de Valores | Exemplo de Declaração |
| :--- | :--- | :--- | :--- |
| `num` | Inteiro 64 bits com sinal | $-2^{63}$ a $2^{63}-1$ | `var quantidade : num.` |
| `dec` | Ponto flutuante 64 bits (IEEE 754) | Reais de dupla precisão | `var media : dec.` |
| `txt` | Cadeia de caracteres UTF-8 | Texto entre aspas duplas `"..."`, com escapes `\"`, `\\` e `\n` | `var rotulo : txt.` |
| `bit` | Booleano (1 byte) | `verdade` ou `falso` | `var ativo : bit.` |

### 2.2. Tipos Derivados
* **Vetor (`lista{T, N}`):** coleção homogênea estática de elementos do tipo `T` com capacidade fixa `N` (índices de `0` até `N - 1`). O tipo é escrito com chaves, sem usar colchetes; a indexação de elementos é definida apenas no item IV (seção 5.1).
* **Registro (`molde`):** estrutura heterogênea composta por campos tipados. O acesso aos campos de uma instância utiliza o operador `@`.

```hydrex
molde Amostra ~>
    codigo : num.
    valor : dec.
    valida : bit.
<~

var contador : num.
var leituras : lista{dec, 15}.
var item : Amostra.
var lote : lista{Amostra, 10}.
```

---

## 3. Operadores Unários, Binários e Precedência (Item 3.1.II)

Para evitar ambiguidade com operadores clássicos de igualdade, diferença, negação e lógica (`==`, `!=`, `&&`, `||`, `!`, `++`, `--`), a Hydrex adota operadores simbólicos próprios e palavras-chave. Os operadores matemáticos usuais (`+ - * / % ^`) e os relacionais de ordem (`< > <= >=`) mantêm a grafia tradicional e são definidos **somente neste item**.

### 3.1. Operadores Unários
* **Aritmético:**
  * `menos` : negação aritmética / inversão de sinal (menos unário). Ex: `menos valor`, `a < menos b`.
* **Lógico:**
  * `nao` : negação lógica booleana. Ex: `nao ativo`.
* **Incremento e decremento (sentenças):**
  * `incr` : incremento unitário. Ex: `incr contador.`
  * `decr` : decremento unitário. Ex: `decr contador.`
  * Aplicam-se **somente a um alvo** (variável, elemento de vetor ou campo de `molde`), nunca a uma expressão qualquer. São escritos como sentença terminada em ponto e **não produzem valor** (não podem aparecer dentro de expressões). Assim, `incr 5.` é um erro sintático.

### 3.2. Operadores Binários
* **Aritméticos:** `+` (adição), `-` (subtração), `*` (multiplicação), `/` (divisão), `%` (resto inteiro), `^` (exponenciação).
* **Relacionais:** `=?` (igualdade), `!=?` (diferença), `<` (menor que), `>` (maior que), `<=` (menor ou igual), `>=` (maior ou igual).
* **Lógicos:** `e` (conjunção lógica), `ou` (disjunção lógica).

### 3.3. Tabela de Precedência (Maior para Menor)
| Nível | Categoria | Operadores | Associatividade |
| :--- | :--- | :--- | :--- |
| **1 (Maior)** | Agrupamento e Acesso | `( )` agrupamento, `@` campo de `molde`, `#` indexação de vetor, `\| \|` chamada de função | Esquerda $\rightarrow$ Direita |
| **2** | Unários | `minus`, `nao` | Direita $\rightarrow$ Esquerda |
| **3** | Exponenciação | `^` | Direita $\rightarrow$ Esquerda |
| **4** | Multiplicativos | `*`, `/`, `%` | Esquerda $\rightarrow$ Direita |
| **5** | Aditivos | `+`, `-` | Esquerda $\rightarrow$ Direita |
| **6** | Relacionais | `<`, `>`, `<=`, `>=`, `=?`, `!=?` | **Não associativos** (`a < b < c` é erro sintático) |
| **7** | Conjunção Lógica | `e` | Esquerda $\rightarrow$ Direita |
| **8 (Menor)** | Disjunção Lógica | `ou` | Esquerda $\rightarrow$ Direita |

> `incr` e `decr` não constam na tabela porque são sentenças, não operadores de expressão.

---

## 4. Funções Nativas de Entrada, Saída e Utilidades (Item 3.1.III)

Operações nativas de entrada e saída utilizam comandos direcionais (`->` e `<-`), enquanto funções utilitárias utilizam delimitadores de argumento `| ... |`.

### 4.1. Entrada e Saída Padrão
* **`capturar -> destino.`**: lê um valor da entrada padrão (`stdin`) e armazena no alvo especificado, convertendo-o conforme o tipo declarado da variável.
* **`emitir <- expr1, expr2, ... .`**: avalia uma ou mais expressões separadas por vírgula e imprime na saída padrão (`stdout`) com quebra de linha automática ao final.

### 4.2. Funções Utilitárias Nativas
* `tamanho|vetor|` $\rightarrow$ retorna um `num` com a capacidade estática do vetor.
* `para_num|texto|` $\rightarrow$ converte `txt` em `num`.
* `para_dec|valor|` $\rightarrow$ converte `num` ou `txt` em `dec`.
* `raiz|valor|` $\rightarrow$ retorna a raiz quadrada (`dec`) de um valor numérico.

```hydrex
var entrada : num.
var medidas : lista{dec, 10}.

capturar -> entrada.
capturar -> medidas#0.
emitir <- "Capacidade: ", tamanho|medidas|, " | Raiz: ", raiz|medidas#0|.
```

---

## 5. Sentenças de Atribuição, Controle e Chamada de Função (Item 3.1.IV)

### 5.1. Atribuição (`#=`) e Indexação
O operador `#=` transfere o valor da expressão à direita para o endereço à esquerda, evitando qualquer colisão léxica ou visual com o operador relacional `<=`.

A **indexação** de vetores usa o operador `#` (`vetor#indice`) e é definida somente aqui. O índice deve ser um literal inteiro, um identificador ou uma expressão entre parênteses: `v#3`, `v#i`, `v#(i + 1)`. Assim, `v#i + 1` equivale a `(v#i) + 1`, e matrizes são escritas como `m#i#j`. O acesso a campo de `molde` usa `@`.

```hydrex
contador #= 0.
leituras#0 #= (10.5 + 4.5) * 2.0.
item@codigo #= 101.
lote#0@valor #= minus 98.7.
```

### 5.2. Incremento e Decremento
```hydrex
incr contador.
decr leituras#0.
incr lote#2@codigo.
```

### 5.3. Estrutura Condicional (`caso` / `senao`)
Avalia uma expressão booleana sem parênteses obrigatórios, delimitando os blocos por `~>` e `<~`.

```hydrex
caso item@valor >= 50.0 e item@valida =? verdade ~>
    emitir <- "Amostra aprovada".
<~ senao ~>
    emitir <- "Amostra descartada".
<~
```

### 5.4. Estruturas de Repetição (`ciclo` e `varrer`)
* **Laço condicional (`ciclo`):** repete o bloco enquanto a condição for `verdade`.

```hydrex
var i : num.
i #= 0.
ciclo i < 15 ~>
    capturar -> leituras#i.
    incr i.
<~
```

* **Laço iterativo contado (`varrer`):** percorre o intervalo fechado `de ... ate` incrementando a variável de controle automaticamente.

```hydrex
var k : num.
varrer k de 0 ate 14 ~>
    emitir <- "Posicao ", k, ": ", leituras#k.
<~
```

### 5.5. Chamada de Função (`exec`)
Toda invocação de função definida pelo usuário exige o prefixo `exec` e argumentos delimitados por `| ... |` (ou `||` quando não houver argumentos).

```hydrex
var media_final : dec.
media_final #= exec calcular_media|leituras, 15|.
exec registrar||.
```

---

## 6. Declaração de Função, Escopo e Constantes (Item 3.1.V)

### 6.1. Escopo Global e Constantes (`fixo`)
* **Escopo global:** declarações (`var`, `fixo`, `molde`) fora de qualquer bloco `rotina` são globais e acessíveis em todo o programa.
* **Constantes (`fixo`):** exigem inicialização imediata com `#=` na declaração e são imutáveis. O tipo é indicado com a palavra `como`: `fixo NOME como tipo #= valor.`

### 6.2. Declaração de Função (`rotina`) e Escopo Local
* Declaradas com `rotina nome |param1 como tipo1, ...| -> tipo_retorno ~> ... <~`.
* Os parâmetros usam a palavra `como` (e não `:`), mantendo a forma `nome : tipo` exclusiva do item I.
* Para sub-rotinas sem parâmetros, utiliza-se `||` (ex: `rotina principal || -> vazio`).
* Procedimentos sem retorno declaram `-> vazio`.
* O retorno é realizado pela sentença `devolver expr.` (ou `devolver.` em rotinas `vazio`).
* Declarações internas ao bloco `~> ... <~` pertencem estritamente ao **escopo local**.

```hydrex
$& Escopo Global &$
fixo FATOR_ESCALA como dec #= 1.5.
var chamadas_globais : num.

rotina calcular_media |dados como lista{dec, 15}, qtd como num| -> dec ~>
    $& Escopo Local &$
    var soma : dec.
    var idx : num.
    soma #= 0.0.

    varrer idx de 0 ate qtd - 1 ~>
        soma #= soma + (dados#idx * FATOR_ESCALA).
    <~

    incr chamadas_globais.
    devolver soma / para_dec|qtd|.
<~

rotina principal || -> vazio ~>
    chamadas_globais #= 0.
    var valores : lista{dec, 15}.
    var j : num.
    var resultado : dec.

    varrer j de 0 ate 14 ~>
        capturar -> valores#j.
    <~

    resultado #= exec calcular_media|valores, 15|.
    emitir <- "Media ponderada: ", resultado.
<~
```

---

## 7. Gramática Livre de Contexto (EBNF)

```ebnf
(* ---------- Léxico ---------- *)
ID              ::= LETRA { LETRA | DIGITO | "_" } ;
INT_LIT         ::= DIGITO { DIGITO } ;
DEC_LIT         ::= DIGITO { DIGITO } "." DIGITO { DIGITO } ;
TXT_LIT         ::= '"' { CARACTERE_NAO_ASPAS | '\"' | '\\' | '\n' } '"' ;
COMENTARIO      ::= "$&" { QUALQUER_CARACTERE } "&$" ;   (* ignorado pelo lexer *)

(* ---------- Estrutura ---------- *)
programa        ::= { declaracao_top } ;
declaracao_top  ::= decl_molde | decl_const | decl_var | decl_rotina ;

decl_molde      ::= "molde" ID "~>" { campo_molde } "<~" ;
campo_molde     ::= ID ":" tipo "." ;

decl_const      ::= "fixo" ID "como" tipo "#=" expressao "." ;
decl_var        ::= "var" ID ":" tipo "." ;

tipo            ::= "num" | "dec" | "txt" | "bit" | ID
                  | "lista" "{" tipo "," INT_LIT "}" ;

decl_rotina     ::= "rotina" ID "|" [ lista_params ] "|" "->" tipo_retorno "~>" { sentenca } "<~" ;
lista_params    ::= param { "," param } ;
param           ::= ID "como" tipo ;
tipo_retorno    ::= tipo | "vazio" ;

(* ---------- Sentenças ---------- *)
sentenca        ::= decl_var | decl_const | atribuicao | incremento | entrada | saida
                  | condicional | laco_ciclo | laco_varrer | chamada_proc | retorno ;

atribuicao      ::= alvo "#=" expressao "." ;
alvo            ::= ID { "#" indice | "@" ID } ;
indice          ::= INT_LIT | ID | "(" expressao ")" ;

incremento      ::= ( "incr" | "decr" ) alvo "." ;

entrada         ::= "capturar" "->" alvo "." ;
saida           ::= "emitir" "<-" expressao { "," expressao } "." ;

condicional     ::= "caso" expressao "~>" { sentenca } "<~" [ "senao" "~>" { sentenca } "<~" ] ;
laco_ciclo      ::= "ciclo" expressao "~>" { sentenca } "<~" ;
laco_varrer     ::= "varrer" ID "de" expressao "ate" expressao "~>" { sentenca } "<~" ;

chamada_proc    ::= "exec" ID "|" [ lista_args ] "|" "." ;
chamada_func    ::= "exec" ID "|" [ lista_args ] "|" ;
lista_args      ::= expressao { "," expressao } ;
retorno         ::= "devolver" [ expressao ] "." ;

(* ---------- Expressões ---------- *)
expressao       ::= expr_ou ;
expr_ou         ::= expr_e { "ou" expr_e } ;
expr_e          ::= expr_rel { "e" expr_rel } ;
expr_rel        ::= expr_add [ ( "=?" | "!=?" | "<" | ">" | "<=" | ">=" ) expr_add ] ;   (* não associativo *)
expr_add        ::= expr_mul { ( "+" | "-" ) expr_mul } ;
expr_mul        ::= expr_pot { ( "*" | "/" | "%" ) expr_pot } ;
expr_pot        ::= expr_un [ "^" expr_pot ] ;
expr_un         ::= ( "minus" | "nao" ) expr_un | primaria ;
primaria        ::= INT_LIT | DEC_LIT | TXT_LIT | "verdade" | "falso"
                  | alvo | chamada_func | chamada_nativa | "(" expressao ")" ;
chamada_nativa  ::= ( "tamanho" | "para_num" | "para_dec" | "raiz" ) "|" expressao "|" ;
```

---

## 8. Resumo das Alterações em Relação à Versão Anterior

| # | Alteração | Motivo |
| :-- | :--- | :--- |
| 1 | Parâmetros de `rotina` e constantes `fixo` passam a usar `nome como tipo` | A forma `nome : tipo` ficava repetida nos itens I e V |
| 2 | Tipo vetor passa de `lista[T, N]` para `lista{T, N}`, e a indexação passa de `v[i]` para `v#i` | `[ ]` ficava repetido nos itens I, II e IV; agora a linguagem não usa colchetes e a indexação é definida só no item IV |
| 3 | `inc`/`dec` renomeados para `incr`/`decr` | `dec` era ao mesmo tempo tipo (item I) e operador (item II) |
| 4 | Negação aritmética unária `~` substituída pela palavra-chave `minus` | Elimina proximidade léxica com o fechamento de bloco `<~` (`a < ~b`) e reserva `~` exclusivamente aos blocos `~>` e `<~` |
| 5 | Criada a sentença `incremento ::= ( "incr" \| "decr" ) alvo "."` e removidos `incr`/`decr` de `expr_un` | Os exemplos usavam `incr i.` sem regra na EBNF, e a regra antiga aceitava incremento de literais |
| 6 | Definido `DEC_LIT ::= DIGITO+ "." DIGITO+` | Colisão entre ponto decimal e terminador de sentença |
| 7 | Regra de casamento mais longo para `~>` e `<~` | Garante reconhecimento direto dos delimitadores de bloco no lexer |
| 8 | Relacionais declarados não associativos na tabela | A tabela dizia "esquerda → direita", mas a gramática os tornava não associativos |
| 9 | Fechamento de comentário corrigido para `&$` | Havia um espaço sobrando |
| 10 | `\|\|` definido como dois tokens `\|` | O texto tratava `\|\|` como token, mas a EBNF usava `"\|"` |
| 11 | Adicionada lista completa de palavras reservadas (incluindo `minus` e `nao`) e escapes de `txt` | Completude léxica da especificação |