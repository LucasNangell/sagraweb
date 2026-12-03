"""Política das listas da aba Sistema que existem também no Access (MDB).

Fonte das regras: docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md (seções 2–4). Funções puras —
sem banco — para serem testadas isoladamente.

Resumo:
  - só INCLUSÃO vai para o Access; desativar/ativar ficam na web; renomear é bloqueado;
    excluir nunca toca o MDB;
  - o nome é a chave (o Access compara sem diferenciar maiúsculas e ignora espaço no fim);
  - tamanho efetivo = menor entre a lista e o campo da OS que a referencia;
  - linha nova: código/sequência próprios de cada base (máx + 1); demais campos com os
    padrões que o VBA do cliente Access espera.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Sequence, Tuple

# Ordem de gravação: primeiro as bases que VALIDAM (integridade referencial com as tabelas de OS),
# por último a que o cliente Access EXIBE (AntigaCore) — o Access nunca oferece um item que a
# base de OS ainda recusaria.
ORDEM_BASES: Tuple[str, ...] = ("os_atual", "papelaria", "papelaria_antiga", "os_antiga")
NOMES_BASES: Dict[str, str] = {
    "os_atual": "OS Atual",
    "papelaria": "Papelaria Atual",
    "papelaria_antiga": "Papelaria Antiga",
    "os_antiga": "OS AntigaCore",
}
# De onde copiar a linha-modelo quando o nome já existe em alguma base.
PREFERENCIA_MODELO: Tuple[str, ...] = ("os_antiga", "os_atual", "papelaria", "papelaria_antiga")

# O VBA do cliente monta SQL/FindFirst concatenando texto: estes caracteres quebram o Access.
CARACTERES_PROIBIDOS: Tuple[str, ...] = ("'", '"', "#", "[", "]", "|")


@dataclass(frozen=True)
class PoliticaLista:
    categoria: str
    tabela: str
    coluna: str
    limite: int
    permite_incluir: bool = True
    codigo_proprio: Optional[str] = None          # recebe máx + 1 da própria base
    zerar: Tuple[str, ...] = ()                   # campos zerados ao copiar de outra base
    padroes: Dict[str, Any] = field(default_factory=dict)  # linha nova sem modelo
    seq_maxima: Optional[str] = None              # campo que recebe o MAIOR valor existente (grupo)


POLITICAS: Dict[str, PoliticaLista] = {
    p.categoria: p
    for p in (
        # tabSetor: o cliente posiciona a caixa por SetorSeq (ListIndex = SetorSeq - 1):
        # item novo sempre no fim. ProxSetor = 0 (sem sugestão de próximo setor).
        PoliticaLista("setor", "tabSetor", "Setor", 20, codigo_proprio="SetorSeq",
                      zerar=("ProxSetor",), padroes={"ProxSetor": 0}),
        # tabSituacao.Seq é o "código de status" do VBA (1 Entrada, 11 Cancelado, 15 Entregue,
        # 2 demais); ProxSit 0 = sem sugestão; Ocultar = Não (aparece na tramitação).
        PoliticaLista("situacao", "tabSituacao", "Situacao", 50,
                      padroes={"Seq": 2, "ProxSit": 0, "Ocultar": False}),
        PoliticaLista("maquina", "tabMaquinas", "Maquina", 20, padroes={"Seq": 2}),
        PoliticaLista("produto", "tabTipoPubModelos", "TipoPublicacaoLink", 30, padroes={"Seq": 2}),
        # Papel/cor/formato: campo da OS é texto livre; a lista só alimenta as caixas do Access.
        PoliticaLista("papel", "tabPapel", "Papel", 20, codigo_proprio="CodPapel",
                      padroes={"Disponivel": True}, seq_maxima="Seq"),
        # tabCores.Cor aceita 50, mas tabDetalhesServico.Cores só 16.
        PoliticaLista("cor", "tabCores", "Cor", 16, codigo_proprio="Cod"),
        # CabemNoA4 = 0 faz o Access recusar o cálculo de cota ("coeficiente A4 não pode ser
        # ZERO"); 1 = neutro. Seq no fim da lista.
        PoliticaLista("formato", "tabFormatos", "Formato", 60, codigo_proprio="CodFormato",
                      padroes={"CabemNoA4": 1}, seq_maxima=None),
        # Categoria define a tabela de cadastro do solicitante no Access: só leitura.
        PoliticaLista("categoria", "tabCategorias", "Categoria", 10, permite_incluir=False),
    )
}
# Formatos: Seq também vai para o fim (máx + 1), além do código.
SEQ_NO_FIM: Dict[str, str] = {"tabFormatos": "Seq"}


def politica(categoria: str) -> Optional[PoliticaLista]:
    return POLITICAS.get((categoria or "").strip().lower())


def normalizar(valor: Any) -> str:
    return " ".join(str(valor or "").split())


def chave(valor: Any) -> str:
    """Comparação igual à do Access: sem maiúsculas e sem espaços sobrando."""
    return normalizar(valor).casefold()


def validar_rotulo(pol: PoliticaLista, rotulo: str) -> Optional[str]:
    """Mensagem de erro para o usuário, ou None se o nome cabe no Access."""
    nome = normalizar(rotulo)
    if not nome:
        return "Informe um nome válido."
    if len(nome) > pol.limite:
        return f"O Access aceita no máximo {pol.limite} caracteres nesta lista ({len(nome)} informados)."
    proibidos = [c for c in CARACTERES_PROIBIDOS if c in nome]
    if proibidos:
        return "Não use estes caracteres (o Access não aceita): " + " ".join(proibidos)
    try:
        nome.encode("cp1252")
    except UnicodeEncodeError:
        return "O nome tem caracteres que o Access não grava (use letras, números e pontuação comum)."
    return None


def montar_linha(pol: PoliticaLista, nome: str, colunas: Sequence[str],
                 maximos: Dict[str, Any], modelo: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Linha a incluir numa base.

    ``colunas``: colunas da tabela na base de destino. ``maximos``: MAX() atuais dessa base
    ({coluna: valor}). ``modelo``: linha do mesmo nome em outra base, se existir — copiada,
    exceto o código próprio e os campos a zerar.
    """
    cols = set(colunas)
    if modelo:
        linha = {c: v for c, v in modelo.items() if c in cols}
        for c in pol.zerar:
            if c in cols:
                linha[c] = 0
    else:
        linha = {c: v for c, v in pol.padroes.items() if c in cols}
        if pol.seq_maxima and pol.seq_maxima in cols and maximos.get(pol.seq_maxima) is not None:
            linha[pol.seq_maxima] = maximos[pol.seq_maxima]
        seq = SEQ_NO_FIM.get(pol.tabela)
        if seq and seq in cols:
            linha[seq] = int(maximos.get(seq) or 0) + 1
    linha[pol.coluna] = nome
    if pol.codigo_proprio and pol.codigo_proprio in cols:
        linha[pol.codigo_proprio] = int(maximos.get(pol.codigo_proprio) or 0) + 1
    return linha


def colunas_de_maximo(pol: PoliticaLista) -> Tuple[str, ...]:
    """Colunas cujo MAX() precisa ser lido na base antes de montar a linha."""
    cols = []
    if pol.codigo_proprio:
        cols.append(pol.codigo_proprio)
    if pol.seq_maxima:
        cols.append(pol.seq_maxima)
    if pol.tabela in SEQ_NO_FIM:
        cols.append(SEQ_NO_FIM[pol.tabela])
    return tuple(dict.fromkeys(cols))


def backoff_segundos(tentativas: int) -> int:
    """Espera até a próxima tentativa (lock/arquivo ocupado): 15 s, 1 min, 5 min, 15 min, 30 min…"""
    passos = (15, 60, 300, 900)
    if tentativas <= 0:
        return passos[0]
    return passos[tentativas - 1] if tentativas <= len(passos) else 1800
