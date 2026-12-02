#!/usr/bin/env python3
"""
Compilador da Linguagem Hydrex (.hyd) -> LLVM IR -> Executável Nativo (Windows e Linux)
Disciplina: Compiladores (Etapa 3.2)
"""

import sys
import re
import os
import shutil
import platform
import subprocess
import tempfile
from dataclasses import dataclass
from typing import List, Optional, Dict, Any, Tuple

# Garante leitura e escrita em UTF-8 no Windows (CMD/PowerShell) e Linux
if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


# ==============================================================================
# EXCEÇÃO DE COMPILAÇÃO
# ==============================================================================
class HydrexError(Exception):
    def __init__(self, fase: str, linha: int, mensagem: str):
        self.fase = fase
        self.linha = linha
        self.mensagem = mensagem
        super().__init__(f"Erro {fase} na linha {linha}: {mensagem}")


# ==============================================================================
# 1. ANALISADOR LÉXICO (LEXER)
# ==============================================================================
KEYWORDS = {
    "var", "fixo", "molde", "rotina", "devolver", "vazio", "exec",
    "caso", "senao", "ciclo", "varrer", "de", "ate",
    "capturar", "emitir", "incr", "decr", "minus", "nao", "e", "ou",
    "verdade", "falso", "como", "num", "dec", "txt", "bit", "lista",
    "tamanho", "para_num", "para_dec", "raiz"
}
# Tabela de tokens com ordem estratégica (Maximal Munch / Casamento mais longo):
# Tokens compostos (ex: DEC_LIT '3.14', ASSIGN '#=', NEQ '!=?') precedem os simples
# para evitar quebra indevida em sub-tokens durante a varredura da regex.
TOKEN_SPECS = [
    ("DEC_LIT",   r"[0-9]+\.[0-9]+"),
    ("INT_LIT",   r"[0-9]+"),
    ("TXT_LIT",   r'"(?:[^"\\\n]|\\["\\n])*"'),
    ("ID",        r"[a-zA-Z_][a-zA-Z0-9_]*"),
    ("BLK_OPEN",  r"~>"),
    ("BLK_CLOSE", r"<~"),
    ("ASSIGN",    r"#="),
    ("ARROW_R",   r"->"),
    ("ARROW_L",   r"<-"),
    ("EQ",        r"=\?"),
    ("NEQ",       r"!=\?"),
    ("LE",        r"<="),
    ("GE",        r">="),
    ("LT",        r"<"),
    ("GT",        r">"),
    ("PLUS",      r"\+"),
    ("MINUS",     r"-"),
    ("MUL",       r"\*"),
    ("DIV",       r"/"),
    ("MOD",       r"%"),
    ("POW",       r"\^"),
    ("HASH",      r"#"),
    ("AT",        r"@"),
    ("COLON",     r":"),
    ("COMMA",     r","),
    ("DOT",       r"\."),
    ("PIPE",      r"\|"),
    ("LPAREN",    r"\("),
    ("RPAREN",    r"\)"),
    ("LBRACE",    r"\{"),
    ("RBRACE",    r"\}"),
]
# Compila todas as regras léxicas em uma única expressão regular com grupos nomeados,
# garantindo reconhecimento linear O(n) e identificação imediata do tipo de token.
MASTER_REGEX = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in TOKEN_SPECS))


@dataclass
class Token:
    tipo: str
    valor: str
    linha: int


def tokenize(codigo: str) -> List[Token]:
    tokens: List[Token] = []
    pos = 0
    linha = 1
    n = len(codigo)

    while pos < n:
        ch = codigo[pos]

        # Espaços e tabulações
        if ch in " \t\r":
            pos += 1
            continue

        # Quebra de linha
        if ch == "\n":
            linha += 1
            pos += 1
            continue

        # Comentários $& ... &$
        if codigo.startswith("$&", pos):
            linha_inicio = linha
            fim = codigo.find("&$", pos + 2)
            if fim == -1:
                raise HydrexError("Léxico", linha_inicio, "Comentário '$&' não fechado antes do fim do arquivo.")
            bloco_coment = codigo[pos:fim + 2]
            linha += bloco_coment.count("\n")
            pos = fim + 2
            continue

        # Literal de texto malformado
        # Desambiguação léxica: palavras que casam com o padrão de identificador (ID),
        # mas pertencem ao conjunto de palavras reservadas (KEYWORDS), são promovidas.
        if ch == '"':
            m_str = re.match(r'"(?:[^"\\\n]|\\["\\n])*"', codigo[pos:])
            if not m_str:
                raise HydrexError("Léxico", linha, "Literal de texto (string) malformado ou não fechado.")

        # Casamento mais longo dos tokens regulares
        match = MASTER_REGEX.match(codigo, pos)
        if not match:
            raise HydrexError("Léxico", linha, f"Caractere ou sequência inválida: '{codigo[pos]}'")

        tipo = match.lastgroup
        valor = match.group(tipo)

        if tipo == "ID" and valor in KEYWORDS:
            tipo = valor.upper()

        tokens.append(Token(tipo, valor, linha))
        pos = match.end()

    tokens.append(Token("EOF", "", linha))
    return tokens


# ==============================================================================
# 2. NÓS DA ÁRVORE SINTÁTICA ABSTRATA (AST)
# ==============================================================================
# Representação interna dos tipos da Hydrex (primitivos, 'lista{T, N}' e 'molde').
# Implementa __eq__ estrutural para validação de compatibilidade na análise semântica.
@dataclass  # "num", "dec", "txt", "bit", "vazio", "lista" ou nome de molde
class TipoNo:
    nome: str
    elem_tipo: Optional['TipoNo'] = None
    tamanho: Optional[int] = None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TipoNo):
            return False
        return (
            self.nome == other.nome
            and self.elem_tipo == other.elem_tipo
            and self.tamanho == other.tamanho
        )

    def __str__(self) -> str:
        if self.nome == "lista":
            return f"lista{{{self.elem_tipo}, {self.tamanho}}}"
        return self.nome


@dataclass
class CampoMolde:
    nome: str
    tipo: TipoNo
    linha: int


@dataclass
class DeclMolde:
    nome: str
    campos: List[CampoMolde]
    linha: int


@dataclass
class DeclVar:
    nome: str
    tipo: TipoNo
    linha: int


@dataclass
class DeclConst:
    nome: str
    tipo: TipoNo
    valor: Any
    linha: int


@dataclass
class Parametro:
    nome: str
    tipo: TipoNo
    linha: int


@dataclass
class DeclRotina:
    nome: str
    params: List[Parametro]
    retorno: TipoNo
    corpo: List[Any]
    linha: int


@dataclass
class Alvo:
    base: str
    acessos: List[Tuple[str, Any]]
    linha: int
    tipo_inferido: Optional[TipoNo] = None


@dataclass
class Atribuicao:
    alvo: Alvo
    expr: Any
    linha: int


@dataclass
class Incremento:
    op: str
    alvo: Alvo
    linha: int


@dataclass
class Capturar:
    alvo: Alvo
    linha: int


@dataclass
class Emitir:
    exprs: List[Any]
    linha: int


@dataclass
class Caso:
    cond: Any
    entao: List[Any]
    senao: List[Any]
    linha: int


@dataclass
class Ciclo:
    cond: Any
    corpo: List[Any]
    linha: int


@dataclass
class Varrer:
    var_nome: str
    inicio: Any
    fim: Any
    corpo: List[Any]
    linha: int


@dataclass
class ChamadaRotina:
    nome: str
    args: List[Any]
    como_sentenca: bool
    linha: int
    tipo_inferido: Optional[TipoNo] = None


@dataclass
class ChamadaNativa:
    nome: str
    arg: Any
    linha: int
    tipo_inferido: Optional[TipoNo] = None


@dataclass
class Devolver:
    expr: Optional[Any]
    linha: int

# Nó de expressão binária na AST: armazena a linha de origem (para diagnóstico) e
# o campo 'tipo_inferido', preenchido pelo semântico e consumido pelo gerador LLVM.
@dataclass
class BinOp:
    op: str
    esq: Any
    dir: Any
    linha: int
    tipo_inferido: Optional[TipoNo] = None # Preenchido no Semântico e lido no LLVMCodeGen


@dataclass
class UnOp:
    op: str
    expr: Any
    linha: int
    tipo_inferido: Optional[TipoNo] = None


@dataclass
class Literal:
    tipo_nome: str
    valor: Any
    linha: int
    tipo_inferido: Optional[TipoNo] = None


@dataclass
class Programa:
    declaracoes: List[Any]


# ==============================================================================
# 3. ANALISADOR SINTÁTICO (PARSER LL(1) DESCENDENTE RECURSIVO)
# ==============================================================================
# Analisador Sintático Descendente Recursivo Preditivo LL(1):
# Decide cada regra da gramática olhando apenas 1 token à frente (self.atual()),
# sem necessidade de retrocesso (backtracking).
class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0
        self.decls_parciais: List[Any] = []
        self.rotina_em_curso: Optional[DeclRotina] = None

    def obter_ast_parcial(self) -> Programa:
        decls = list(self.decls_parciais)
        if self.rotina_em_curso is not None:
            decls.append(self.rotina_em_curso)
        return Programa(decls)

    def atual(self) -> Token:
        return self.tokens[self.pos]

    def consumir(self, tipo_esperado: str, msg: Optional[str] = None) -> Token:
        tok = self.atual()
        if tok.tipo == tipo_esperado:
            self.pos += 1
            return tok
        erro_msg = msg or f"Esperado token '{tipo_esperado}', mas encontrado '{tok.valor or tok.tipo}'."
        raise HydrexError("Sintático", tok.linha, erro_msg)
# Nível raiz do programa: restringe declarações globais exclusivamente a 'molde',
# 'fixo', 'var' ou 'rotina', rejeitando sentenças soltas fora de escopo de rotina.
    def parse(self) -> Programa:
        self.decls_parciais = []
        while self.atual().tipo != "EOF":
            tok = self.atual()
            if tok.tipo == "MOLDE":
                self.decls_parciais.append(self.parse_decl_molde())
            elif tok.tipo == "FIXO":
                self.decls_parciais.append(self.parse_decl_const())
            elif tok.tipo == "VAR":
                self.decls_parciais.append(self.parse_decl_var())
            elif tok.tipo == "ROTINA":
                self.decls_parciais.append(self.parse_decl_rotina())
            else:
                raise HydrexError(
                    "Sintático", tok.linha,
                    f"Declaração de nível superior inválida iniciada por '{tok.valor}'. Esperado 'molde', 'fixo', 'var' ou 'rotina'."
                )
        return Programa(self.decls_parciais)

    def parse_decl_molde(self) -> DeclMolde:
        tok_m = self.consumir("MOLDE")
        nome = self.consumir("ID", "Esperado identificador após 'molde'.").valor
        self.consumir("BLK_OPEN", "Esperado '~>' na abertura do molde.")
        campos = []
        while self.atual().tipo != "BLK_CLOSE":
            if self.atual().tipo == "EOF":
                raise HydrexError("Sintático", tok_m.linha, f"Bloco do molde '{nome}' não foi fechado com '<~'.")
            tok_c = self.consumir("ID", "Esperado nome de campo no molde.")
            self.consumir("COLON", "Esperado ':' após o nome do campo.")
            tipo = self.parse_tipo()
            self.consumir("DOT", "Esperado '.' ao final da declaração do campo.")
            campos.append(CampoMolde(tok_c.valor, tipo, tok_c.linha))
        self.consumir("BLK_CLOSE")
        return DeclMolde(nome, campos, tok_m.linha)

    def parse_decl_const(self) -> DeclConst:
        tok_f = self.consumir("FIXO")
        nome = self.consumir("ID", "Esperado identificador após 'fixo'.").valor
        self.consumir("COMO", "Esperado 'como' na declaração de constante.")
        tipo = self.parse_tipo()
        self.consumir("ASSIGN", "Esperado '#=' para inicializar a constante.")
        valor = self.parse_expressao()
        self.consumir("DOT", "Esperado '.' ao final da declaração de constante.")
        return DeclConst(nome, tipo, valor, tok_f.linha)

    def parse_decl_var(self) -> DeclVar:
        tok_v = self.consumir("VAR")
        nome = self.consumir("ID", "Esperado identificador após 'var'.").valor
        self.consumir("COLON", "Esperado ':' na declaração de variável.")
        tipo = self.parse_tipo()
        self.consumir("DOT", "Esperado '.' ao final da declaração de variável.")
        return DeclVar(nome, tipo, tok_v.linha)

    def parse_tipo(self) -> TipoNo:
        tok = self.atual()
        if tok.tipo in ("NUM", "DEC", "TXT", "BIT"):
            self.pos += 1
            return TipoNo(tok.valor)
        if tok.tipo == "ID":
            self.pos += 1
            return TipoNo(tok.valor)
        if tok.tipo == "LISTA":
            self.pos += 1
            self.consumir("LBRACE", "Esperado '{' após 'lista'.")
            elem_tipo = self.parse_tipo()
            self.consumir("COMMA", "Esperado ',' separando o tipo e o tamanho da lista.")
            tam_tok = self.consumir("INT_LIT", "O tamanho da lista deve ser um literal inteiro.")
            self.consumir("RBRACE", "Esperado '}' fechando a definição de 'lista'.")
            return TipoNo("lista", elem_tipo=elem_tipo, tamanho=int(tam_tok.valor))
        raise HydrexError("Sintático", tok.linha, f"Tipo inválido: '{tok.valor}'.")

    def parse_decl_rotina(self) -> DeclRotina:
        tok_r = self.consumir("ROTINA")
        nome = self.consumir("ID", "Esperado nome da rotina após 'rotina'.").valor
        self.consumir("PIPE", "Esperado '|' abrindo a lista de parâmetros.")
        params = []
        if self.atual().tipo != "PIPE":
            params.append(self.parse_param())
            while self.atual().tipo == "COMMA":
                self.consumir("COMMA")
                params.append(self.parse_param())
        self.consumir("PIPE", "Esperado '|' fechando a lista de parâmetros.")
        self.consumir("ARROW_R", "Esperado '->' antes do tipo de retorno.")
        if self.atual().tipo == "VAZIO":
            self.consumir("VAZIO")
            retorno = TipoNo("vazio")
        else:
            retorno = self.parse_tipo()
        self.consumir("BLK_OPEN", "Esperado '~>' abrindo o corpo da rotina.")
        corpo: List[Any] = []
        rot = DeclRotina(nome, params, retorno, corpo, tok_r.linha)
        self.rotina_em_curso = rot
        self.parse_bloco_sentencas(tok_r.linha, f"rotina '{nome}'", corpo)
        self.consumir("BLK_CLOSE")
        self.rotina_em_curso = None
        return rot

    def parse_param(self) -> Parametro:
        tok_p = self.consumir("ID", "Esperado nome do parâmetro.")
        self.consumir("COMO", "Esperado 'como' após o nome do parâmetro.")
        tipo = self.parse_tipo()
        return Parametro(tok_p.valor, tipo, tok_p.linha)

    def parse_bloco_sentencas(
        self, linha_abertura: int, contexto: str, destino: Optional[List[Any]] = None
    ) -> List[Any]:
        sents = destino if destino is not None else []
        while self.atual().tipo != "BLK_CLOSE":
            if self.atual().tipo == "EOF":
                raise HydrexError("Sintático", linha_abertura, f"Bloco de {contexto} não fechado com '<~'.")
            sents.append(self.parse_sentenca())
        return sents

    def parse_sentenca(self) -> Any:
        tok = self.atual()
        if tok.tipo == "VAR":
            return self.parse_decl_var()
        if tok.tipo == "FIXO":
            return self.parse_decl_const()
        if tok.tipo == "ID":
            return self.parse_atribuicao()
        if tok.tipo in ("INCR", "DECR"):
            return self.parse_incremento()
        if tok.tipo == "CAPTURAR":
            return self.parse_entrada()
        if tok.tipo == "EMITIR":
            return self.parse_saida()
        if tok.tipo == "CASO":
            return self.parse_condicional()
        if tok.tipo == "CICLO":
            return self.parse_ciclo()
        if tok.tipo == "VARRER":
            return self.parse_varrer()
        if tok.tipo == "EXEC":
            chamada = self.parse_chamada_rotina(como_sentenca=True)
            self.consumir("DOT", "Esperado '.' após chamada de rotina.")
            return chamada
        if tok.tipo == "DEVOLVER":
            return self.parse_devolver()
        raise HydrexError("Sintático", tok.linha, f"Sentença inesperada iniciada por '{tok.valor}'.")
# Resolve acessos encadeados a estruturas compostas (ex: turma#0@nota),
# combinando indexação de listas ('#') e acesso a campos de moldes ('@').
    def parse_alvo(self) -> Alvo:
        tok_id = self.consumir("ID", "Esperado identificador de variável.")
        acessos: List[Tuple[str, Any]] = []
        while self.atual().tipo in ("HASH", "AT"):
            if self.atual().tipo == "HASH":
                self.consumir("HASH")
                idx_expr = self.parse_indice()
                acessos.append(("index", idx_expr))
            elif self.atual().tipo == "AT":
                self.consumir("AT")
                campo_tok = self.consumir("ID", "Esperado nome do campo após '@'.")
                acessos.append(("campo", campo_tok.valor))
        return Alvo(tok_id.valor, acessos, tok_id.linha)

    def parse_indice(self) -> Any:
        tok = self.atual()
        if tok.tipo == "INT_LIT":
            self.pos += 1
            return Literal("num", int(tok.valor), tok.linha)
        if tok.tipo == "ID":
            self.pos += 1
            return Alvo(tok.valor, [], tok.linha)
        if tok.tipo == "LPAREN":
            self.consumir("LPAREN")
            expr = self.parse_expressao()
            self.consumir("RPAREN", "Esperado ')' fechando o índice da lista.")
            return expr
        raise HydrexError(
            "Sintático", tok.linha,
            "Índice após '#' deve ser um literal inteiro, identificador ou expressão entre parênteses."
        )

    def parse_atribuicao(self) -> Atribuicao:
        alvo = self.parse_alvo()
        self.consumir("ASSIGN", "Esperado '#=' na sentença de atribuição.")
        expr = self.parse_expressao()
        self.consumir("DOT", "Esperado '.' ao final da atribuição.")
        return Atribuicao(alvo, expr, alvo.linha)

    def parse_incremento(self) -> Incremento:
        tok_op = self.consumir(self.atual().tipo)
        alvo = self.parse_alvo()
        self.consumir("DOT", f"Esperado '.' após '{tok_op.valor}'.")
        return Incremento(tok_op.valor, alvo, tok_op.linha)

    def parse_entrada(self) -> Capturar:
        tok = self.consumir("CAPTURAR")
        self.consumir("ARROW_R", "Esperado '->' após 'capturar'.")
        alvo = self.parse_alvo()
        self.consumir("DOT", "Esperado '.' ao final de 'capturar'.")
        return Capturar(alvo, tok.linha)

    def parse_saida(self) -> Emitir:
        tok = self.consumir("EMITIR")
        self.consumir("ARROW_L", "Esperado '<-' após 'emitir'.")
        exprs = [self.parse_expressao()]
        while self.atual().tipo == "COMMA":
            self.consumir("COMMA")
            exprs.append(self.parse_expressao())
        self.consumir("DOT", "Esperado '.' ao final de 'emitir'.")
        return Emitir(exprs, tok.linha)

    def parse_condicional(self) -> Caso:
        tok = self.consumir("CASO")
        cond = self.parse_expressao()
        self.consumir("BLK_OPEN", "Esperado '~>' após a condição de 'caso'.")
        entao = self.parse_bloco_sentencas(tok.linha, "caso")
        self.consumir("BLK_CLOSE")
        senao = []
        if self.atual().tipo == "SENAO":
            tok_s = self.consumir("SENAO")
            self.consumir("BLK_OPEN", "Esperado '~>' após 'senao'.")
            senao = self.parse_bloco_sentencas(tok_s.linha, "senao")
            self.consumir("BLK_CLOSE")
        return Caso(cond, entao, senao, tok.linha)

    def parse_ciclo(self) -> Ciclo:
        tok = self.consumir("CICLO")
        cond = self.parse_expressao()
        self.consumir("BLK_OPEN", "Esperado '~>' após a condição de 'ciclo'.")
        corpo = self.parse_bloco_sentencas(tok.linha, "ciclo")
        self.consumir("BLK_CLOSE")
        return Ciclo(cond, corpo, tok.linha)

    def parse_varrer(self) -> Varrer:
        tok = self.consumir("VARRER")
        var_tok = self.consumir("ID", "Esperado identificador de controle após 'varrer'.")
        self.consumir("DE", "Esperado 'de' na estrutura 'varrer'.")
        inicio = self.parse_expressao()
        self.consumir("ATE", "Esperado 'ate' na estrutura 'varrer'.")
        fim = self.parse_expressao()
        self.consumir("BLK_OPEN", "Esperado '~>' abrindo o bloco de 'varrer'.")
        corpo = self.parse_bloco_sentencas(tok.linha, "varrer")
        self.consumir("BLK_CLOSE")
        return Varrer(var_tok.valor, inicio, fim, corpo, tok.linha)

    def parse_chamada_rotina(self, como_sentenca: bool) -> ChamadaRotina:
        tok = self.consumir("EXEC")
        nome_tok = self.consumir("ID", "Esperado nome da rotina após 'exec'.")
        self.consumir("PIPE", "Esperado '|' abrindo os argumentos da rotina.")
        args = []
        if self.atual().tipo != "PIPE":
            args.append(self.parse_expressao())
            while self.atual().tipo == "COMMA":
                self.consumir("COMMA")
                args.append(self.parse_expressao())
        self.consumir("PIPE", "Esperado '|' fechando os argumentos da rotina.")
        return ChamadaRotina(nome_tok.valor, args, como_sentenca, tok.linha)

    def parse_devolver(self) -> Devolver:
        tok = self.consumir("DEVOLVER")
        if self.atual().tipo == "DOT":
            self.consumir("DOT")
            return Devolver(None, tok.linha)
        expr = self.parse_expressao()
        self.consumir("DOT", "Esperado '.' ao final de 'devolver'.")
        return Devolver(expr, tok.linha)

    # --- Precedência de Expressões ---
    def parse_expressao(self) -> Any:
        return self.parse_ou()

    def parse_ou(self) -> Any:
        node = self.parse_e()
        while self.atual().tipo == "OU":
            op = self.consumir("OU")
            dir_node = self.parse_e()
            node = BinOp("ou", node, dir_node, op.linha)
        return node

    def parse_e(self) -> Any:
        node = self.parse_rel()
        while self.atual().tipo == "E":
            op = self.consumir("E")
            dir_node = self.parse_rel()
            node = BinOp("e", node, dir_node, op.linha)
        return node
# Operadores relacionais são não associativos (usa 'if' em vez de 'while') e
# bloqueiam explicitamente o encadeamento de comparações (ex: 'a < b < c').
    def parse_rel(self) -> Any:
        node = self.parse_add()
        if self.atual().tipo in ("EQ", "NEQ", "LT", "GT", "LE", "GE"):
            op = self.consumir(self.atual().tipo)
            dir_node = self.parse_add()
            if self.atual().tipo in ("EQ", "NEQ", "LT", "GT", "LE", "GE"):
                raise HydrexError(
                    "Sintático", self.atual().linha,
                    "Operadores relacionais são não associativos e não podem ser encadeados."
                )
            node = BinOp(op.valor, node, dir_node, op.linha)
        return node
# Eliminação de recursão à esquerda via laço 'while' loop interativo (não recursivo): preserva a associatividade
# à esquerda ((a + b) + c) sem risco de estouro de pilha (stack overflow).
    def parse_add(self) -> Any:
        node = self.parse_mul()
        while self.atual().tipo in ("PLUS", "MINUS"):
            op = self.consumir(self.atual().tipo)
            dir_node = self.parse_mul()
            node = BinOp(op.valor, node, dir_node, op.linha)
        return node

    def parse_mul(self) -> Any:
        node = self.parse_pot()
        while self.atual().tipo in ("MUL", "DIV", "MOD"):
            op = self.consumir(self.atual().tipo)
            dir_node = self.parse_pot()
            node = BinOp(op.valor, node, dir_node, op.linha)
        return node

    def parse_pot(self) -> Any:
        node = self.parse_un()
        if self.atual().tipo == "POW":
            op = self.consumir("POW")
            dir_node = self.parse_pot()
            node = BinOp("^", node, dir_node, op.linha)
        return node
# Potenciação ('^') implementada com recursão à direita (self.parse_pot()),
# garantindo que '2 ^ 3 ^ 2' seja agrupado como '2 ^ (3 ^ 2)'.
    def parse_un(self) -> Any:
        if self.atual().tipo in ("MINUS", "NAO"):
            if self.atual().valor == "-":
                raise HydrexError("Sintático", self.atual().linha, "Use 'minus' para negação aritmética unária.")
            op = self.consumir(self.atual().tipo)
            expr = self.parse_un()
            return UnOp(op.valor, expr, op.linha)
        return self.parse_primaria()

    def parse_primaria(self) -> Any:
        tok = self.atual()
        if tok.tipo == "INT_LIT":
            self.pos += 1
            return Literal("num", int(tok.valor), tok.linha)
        if tok.tipo == "DEC_LIT":
            self.pos += 1
            return Literal("dec", float(tok.valor), tok.linha)
        if tok.tipo == "TXT_LIT":
            self.pos += 1
            texto = tok.valor[1:-1].replace(r'\"', '"').replace(r'\n', '\n').replace(r'\\', '\\')
            return Literal("txt", texto, tok.linha)
        if tok.tipo == "VERDADE":
            self.pos += 1
            return Literal("bit", True, tok.linha)
        if tok.tipo == "FALSO":
            self.pos += 1
            return Literal("bit", False, tok.linha)
        if tok.tipo == "ID":
            return self.parse_alvo()
        if tok.tipo == "EXEC":
            return self.parse_chamada_rotina(como_sentenca=False)
        if tok.tipo in ("TAMANHO", "PARA_NUM", "PARA_DEC", "RAIZ"):
            self.pos += 1
            self.consumir("PIPE", f"Esperado '|' após função nativa '{tok.valor}'.")
            arg = self.parse_expressao()
            self.consumir("PIPE", f"Esperado '|' fechando chamada de '{tok.valor}'.")
            return ChamadaNativa(tok.valor, arg, tok.linha)
        if tok.tipo == "LPAREN":
            self.consumir("LPAREN")
            expr = self.parse_expressao()
            self.consumir("RPAREN", "Esperado ')' fechando expressão agrupada.")
            return expr
        raise HydrexError("Sintático", tok.linha, f"Expressão inválida próxima a '{tok.valor or tok.tipo}'.")
# Hierarquia de precedência de expressões (da menor para a maior prioridade):
# parse_ou -> parse_e -> parse_rel -> parse_add -> parse_mul -> parse_pot -> parse_un -> parse_primaria

# ==============================================================================
# 4. ANALISADOR SEMÂNTICO
# ==============================================================================
@dataclass
class Simbolo:
    nome: str
    categoria: str
    tipo: TipoNo
    mutavel: bool
    global_scope: bool

# Gerencia a tabela de símbolos em pilha de escopos (self.escopos[0] = global),
# o dicionário de layouts de 'molde's e as assinaturas das 'rotina's.

class SemanticAnalyzer:
    def __init__(self):
        self.escopos: List[Dict[str, Simbolo]] = [{}]
        self.moldes: Dict[str, Dict[str, Tuple[int, TipoNo]]] = {}
        self.rotinas: Dict[str, DeclRotina] = {}
        self.rotina_atual: Optional[DeclRotina] = None
        self.encontrou_devolver: bool = False

    def entrar_escopo(self):
        self.escopos.append({})

    def sair_escopo(self):
        self.escopos.pop()

    def declarar(self, sim: Simbolo, linha: int):
        if sim.nome in self.escopos[-1]:
            raise HydrexError("Semântico", linha, f"Identificador '{sim.nome}' já declarado neste escopo.")
        self.escopos[-1][sim.nome] = sim

    def buscar(self, nome: str, linha: int) -> Simbolo:
        for escopo in reversed(self.escopos):
            if nome in escopo:
                return escopo[nome]
        raise HydrexError("Semântico", linha, f"Identificador '{nome}' não foi declarado.")

    def validar_tipo_existe(self, tipo: TipoNo, linha: int):
        if tipo.nome in ("num", "dec", "txt", "bit", "vazio"):
            return
        if tipo.nome == "lista":
            if tipo.tamanho is None or tipo.tamanho <= 0:
                raise HydrexError("Semântico", linha, "O tamanho de uma 'lista' deve ser maior que zero.")
            assert tipo.elem_tipo is not None
            self.validar_tipo_existe(tipo.elem_tipo, linha)
            return
        if tipo.nome not in self.moldes:
            raise HydrexError("Semântico", linha, f"Tipo ou molde '{tipo.nome}' desconhecido.")
# Análise semântica em 4 passadas sobre a AST:
# 1) Registra nomes de moldes; 2) Valida tipos dos campos;
# 3) Registra assinaturas de rotinas (habilitando recursão/chamadas mútuas) e 'principal';
# 4) Valida variáveis/constantes globais e os corpos das rotinas.
    def analisar(self, prog: Programa):
        for decl in prog.declaracoes:
            if isinstance(decl, DeclMolde):
                if decl.nome in self.moldes:
                    raise HydrexError("Semântico", decl.linha, f"Molde '{decl.nome}' já definido.")
                campos_dict: Dict[str, Tuple[int, TipoNo]] = {}
                for idx, campo in enumerate(decl.campos):
                    if campo.nome in campos_dict:
                        raise HydrexError("Semântico", campo.linha, f"Campo '{campo.nome}' duplicado no molde '{decl.nome}'.")
                    campos_dict[campo.nome] = (idx, campo.tipo)
                self.moldes[decl.nome] = campos_dict

        for decl in prog.declaracoes:
            if isinstance(decl, DeclMolde):
                for campo in decl.campos:
                    self.validar_tipo_existe(campo.tipo, campo.linha)

        for decl in prog.declaracoes:
            if isinstance(decl, DeclRotina):
                if decl.nome in self.rotinas:
                    raise HydrexError("Semântico", decl.linha, f"Rotina '{decl.nome}' já declarada.")
                self.validar_tipo_existe(decl.retorno, decl.linha)
                for p in decl.params:
                    self.validar_tipo_existe(p.tipo, p.linha)
                self.rotinas[decl.nome] = decl

        if "principal" not in self.rotinas:
            raise HydrexError("Semântico", 1, "Ponto de entrada obrigatório 'rotina principal || -> vazio' não encontrado.")
        rot_prin = self.rotinas["principal"]
        if len(rot_prin.params) != 0 or rot_prin.retorno.nome != "vazio":
            raise HydrexError("Semântico", rot_prin.linha, "A rotina 'principal' não deve ter parâmetros e deve retornar 'vazio'.")

        for decl in prog.declaracoes:
            if isinstance(decl, DeclVar):
                self.validar_tipo_existe(decl.tipo, decl.linha)
                self.declarar(Simbolo(decl.nome, "VAR", decl.tipo, True, True), decl.linha)
            elif isinstance(decl, DeclConst):
                self.validar_tipo_existe(decl.tipo, decl.linha)
                t_val = self.inferir_expr(decl.valor)
                if t_val != decl.tipo:
                    raise HydrexError("Semântico", decl.linha, f"Tipo incompatível na constante '{decl.nome}': esperado '{decl.tipo}', obtido '{t_val}'.")
                self.declarar(Simbolo(decl.nome, "CONST", decl.tipo, False, True), decl.linha)
            elif isinstance(decl, DeclRotina):
                self.analisar_rotina(decl)

    def analisar_rotina(self, rot: DeclRotina):
        self.rotina_atual = rot
        self.encontrou_devolver = False
        self.entrar_escopo()
        for p in rot.params:
            self.declarar(Simbolo(p.nome, "PARAM", p.tipo, True, False), p.linha)
        for sent in rot.corpo:
            self.analisar_sentenca(sent)
        self.sair_escopo()

        if rot.retorno.nome != "vazio" and not self.encontrou_devolver:
            raise HydrexError("Semântico", rot.linha, f"Rotina '{rot.nome}' declara retorno '{rot.retorno}', mas não possui sentença 'devolver'.")
        self.rotina_atual = None

    def analisar_sentenca(self, sent: Any):
        if isinstance(sent, DeclVar):
            self.validar_tipo_existe(sent.tipo, sent.linha)
            self.declarar(Simbolo(sent.nome, "VAR", sent.tipo, True, False), sent.linha)

        elif isinstance(sent, DeclConst):
            self.validar_tipo_existe(sent.tipo, sent.linha)
            t_val = self.inferir_expr(sent.valor)
            if t_val != sent.tipo:
                raise HydrexError("Semântico", sent.linha, f"Tipo incompatível na constante '{sent.nome}': esperado '{sent.tipo}', obtido '{t_val}'.")
            self.declarar(Simbolo(sent.nome, "CONST", sent.tipo, False, False), sent.linha)
        # Garante a imutabilidade de constantes ('fixo') verificando a flag 'sim.mutavel'
        # antes de permitir atribuição ('#='), incremento ('incr'/'decr') ou 'capturar'.
        elif isinstance(sent, Atribuicao):
            sim = self.buscar(sent.alvo.base, sent.linha)
            if not sim.mutavel:
                raise HydrexError("Semântico", sent.linha, f"Não é permitido alterar a constante '{sim.nome}'.")
            t_alvo = self.resolver_alvo(sent.alvo)
            t_expr = self.inferir_expr(sent.expr)
            if t_alvo != t_expr:
                raise HydrexError("Semântico", sent.linha, f"Atribuição incompatível: esperado '{t_alvo}', obtido '{t_expr}'.")

        elif isinstance(sent, Incremento):
            sim = self.buscar(sent.alvo.base, sent.linha)
            if not sim.mutavel:
                raise HydrexError("Semântico", sent.linha, f"Não é permitido aplicar '{sent.op}' à constante '{sim.nome}'.")
            t_alvo = self.resolver_alvo(sent.alvo)
            if t_alvo.nome not in ("num", "dec"):
                raise HydrexError("Semântico", sent.linha, f"Operador '{sent.op}' exige tipo 'num' ou 'dec', obtido '{t_alvo}'.")

        elif isinstance(sent, Capturar):
            sim = self.buscar(sent.alvo.base, sent.linha)
            if not sim.mutavel:
                raise HydrexError("Semântico", sent.linha, f"Não é permitido capturar entrada na constante '{sim.nome}'.")
            t_alvo = self.resolver_alvo(sent.alvo)
            if t_alvo.nome not in ("num", "dec", "txt", "bit"):
                raise HydrexError("Semântico", sent.linha, f"'capturar' suporta apenas tipos básicos, obtido '{t_alvo}'.")

        elif isinstance(sent, Emitir):
            for expr in sent.exprs:
                t = self.inferir_expr(expr)
                if t.nome not in ("num", "dec", "txt", "bit"):
                    raise HydrexError("Semântico", sent.linha, f"'emitir' não suporta impressão direta do tipo '{t}'.")

        elif isinstance(sent, Caso):
            t_cond = self.inferir_expr(sent.cond)
            if t_cond.nome != "bit":
                raise HydrexError("Semântico", sent.linha, f"Condição de 'caso' deve ser 'bit', obtido '{t_cond}'.")
            self.entrar_escopo()
            for s in sent.entao:
                self.analisar_sentenca(s)
            self.sair_escopo()
            if sent.senao:
                self.entrar_escopo()
                for s in sent.senao:
                    self.analisar_sentenca(s)
                self.sair_escopo()

        elif isinstance(sent, Ciclo):
            t_cond = self.inferir_expr(sent.cond)
            if t_cond.nome != "bit":
                raise HydrexError("Semântico", sent.linha, f"Condição de 'ciclo' deve ser 'bit', obtido '{t_cond}'.")
            self.entrar_escopo()
            for s in sent.corpo:
                self.analisar_sentenca(s)
            self.sair_escopo()

        elif isinstance(sent, Varrer):
            sim_ctrl = self.buscar(sent.var_nome, sent.linha)
            if not sim_ctrl.mutavel or sim_ctrl.tipo.nome != "num":
                raise HydrexError("Semântico", sent.linha, f"Variável de controle '{sent.var_nome}' em 'varrer' deve ser mutável do tipo 'num'.")
            t_ini = self.inferir_expr(sent.inicio)
            t_fim = self.inferir_expr(sent.fim)
            if t_ini.nome != "num" or t_fim.nome != "num":
                raise HydrexError("Semântico", sent.linha, "Limites 'de' e 'ate' de 'varrer' devem ser do tipo 'num'.")
            self.entrar_escopo()
            for s in sent.corpo:
                self.analisar_sentenca(s)
            self.sair_escopo()

        elif isinstance(sent, ChamadaRotina):
            self.inferir_chamada_rotina(sent)

        elif isinstance(sent, Devolver):
            assert self.rotina_atual is not None
            self.encontrou_devolver = True
            ret_esperado = self.rotina_atual.retorno
            if ret_esperado.nome == "vazio":
                if sent.expr is not None:
                    raise HydrexError("Semântico", sent.linha, f"Rotina '{self.rotina_atual.nome}' é 'vazio' e não pode devolver valor.")
            else:
                if sent.expr is None:
                    raise HydrexError("Semântico", sent.linha, f"Rotina '{self.rotina_atual.nome}' exige retorno do tipo '{ret_esperado}'.")
                t_expr = self.inferir_expr(sent.expr)
                if t_expr != ret_esperado:
                    raise HydrexError("Semântico", sent.linha, f"Tipo de retorno incompatível: esperado '{ret_esperado}', obtido '{t_expr}'.")
    # Navega passo a passo pelos modificadores ('#' e '@') de um alvo composto,
    # validando limites estáticos de listas [0..N-1] e existência de campos em moldes.
    def resolver_alvo(self, alvo: Alvo) -> TipoNo:
        sim = self.buscar(alvo.base, alvo.linha)
        tipo_corrente = sim.tipo
        for modo, dado in alvo.acessos:
            if modo == "index":
                if tipo_corrente.nome != "lista" or tipo_corrente.elem_tipo is None:
                    raise HydrexError("Semântico", alvo.linha, f"Indexação '#' aplicada a tipo não-lista '{tipo_corrente}'.")
                t_idx = self.inferir_expr(dado)
                if t_idx.nome != "num":
                    raise HydrexError("Semântico", alvo.linha, f"Índice de lista deve ser 'num', obtido '{t_idx}'.")
                if isinstance(dado, Literal) and dado.tipo_nome == "num":
                    assert tipo_corrente.tamanho is not None
                    if dado.valor < 0 or dado.valor >= tipo_corrente.tamanho:
                        raise HydrexError("Semântico", alvo.linha, f"Índice {dado.valor} fora dos limites [0..{tipo_corrente.tamanho - 1}].")
                tipo_corrente = tipo_corrente.elem_tipo
            elif modo == "campo":
                if tipo_corrente.nome not in self.moldes:
                    raise HydrexError("Semântico", alvo.linha, f"Acesso '@' inválido sobre tipo '{tipo_corrente}'.")
                campos = self.moldes[tipo_corrente.nome]
                if dado not in campos:
                    raise HydrexError("Semântico", alvo.linha, f"Campo '{dado}' inexistente no molde '{tipo_corrente.nome}'.")
                tipo_corrente = campos[dado][1]
        alvo.tipo_inferido = tipo_corrente
        return tipo_corrente

    def inferir_chamada_rotina(self, chamada: ChamadaRotina) -> TipoNo:
        if chamada.nome not in self.rotinas:
            raise HydrexError("Semântico", chamada.linha, f"Rotina '{chamada.nome}' não declarada.")
        rot = self.rotinas[chamada.nome]
        if len(chamada.args) != len(rot.params):
            raise HydrexError(
                "Semântico", chamada.linha,
                f"Rotina '{chamada.nome}' espera {len(rot.params)} argumento(s), mas recebeu {len(chamada.args)}."
            )
        for i, (arg, param) in enumerate(zip(chamada.args, rot.params)):
            t_arg = self.inferir_expr(arg)
            if t_arg != param.tipo:
                raise HydrexError(
                    "Semântico", chamada.linha,
                    f"Argumento {i + 1} de '{chamada.nome}' incompatível: esperado '{param.tipo}', obtido '{t_arg}'."
                )
        chamada.tipo_inferido = rot.retorno
        return rot.retorno

    def inferir_expr(self, expr: Any) -> TipoNo:
        if isinstance(expr, Literal):
            t = TipoNo(expr.tipo_nome)
            expr.tipo_inferido = t
            return t

        if isinstance(expr, Alvo):
            return self.resolver_alvo(expr)

        if isinstance(expr, ChamadaRotina):
            t = self.inferir_chamada_rotina(expr)
            if not expr.como_sentenca and t.nome == "vazio":
                raise HydrexError("Semântico", expr.linha, f"Rotina '{expr.nome}' retorna 'vazio' e não pode ser usada em expressão.")
            return t

        if isinstance(expr, ChamadaNativa):
            t_arg = self.inferir_expr(expr.arg)
            if expr.nome == "tamanho":
                if t_arg.nome != "lista":
                    raise HydrexError("Semântico", expr.linha, f"'tamanho' exige uma 'lista', obtido '{t_arg}'.")
                res = TipoNo("num")
            elif expr.nome == "para_num":
                if t_arg.nome != "txt":
                    raise HydrexError("Semântico", expr.linha, f"'para_num' exige 'txt', obtido '{t_arg}'.")
                res = TipoNo("num")
            elif expr.nome == "para_dec":
                if t_arg.nome not in ("num", "txt"):
                    raise HydrexError("Semântico", expr.linha, f"'para_dec' exige 'num' ou 'txt', obtido '{t_arg}'.")
                res = TipoNo("dec")
            elif expr.nome == "raiz":
                if t_arg.nome not in ("num", "dec"):
                    raise HydrexError("Semântico", expr.linha, f"'raiz' exige 'num' ou 'dec', obtido '{t_arg}'.")
                res = TipoNo("dec")
            else:
                raise HydrexError("Semântico", expr.linha, f"Função nativa desconhecida: '{expr.nome}'.")
            expr.tipo_inferido = res
            return res

        if isinstance(expr, UnOp):
            t = self.inferir_expr(expr.expr)
            if expr.op == "minus":
                if t.nome not in ("num", "dec"):
                    raise HydrexError("Semântico", expr.linha, f"'minus' exige 'num' ou 'dec', obtido '{t}'.")
                expr.tipo_inferido = t
                return t
            if expr.op == "nao":
                if t.nome != "bit":
                    raise HydrexError("Semântico", expr.linha, f"'nao' exige 'bit', obtido '{t}'.")
                expr.tipo_inferido = TipoNo("bit")
                return expr.tipo_inferido

        if isinstance(expr, BinOp):
            t1 = self.inferir_expr(expr.esq)
            t2 = self.inferir_expr(expr.dir)
            op = expr.op

            if op in ("+", "-", "*", "/"):
                if t1 != t2 or t1.nome not in ("num", "dec"):
                    raise HydrexError("Semântico", expr.linha, f"Operador '{op}' exige dois operandos iguais de tipo 'num' ou 'dec', obtido '{t1}' e '{t2}'.")
                expr.tipo_inferido = t1
                return t1

            if op == "%":
                if t1.nome != "num" or t2.nome != "num":
                    raise HydrexError("Semântico", expr.linha, f"Operador '%' exige operandos 'num', obtido '{t1}' e '{t2}'.")
                expr.tipo_inferido = TipoNo("num")
                return expr.tipo_inferido

            if op == "^":
                if t1.nome not in ("num", "dec") or t2.nome not in ("num", "dec"):
                    raise HydrexError("Semântico", expr.linha, f"Operador '^' exige operandos numéricos, obtido '{t1}' e '{t2}'.")
                expr.tipo_inferido = TipoNo("dec")
                return expr.tipo_inferido

            if op in ("<", ">", "<=", ">="):
                if t1 != t2 or t1.nome not in ("num", "dec"):
                    raise HydrexError("Semântico", expr.linha, f"Operador relacional '{op}' exige operandos iguais 'num' ou 'dec', obtido '{t1}' e '{t2}'.")
                expr.tipo_inferido = TipoNo("bit")
                return expr.tipo_inferido

            if op in ("=?", "!=?"):
                if t1 != t2 or t1.nome not in ("num", "dec", "bit", "txt"):
                    raise HydrexError("Semântico", expr.linha, f"Operador '{op}' exige operandos de mesmo tipo básico, obtido '{t1}' e '{t2}'.")
                expr.tipo_inferido = TipoNo("bit")
                return expr.tipo_inferido

            if op in ("e", "ou"):
                if t1.nome != "bit" or t2.nome != "bit":
                    raise HydrexError("Semântico", expr.linha, f"Operador lógico '{op}' exige operandos 'bit', obtido '{t1}' e '{t2}'.")
                expr.tipo_inferido = TipoNo("bit")
                return expr.tipo_inferido

        raise HydrexError("Semântico", 1, "Nó de expressão desconhecido.")


# ==============================================================================
# 5. GERADOR DE CÓDIGO INTERMEDIÁRIO (LLVM IR)
# ==============================================================================
class LLVMCodeGen:
    def __init__(self, moldes: Dict[str, Dict[str, Tuple[int, TipoNo]]], codigo_fonte: str = ""):
        self.moldes = moldes
        self.codigo_linhas = codigo_fonte.splitlines()
        self.header_lines: List[str] = []
        self.global_lines: List[str] = []
        self.func_lines: List[str] = []
        self.reg_count = 0
        self.label_count = 0
        self.str_count = 0
        self.string_pool: Dict[str, Tuple[str, int]] = {}
        self.escopos_var: List[Dict[str, Tuple[str, TipoNo]]] = [{}]
        self.linha_limite: Optional[int] = None
        self.parou_por_erro: bool = False
        self.msg_interrupcao: str = ""

    def novo_reg(self) -> str:
        self.reg_count += 1
        return f"%r{self.reg_count}"

    def novo_label(self, prefixo: str) -> str:
        self.label_count += 1
        return f"{prefixo}_{self.label_count}"
    # Mapeamento de tipos Hydrex -> LLVM IR:
    # num -> i64 | dec -> double | bit -> i1 | txt -> ptr | lista -> [N x T] | molde -> %Nome
    def llvm_tipo(self, t: TipoNo) -> str:
        if t.nome == "num":
            return "i64"
        if t.nome == "dec":
            return "double"
        if t.nome == "bit":
            return "i1"
        if t.nome == "txt":
            return "ptr"
        if t.nome == "vazio":
            return "void"
        if t.nome == "lista":
            assert t.elem_tipo is not None and t.tamanho is not None
            return f"[{t.tamanho} x {self.llvm_tipo(t.elem_tipo)}]"
        return f"%{t.nome}"

    def registrar_string_literal(self, texto: str) -> Tuple[str, int]:
        if texto in self.string_pool:
            return self.string_pool[texto]
        self.str_count += 1
        nome = f"@.str_{self.str_count}"
        raw_bytes = texto.encode("utf-8") + b"\x00"
        esc = "".join(
            f"\\{b:02X}" if (b < 32 or b >= 127 or b in (34, 92)) else chr(b)
            for b in raw_bytes
        )
        tam = len(raw_bytes)
        self.header_lines.append(f'{nome} = private unnamed_addr constant [{tam} x i8] c"{esc}"')
        self.string_pool[texto] = (nome, tam)
        return nome, tam

    def buscar_ptr(self, nome: str) -> Tuple[str, TipoNo]:
        for esc in reversed(self.escopos_var):
            if nome in esc:
                return esc[nome]
        raise RuntimeError(f"Variável '{nome}' não encontrada na geração LLVM.")

    def _emitir_cabecalho_e_globais(self, prog: Programa, linha_limite: Optional[int] = None):
        self.header_lines.extend([
            "; Módulo LLVM IR gerado pelo compilador Hydrex",
            "declare i32 @printf(ptr, ...)",
            "declare i32 @scanf(ptr, ...)",
            "declare i64 @strtol(ptr, ptr, i32)",
            "declare double @strtod(ptr, ptr)",
            "declare double @sqrt(double)",
            "declare i32 @strcmp(ptr, ptr)",
            "declare ptr @malloc(i64)",
            "declare double @llvm.pow.f64(double, double)",
            '@.fmt_num_in  = private unnamed_addr constant [5 x i8] c"%lld\\00"',
            '@.fmt_dec_in  = private unnamed_addr constant [4 x i8] c"%lf\\00"',
            '@.fmt_txt_in  = private unnamed_addr constant [6 x i8] c"%255s\\00"',
            '@.fmt_num_out = private unnamed_addr constant [5 x i8] c"%lld\\00"',
            '@.fmt_dec_out = private unnamed_addr constant [4 x i8] c"%lf\\00"',
            '@.fmt_txt_out = private unnamed_addr constant [3 x i8] c"%s\\00"',
            '@.fmt_nl      = private unnamed_addr constant [2 x i8] c"\\0A\\00"',
            '@.str_verdade = private unnamed_addr constant [8 x i8] c"verdade\\00"',
            '@.str_falso   = private unnamed_addr constant [6 x i8] c"falso\\00"',
            '@.str_vazia   = private unnamed_addr constant [1 x i8] c"\\00"',
        ])

        for decl in prog.declaracoes:
            if isinstance(decl, DeclMolde):
                if linha_limite is not None and decl.linha >= linha_limite:
                    continue
                campos_llvm = ", ".join(self.llvm_tipo(c.tipo) for c in decl.campos)
                self.header_lines.append(f"%{decl.nome} = type {{ {campos_llvm} }}")

        for decl in prog.declaracoes:
            if linha_limite is not None and getattr(decl, "linha", 0) >= linha_limite:
                continue
            if isinstance(decl, DeclVar):
                lt = self.llvm_tipo(decl.tipo)
                init_val = "@.str_vazia" if decl.tipo.nome == "txt" else "zeroinitializer"
                self.global_lines.append(f"@{decl.nome} = global {lt} {init_val}")
                self.escopos_var[0][decl.nome] = (f"@{decl.nome}", decl.tipo)
            elif isinstance(decl, DeclConst):
                lt = self.llvm_tipo(decl.tipo)
                val_const = self.formatar_constante_global(decl.valor, decl.tipo)
                self.global_lines.append(f"@{decl.nome} = constant {lt} {val_const}")
                self.escopos_var[0][decl.nome] = (f"@{decl.nome}", decl.tipo)

    def gerar(self, prog: Programa) -> str:
        self._emitir_cabecalho_e_globais(prog)
        for decl in prog.declaracoes:
            if isinstance(decl, DeclRotina):
                self.gerar_rotina(decl)
        return "\n".join(self.header_lines + [""] + self.global_lines + [""] + self.func_lines)

    def gerar_parcial(self, prog: Programa, linha_erro: int, msg_erro: str) -> str:
        self.linha_limite = linha_erro
        self.parou_por_erro = False
        self.msg_interrupcao = msg_erro

        try:
            self._emitir_cabecalho_e_globais(prog, linha_limite=linha_erro)
            for decl in prog.declaracoes:
                if isinstance(decl, DeclRotina):
                    if decl.linha >= linha_erro:
                        break
                    self.gerar_rotina(decl)
                    if self.parou_por_erro:
                        break
        except Exception:
            pass

        if not self.parou_por_erro:
            self.func_lines.append(f"; [Compilação interrompida na linha {linha_erro}: {msg_erro}]")

        return "\n".join(self.header_lines + [""] + self.global_lines + [""] + self.func_lines)

    def formatar_constante_global(self, expr: Any, tipo: TipoNo) -> str:
        if isinstance(expr, Literal):
            if tipo.nome == "num":
                return str(expr.valor)
            if tipo.nome == "dec":
                return f"{float(expr.valor):.6e}"
            if tipo.nome == "bit":
                return "1" if expr.valor else "0"
            if tipo.nome == "txt":
                nome_s, tam = self.registrar_string_literal(expr.valor)
                return f"getelementptr inbounds ([{tam} x i8], ptr {nome_s}, i64 0, i64 0)"
        if isinstance(expr, UnOp) and expr.op == "minus" and isinstance(expr.expr, Literal):
            if tipo.nome == "num":
                return str(-expr.expr.valor)
            if tipo.nome == "dec":
                return f"{-float(expr.expr.valor):.6e}"
        return "zeroinitializer"

    def emit(self, linha: str):
        self.func_lines.append(f"  {linha}")
    # Traduz 'rotina principal || -> vazio' para 'define i32 @main()' conforme exigido
    # pelo linker C/SO, alocando parâmetros na pilha via 'alloca' + 'store' (forma SSA).
    def gerar_rotina(self, rot: DeclRotina):
        self.reg_count = 0
        self.escopos_var.append({})

        is_main = rot.nome == "principal"
        ret_llvm = "i32" if is_main else self.llvm_tipo(rot.retorno)
        nome_llvm = "main" if is_main else rot.nome

        params_str = ", ".join(f"{self.llvm_tipo(p.tipo)} %arg_{p.nome}" for p in rot.params)
        self.func_lines.append(f"define {ret_llvm} @{nome_llvm}({params_str}) {{")
        self.func_lines.append("entry:")

        for p in rot.params:
            lt = self.llvm_tipo(p.tipo)
            ptr = f"%param_{p.nome}"
            self.emit(f"{ptr} = alloca {lt}")
            self.emit(f"store {lt} %arg_{p.nome}, ptr {ptr}")
            self.escopos_var[-1][p.nome] = (ptr, p.tipo)

        terminou = False
        for sent in rot.corpo:
            if terminou or self.parou_por_erro:
                break
            terminou = self.gerar_sentenca(sent, is_main)

        if not terminou and not self.parou_por_erro:
            if is_main:
                self.emit("ret i32 0")
            elif rot.retorno.nome == "vazio":
                self.emit("ret void")

        self.func_lines.append("}\n")
        self.escopos_var.pop()

    def gerar_sentenca(self, sent: Any, is_main: bool) -> bool:
        if self.parou_por_erro:
            return True
        # Injeta comentários '; [Linha X .hyd]' no módulo LLVM IR antes de cada sentença
        # para permitir auditoria direta entre o código-fonte e as instruções geradas.
        linha_num = getattr(sent, "linha", None)
        if self.linha_limite is not None and isinstance(linha_num, int) and linha_num >= self.linha_limite:
            self.parou_por_erro = True
            self.emit(f"; [Compilação interrompida na linha {self.linha_limite}: {self.msg_interrupcao}]")
            return True
        if isinstance(linha_num, int) and 1 <= linha_num <= len(self.codigo_linhas):
            trecho = self.codigo_linhas[linha_num - 1].strip()
            self.func_lines.append(f"  ; [Linha {linha_num} .hyd] {trecho}")

        if isinstance(sent, DeclVar):
            lt = self.llvm_tipo(sent.tipo)
            ptr = self.novo_reg()
            self.emit(f"{ptr} = alloca {lt}")
            if sent.tipo.nome == "txt":
                self.emit(f"store ptr @.str_vazia, ptr {ptr}")
            else:
                self.emit(f"store {lt} zeroinitializer, ptr {ptr}")
            self.escopos_var[-1][sent.nome] = (ptr, sent.tipo)
            return False

        if isinstance(sent, DeclConst):
            lt = self.llvm_tipo(sent.tipo)
            ptr = self.novo_reg()
            self.emit(f"{ptr} = alloca {lt}")
            val, _ = self.gerar_expr(sent.valor)
            self.emit(f"store {lt} {val}, ptr {ptr}")
            self.escopos_var[-1][sent.nome] = (ptr, sent.tipo)
            return False

        if isinstance(sent, Atribuicao):
            val, tipo = self.gerar_expr(sent.expr)
            ptr, _ = self.gerar_ptr_alvo(sent.alvo)
            self.emit(f"store {self.llvm_tipo(tipo)} {val}, ptr {ptr}")
            return False

        if isinstance(sent, Incremento):
            ptr, tipo = self.gerar_ptr_alvo(sent.alvo)
            lt = self.llvm_tipo(tipo)
            cur = self.novo_reg()
            nxt = self.novo_reg()
            self.emit(f"{cur} = load {lt}, ptr {ptr}")
            if tipo.nome == "num":
                op_llvm = "add" if sent.op == "incr" else "sub"
                self.emit(f"{nxt} = {op_llvm} i64 {cur}, 1")
            else:
                op_llvm = "fadd" if sent.op == "incr" else "fsub"
                self.emit(f"{nxt} = {op_llvm} double {cur}, 1.0")
            self.emit(f"store {lt} {nxt}, ptr {ptr}")
            return False

        if isinstance(sent, Capturar):
            ptr, tipo = self.gerar_ptr_alvo(sent.alvo)
            if tipo.nome == "num":
                self.emit(f"call i32 (ptr, ...) @scanf(ptr @.fmt_num_in, ptr {ptr})")
            elif tipo.nome == "dec":
                self.emit(f"call i32 (ptr, ...) @scanf(ptr @.fmt_dec_in, ptr {ptr})")
            elif tipo.nome == "txt":
                buf = self.novo_reg()
                self.emit(f"{buf} = call ptr @malloc(i64 256)")
                self.emit(f"call i32 (ptr, ...) @scanf(ptr @.fmt_txt_in, ptr {buf})")
                self.emit(f"store ptr {buf}, ptr {ptr}")
            elif tipo.nome == "bit":
                tmp = self.novo_reg()
                cmp = self.novo_reg()
                self.emit(f"{tmp} = alloca i64")
                self.emit(f"call i32 (ptr, ...) @scanf(ptr @.fmt_num_in, ptr {tmp})")
                v = self.novo_reg()
                self.emit(f"{v} = load i64, ptr {tmp}")
                self.emit(f"{cmp} = icmp ne i64 {v}, 0")
                self.emit(f"store i1 {cmp}, ptr {ptr}")
            return False

        if isinstance(sent, Emitir):
            for expr in sent.exprs:
                val, tipo = self.gerar_expr(expr)
                if tipo.nome == "num":
                    self.emit(f"call i32 (ptr, ...) @printf(ptr @.fmt_num_out, i64 {val})")
                elif tipo.nome == "dec":
                    self.emit(f"call i32 (ptr, ...) @printf(ptr @.fmt_dec_out, double {val})")
                elif tipo.nome == "txt":
                    self.emit(f"call i32 (ptr, ...) @printf(ptr @.fmt_txt_out, ptr {val})")
                elif tipo.nome == "bit":
                    str_sel = self.novo_reg()
                    self.emit(f"{str_sel} = select i1 {val}, ptr @.str_verdade, ptr @.str_falso")
                    self.emit(f"call i32 (ptr, ...) @printf(ptr @.fmt_txt_out, ptr {str_sel})")
            self.emit("call i32 (ptr, ...) @printf(ptr @.fmt_nl)")
            return False

        if isinstance(sent, Caso):
            cond_val, _ = self.gerar_expr(sent.cond)
            lbl_then = self.novo_label("caso_then")
            lbl_else = self.novo_label("caso_else")
            lbl_fim = self.novo_label("caso_fim")

            self.emit(f"br i1 {cond_val}, label %{lbl_then}, label %{lbl_else}")
            self.func_lines.append(f"{lbl_then}:")
            self.escopos_var.append({})
            term_then = False
            for s in sent.entao:
                if term_then or self.parou_por_erro:
                    break
                term_then = self.gerar_sentenca(s, is_main)
            self.escopos_var.pop()
            if self.parou_por_erro:
                return True
            if not term_then:
                self.emit(f"br label %{lbl_fim}")

            self.func_lines.append(f"{lbl_else}:")
            self.escopos_var.append({})
            term_else = False
            for s in sent.senao:
                if term_else or self.parou_por_erro:
                    break
                term_else = self.gerar_sentenca(s, is_main)
            self.escopos_var.pop()
            if self.parou_por_erro:
                return True
            if not term_else:
                self.emit(f"br label %{lbl_fim}")

            if not (term_then and term_else):
                self.func_lines.append(f"{lbl_fim}:")
            return term_then and term_else

        if isinstance(sent, Ciclo):
            lbl_cond = self.novo_label("ciclo_cond")
            lbl_corpo = self.novo_label("ciclo_corpo")
            lbl_fim = self.novo_label("ciclo_fim")

            self.emit(f"br label %{lbl_cond}")
            self.func_lines.append(f"{lbl_cond}:")
            cond_val, _ = self.gerar_expr(sent.cond)
            self.emit(f"br i1 {cond_val}, label %{lbl_corpo}, label %{lbl_fim}")

            self.func_lines.append(f"{lbl_corpo}:")
            self.escopos_var.append({})
            term = False
            for s in sent.corpo:
                if term or self.parou_por_erro:
                    break
                term = self.gerar_sentenca(s, is_main)
            self.escopos_var.pop()
            if self.parou_por_erro:
                return True
            if not term:
                self.emit(f"br label %{lbl_cond}")

            self.func_lines.append(f"{lbl_fim}:")
            return False

        if isinstance(sent, Varrer):
            ptr_k, _ = self.buscar_ptr(sent.var_nome)
            val_ini, _ = self.gerar_expr(sent.inicio)
            val_fim, _ = self.gerar_expr(sent.fim)

            lbl_cond = self.novo_label("varrer_cond")
            lbl_corpo = self.novo_label("varrer_corpo")
            lbl_fim = self.novo_label("varrer_fim")

            self.emit(f"store i64 {val_ini}, ptr {ptr_k}")
            self.emit(f"br label %{lbl_cond}")

            self.func_lines.append(f"{lbl_cond}:")
            k_cur = self.novo_reg()
            cmp = self.novo_reg()
            self.emit(f"{k_cur} = load i64, ptr {ptr_k}")
            self.emit(f"{cmp} = icmp sle i64 {k_cur}, {val_fim}")
            self.emit(f"br i1 {cmp}, label %{lbl_corpo}, label %{lbl_fim}")

            self.func_lines.append(f"{lbl_corpo}:")
            self.escopos_var.append({})
            term = False
            for s in sent.corpo:
                if term or self.parou_por_erro:
                    break
                term = self.gerar_sentenca(s, is_main)
            self.escopos_var.pop()
            if self.parou_por_erro:
                return True
            if not term:
                k_inc = self.novo_reg()
                k_nxt = self.novo_reg()
                self.emit(f"{k_inc} = load i64, ptr {ptr_k}")
                self.emit(f"{k_nxt} = add i64 {k_inc}, 1")
                self.emit(f"store i64 {k_nxt}, ptr {ptr_k}")
                self.emit(f"br label %{lbl_cond}")

            self.func_lines.append(f"{lbl_fim}:")
            return False

        if isinstance(sent, ChamadaRotina):
            self.gerar_expr(sent)
            return False

        if isinstance(sent, Devolver):
            if is_main:
                self.emit("ret i32 0")
            elif sent.expr is None:
                self.emit("ret void")
            else:
                val, tipo = self.gerar_expr(sent.expr)
                self.emit(f"ret {self.llvm_tipo(tipo)} {val}")
            return True

        return False
    # Calcula endereços efetivos de memória usando 'getelementptr inbounds' (GEP):
    # utiliza índice i64 para elementos de array e índice i32 para campos de struct (%Molde).
    def gerar_ptr_alvo(self, alvo: Alvo) -> Tuple[str, TipoNo]:
        ptr, tipo = self.buscar_ptr(alvo.base)
        for modo, dado in alvo.acessos:
            if modo == "index":
                idx_val, _ = self.gerar_expr(dado)
                novo_p = self.novo_reg()
                self.emit(f"{novo_p} = getelementptr inbounds {self.llvm_tipo(tipo)}, ptr {ptr}, i64 0, i64 {idx_val}")
                assert tipo.elem_tipo is not None
                ptr = novo_p
                tipo = tipo.elem_tipo
            elif modo == "campo":
                idx_campo, tipo_campo = self.moldes[tipo.nome][dado]
                novo_p = self.novo_reg()
                self.emit(f"{novo_p} = getelementptr inbounds %{tipo.nome}, ptr {ptr}, i32 0, i32 {idx_campo}")
                ptr = novo_p
                tipo = tipo_campo
        return ptr, tipo

    def gerar_expr(self, expr: Any) -> Tuple[str, TipoNo]:
        if isinstance(expr, Literal):
            t = TipoNo(expr.tipo_nome)
            if expr.tipo_nome == "num":
                return str(expr.valor), t
            if expr.tipo_nome == "dec":
                return f"{float(expr.valor):.6e}", t
            if expr.tipo_nome == "bit":
                return ("1" if expr.valor else "0"), t
            if expr.tipo_nome == "txt":
                nome_s, tam = self.registrar_string_literal(expr.valor)
                reg = self.novo_reg()
                self.emit(f"{reg} = getelementptr inbounds [{tam} x i8], ptr {nome_s}, i64 0, i64 0")
                return reg, t

        if isinstance(expr, Alvo):
            ptr, tipo = self.gerar_ptr_alvo(expr)
            reg = self.novo_reg()
            self.emit(f"{reg} = load {self.llvm_tipo(tipo)}, ptr {ptr}")
            return reg, tipo

        if isinstance(expr, ChamadaRotina):
            assert expr.tipo_inferido is not None
            args_llvm = []
            for a in expr.args:
                av, at = self.gerar_expr(a)
                args_llvm.append(f"{self.llvm_tipo(at)} {av}")
            args_str = ", ".join(args_llvm)
            ret_lt = self.llvm_tipo(expr.tipo_inferido)
            if ret_lt == "void":
                self.emit(f"call void @{expr.nome}({args_str})")
                return "", expr.tipo_inferido
            reg = self.novo_reg()
            self.emit(f"{reg} = call {ret_lt} @{expr.nome}({args_str})")
            return reg, expr.tipo_inferido

        if isinstance(expr, ChamadaNativa):
            if expr.nome == "tamanho":
                assert isinstance(expr.arg, Alvo)
                _, tipo_lista = self.gerar_ptr_alvo(expr.arg)
                assert tipo_lista.tamanho is not None
                return str(tipo_lista.tamanho), TipoNo("num")

            val, t_arg = self.gerar_expr(expr.arg)
            reg = self.novo_reg()
            if expr.nome == "para_num":
                self.emit(f"{reg} = call i64 @strtol(ptr {val}, ptr null, i32 10)")
                return reg, TipoNo("num")
            if expr.nome == "para_dec":
                if t_arg.nome == "num":
                    self.emit(f"{reg} = sitofp i64 {val} to double")
                else:
                    self.emit(f"{reg} = call double @strtod(ptr {val}, ptr null)")
                return reg, TipoNo("dec")
            if expr.nome == "raiz":
                if t_arg.nome == "num":
                    conv = self.novo_reg()
                    self.emit(f"{conv} = sitofp i64 {val} to double")
                    val = conv
                self.emit(f"{reg} = call double @sqrt(double {val})")
                return reg, TipoNo("dec")

        if isinstance(expr, UnOp):
            val, t = self.gerar_expr(expr.expr)
            reg = self.novo_reg()
            if expr.op == "minus":
                if t.nome == "num":
                    self.emit(f"{reg} = sub i64 0, {val}")
                else:
                    self.emit(f"{reg} = fneg double {val}")
                return reg, t
            if expr.op == "nao":
                self.emit(f"{reg} = xor i1 {val}, true")
                return reg, t

        if isinstance(expr, BinOp):
            v1, t1 = self.gerar_expr(expr.esq)
            v2, t2 = self.gerar_expr(expr.dir)
            reg = self.novo_reg()
            op = expr.op

            if op in ("+", "-", "*", "/"):
                if t1.nome == "num":
                    mapa = {"+": "add", "-": "sub", "*": "mul", "/": "sdiv"}
                    self.emit(f"{reg} = {mapa[op]} i64 {v1}, {v2}")
                else:
                    mapa = {"+": "fadd", "-": "fsub", "*": "fmul", "/": "fdiv"}
                    self.emit(f"{reg} = {mapa[op]} double {v1}, {v2}")
                return reg, t1

            if op == "%":
                self.emit(f"{reg} = srem i64 {v1}, {v2}")
                return reg, TipoNo("num")

            if op == "^":
                if t1.nome == "num":
                    c1 = self.novo_reg()
                    self.emit(f"{c1} = sitofp i64 {v1} to double")
                    v1 = c1
                if t2.nome == "num":
                    c2 = self.novo_reg()
                    self.emit(f"{c2} = sitofp i64 {v2} to double")
                    v2 = c2
                self.emit(f"{reg} = call double @llvm.pow.f64(double {v1}, double {v2})")
                return reg, TipoNo("dec")

            if op in ("<", ">", "<=", ">=", "=?", "!=?"):
                if t1.nome == "txt":
                    cmp_s = self.novo_reg()
                    self.emit(f"{cmp_s} = call i32 @strcmp(ptr {v1}, ptr {v2})")
                    pred = "eq" if op == "=?" else "ne"
                    self.emit(f"{reg} = icmp {pred} i32 {cmp_s}, 0")
                elif t1.nome in ("num", "bit"):
                    mapa = {"=?": "eq", "!=?": "ne", "<": "slt", ">": "sgt", "<=": "sle", ">=": "sge"}
                    self.emit(f"{reg} = icmp {mapa[op]} {self.llvm_tipo(t1)} {v1}, {v2}")
                else:
                    mapa = {"=?": "oeq", "!=?": "one", "<": "olt", ">": "ogt", "<=": "ole", ">=": "oge"}
                    self.emit(f"{reg} = fcmp {mapa[op]} double {v1}, {v2}")
                return reg, TipoNo("bit")

            if op in ("e", "ou"):
                op_l = "and" if op == "e" else "or"
                self.emit(f"{reg} = {op_l} i1 {v1}, {v2}")
                return reg, TipoNo("bit")

        raise RuntimeError("Falha interna na geração de expressão LLVM.")


# ==============================================================================
# 6. INTERFACE DE LINHA DE COMANDO MULTIPLATAFORMA (WINDOWS / LINUX)
# ==============================================================================
def encontrar_clang() -> Optional[str]:
    clang_path = shutil.which("clang")
    if clang_path:
        return clang_path
    if platform.system() == "Windows":
        caminhos_comuns = [
            r"C:\Program Files\LLVM\bin\clang.exe",
            r"C:\Program Files (x86)\LLVM\bin\clang.exe",
            r"C:\msys64\ucrt64\bin\clang.exe",
            r"C:\msys64\mingw64\bin\clang.exe",
        ]
        for caminho in caminhos_comuns:
            if os.path.exists(caminho):
                return caminho
    return None

# Pipeline completo exigido pelo item 3.2(c):
# I) Lê código-fonte da stdin; II) Emite erro + linha na stdout em caso de falha;
# III) Imprime o módulo LLVM IR na stdout e invoca o 'clang' para gerar o executável.
def main():
    is_windows = platform.system() == "Windows"
    output_bin = "programa.exe" if is_windows else "programa"

    raw_args = sys.argv[1:]
    debug_ir = "--debug-ir" in raw_args
    args = [a for a in raw_args if a != "--debug-ir"]

    if len(args) >= 2 and args[0] == "-o":
        output_bin = args[1]
        if is_windows and not output_bin.lower().endswith(".exe"):
            output_bin += ".exe"

    # I. Ler da entrada padrão (stdin) código-fonte escrito na linguagem
    codigo_fonte = sys.stdin.read()
    if not codigo_fonte.strip():
        print("Erro Léxico na linha 1: Entrada padrão vazia.")
        sys.exit(1)

    parser: Optional[Parser] = None
    sem: Optional[SemanticAnalyzer] = None
    ast: Optional[Programa] = None

    try:
        tokens = tokenize(codigo_fonte)
        parser = Parser(tokens)
        ast = parser.parse()

        sem = SemanticAnalyzer()
        sem.analisar(ast)

        codegen = LLVMCodeGen(sem.moldes, codigo_fonte)
        llvm_ir = codegen.gerar(ast)

    except HydrexError as err:
        # II. Gerar na saída padrão o erro léxico/sintático/semântico e a linha
        print(str(err))
        if debug_ir:
            print("===========================================================")
            print(f"; [CÓDIGO INTERMEDIÁRIO PARCIAL - Compilação interrompida na Fase {err.fase}]")
            print(f"; --> Erro percebido na linha {err.linha}: {err.mensagem}")
            linhas_src = codigo_fonte.splitlines()
            if 1 <= err.linha <= len(linhas_src):
                print(f"; --> Instrução .hyd rejeitada: {linhas_src[err.linha - 1].strip()}")

            ast_parcial = ast
            if ast_parcial is None and parser is not None:
                ast_parcial = parser.obter_ast_parcial()
            elif ast_parcial is None and err.linha > 1:
                try:
                    prefixo = "\n".join(linhas_src[: err.linha - 1])
                    toks_p = tokenize(prefixo)
                    p_parcial = Parser(toks_p)
                    try:
                        ast_parcial = p_parcial.parse()
                    except HydrexError:
                        ast_parcial = p_parcial.obter_ast_parcial()
                except HydrexError:
                    ast_parcial = None

            if ast_parcial is not None and ast_parcial.declaracoes:
                moldes_parciais = sem.moldes if (sem is not None and sem.moldes) else {}
                if not moldes_parciais:
                    for d in ast_parcial.declaracoes:
                        if isinstance(d, DeclMolde):
                            moldes_parciais[d.nome] = {c.nome: (i, c.tipo) for i, c in enumerate(d.campos)}
                codegen_parcial = LLVMCodeGen(moldes_parciais, codigo_fonte)
                ir_parcial = codegen_parcial.gerar_parcial(ast_parcial, err.linha, err.mensagem)
                print(ir_parcial)
            else:
                print("; Nenhum código intermediário foi emitido antes da linha do erro.")
        sys.exit(1)

    # III. Imprimir a linguagem intermediária se não há erro e gerar executável
    print(llvm_ir)

    clang_exe = encontrar_clang()
    if not clang_exe:
        msg_inst = (
            "Instale o LLVM/Clang (ex: 'winget install LLVM.LLVM') e adicione ao PATH."
            if is_windows
            else "Instale com: sudo apt install clang"
        )
        print(f"Erro: compilador 'clang' não encontrado no sistema. {msg_inst}", file=sys.stderr)
        sys.exit(1)

    with tempfile.NamedTemporaryFile(suffix=".ll", mode="w", encoding="utf-8", delete=False) as tmp_ll:
        tmp_ll.write(llvm_ir)
        ll_path = tmp_ll.name

    try:
        cmd = [clang_exe, "-Wno-override-module", ll_path, "-o", output_bin]
        if not is_windows:
            cmd.append("-lm")

        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"Erro na geração do executável via clang:\n{res.stderr}", file=sys.stderr)
            sys.exit(1)
    finally:
        if os.path.exists(ll_path):
            os.remove(ll_path)


if __name__ == "__main__":
    main()