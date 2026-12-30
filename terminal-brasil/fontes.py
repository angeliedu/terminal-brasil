"""Busca de dados: Banco Central (python-bcb) e Yahoo Finance (yfinance).

Regra da casa: nenhum valor nasce aqui. Tudo vem de uma fonte e carrega a data
que a fonte informou. Se a fonte falha, devolvemos o último dado que ela já
entregou (guardado em disco), com o erro ao lado, ou nada.
"""

from __future__ import annotations

import bisect
import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

SP = ZoneInfo("America/Sao_Paulo")
TIMEOUT = 15

# As bibliotecas escrevem avisos no terminal, o que estragaria a tela.
for _nome in ("yfinance", "bcb", "httpx", "peewee"):
    _log = logging.getLogger(_nome)
    _log.addHandler(logging.NullHandler())
    _log.propagate = False
    _log.setLevel(logging.CRITICAL)

YAHOO, SGS, PTAX, FOCUS = "Yahoo Finance", "BCB/SGS", "BCB/PTAX", "BCB/Focus"


@dataclass(frozen=True)
class Ativo:
    codigo: str  # símbolo no Yahoo
    nome: str
    curto: str
    unidade: str


INDICES = [
    Ativo("^BVSP", "Ibovespa", "IBOV", "pontos"),
    Ativo("BZ=F", "Petróleo Brent", "BRENT", "US$/barril"),
    Ativo("GC=F", "Ouro", "OURO", "US$/onça"),
    Ativo("BTC-USD", "Bitcoin", "BTC", "US$ · variação em 24 h"),
]
ACOES = [
    Ativo("PETR4.SA", "Petrobras PN", "PETR4", "R$"),
    Ativo("VALE3.SA", "Vale ON", "VALE3", "R$"),
    Ativo("ITUB4.SA", "Itaú Unibanco PN", "ITUB4", "R$"),
    Ativo("BBAS3.SA", "Banco do Brasil ON", "BBAS3", "R$"),
    Ativo("WEGE3.SA", "WEG ON", "WEGE3", "R$"),
    Ativo("EMBJ3.SA", "Embraer ON", "EMBJ3", "R$"),
    Ativo("MGLU3.SA", "Magazine Luiza ON", "MGLU3", "R$"),
]

# código no SGS -> rótulo
SERIES = {
    "432": "Selic meta",
    "1178": "Selic efetiva",
    "433": "IPCA no mês",
    "13522": "IPCA em 12 meses",
}
FOCUS_INDICADORES = ["IPCA", "Selic", "Câmbio", "PIB Total"]


@dataclass
class Dado:
    """Uma série com a data de cada ponto, a fonte e, se houve, o erro."""

    fonte: str
    pontos: list = field(default_factory=list)  # [[data ISO, valor], ...]
    quando: str | None = None  # data (ou data e hora) do último ponto, segundo a fonte
    extra: dict = field(default_factory=dict)
    erro: str | None = None  # motivo da falha na última tentativa

    @property
    def valor(self) -> float | None:
        return self.pontos[-1][1] if self.pontos else None

    @property
    def anterior(self) -> float | None:
        return self.pontos[-2][1] if len(self.pontos) > 1 else None

    @property
    def variacao(self) -> float | None:
        """Variação do dia em %, a que a fonte publica.

        A conta pelos dois últimos pontos fica de reserva. Ela erra no petróleo e
        no ouro quando o Yahoo troca o contrato futuro de um dia para o outro.
        """
        if self.extra.get("variacao") is not None:
            return self.extra["variacao"]
        if self.valor is None or not self.anterior:
            return None
        return (self.valor / self.anterior - 1) * 100


# --------------------------------------------------------------- último dado bom


def _arquivo_cache(chave: str = "") -> Path:
    pasta = os.environ.get("TERMINAL_BR_CACHE")
    if not pasta:
        pasta = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "terminal-br"
    # o histórico longo fica à parte, para não ser regravado a cada minuto
    return Path(pasta) / ("historico.json" if chave.startswith("hist:") else "ultimo_dado.json")


_trava = threading.Lock()
_memoria: dict[Path, dict[str, dict]] = {}


def _carregar(arquivo: Path) -> dict[str, dict]:
    if arquivo not in _memoria:
        try:
            _memoria[arquivo] = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _memoria[arquivo] = {}
    return _memoria[arquivo]


def guardado(chave: str, fonte: str) -> Dado:
    """Último dado que a fonte entregou, ou um Dado vazio."""
    with _trava:
        bruto = _carregar(_arquivo_cache(chave)).get(chave)
    try:
        return Dado(**{**bruto, "fonte": fonte, "erro": None}) if bruto else Dado(fonte)
    except TypeError:  # arquivo de uma versão antiga
        return Dado(fonte)


def _guardar(chave: str, dado: Dado) -> None:
    with _trava:
        arquivo = _arquivo_cache(chave)
        memoria = _carregar(arquivo)
        memoria[chave] = asdict(dado)
        try:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            tmp = arquivo.with_suffix(".tmp")
            tmp.write_text(json.dumps(memoria, ensure_ascii=False), encoding="utf-8")
            tmp.replace(arquivo)
        except OSError:
            pass  # sem disco a tela funciona igual, só não lembra entre aberturas


INVALIDA = "resposta inválida"
NAO_EXISTE = "código sem cotação"


def _motivo(erro: Exception) -> str:
    texto = f"{type(erro).__name__} {erro}".lower()
    codigo = getattr(erro, "status_code", 0) or getattr(getattr(erro, "response", None), "status_code", 0)
    if "ratelimit" in texto or "too many" in texto or codigo == 429:
        return "limite de consultas atingido"
    if "timeout" in texto or "timed out" in texto:
        return "tempo esgotado"
    if codigo:
        return f"erro HTTP {codigo}"
    if type(erro).__name__ in ("YFPricesMissingError", "YFTzMissingError", "YFTickerMissingError"):
        return NAO_EXISTE
    if isinstance(erro, SemDados):
        return str(erro)
    if any(p in texto for p in ("connect", "curl", "resolve", "proxy", "network", "request failed")):
        return "sem conexão"
    return INVALIDA


class SemDados(Exception):
    pass


def _buscar(chave: str, fonte: str, funcao) -> Dado:
    for espera in (1, 2, None):
        try:
            dado = funcao()
            break
        except Exception as erro:  # qualquer falha vira aviso na tela, nunca um número
            # O Banco Central às vezes devolve uma página no lugar do dado e logo normaliza.
            if espera and _motivo(erro) == INVALIDA:
                time.sleep(espera)
                continue
            dado = guardado(chave, fonte)
            dado.erro = _motivo(erro)
            return dado
    _guardar(chave, dado)
    return dado


# ------------------------------------------------------------------------ Yahoo


def _desdobramentos(tabela) -> list:
    """[[dia, fator]]: 2 quando 1 ação virou 2, 0,1 quando 10 viraram 1."""
    if "Stock Splits" not in tabela:
        return []
    return [[d.date().isoformat(), float(v)] for d, v in tabela["Stock Splits"].items() if v and v == v]


def _dividendos(tabela) -> list:
    """[[data ex, valor bruto por ação]]"""
    if "Dividends" not in tabela:
        return []
    return [[d.date().isoformat(), float(v)] for d, v in tabela["Dividends"].items() if v and v == v]


def cotacao(codigo: str) -> Dado:
    def buscar() -> Dado:
        import yfinance as yf

        papel = yf.Ticker(codigo)
        tabela = papel.history(
            period="6mo", interval="1d", auto_adjust=False, actions=True,
            timeout=TIMEOUT, raise_errors=True,
        )
        fechamentos = tabela["Close"].dropna()
        if fechamentos.empty:
            raise SemDados("veio sem cotações")
        pontos = [[d.date().isoformat(), float(v)] for d, v in fechamentos.items()]
        quando, variacao = pontos[-1][0], None

        # O Yahoo informa a hora do último negócio à parte. Só vale se for do
        # mesmo pregão; se for de um pregão mais novo, ele entra como ponto.
        meta = papel.get_history_metadata() or {}
        hora, preco = meta.get("regularMarketTime"), meta.get("regularMarketPrice")
        if hora is not None and preco:
            if isinstance(hora, (int, float)):
                hora = datetime.fromtimestamp(hora, ZoneInfo(meta.get("exchangeTimezoneName") or "UTC"))
            dia = hora.date().isoformat()
            if dia > quando:
                pontos.append([dia, float(preco)])
                quando = dia
            if dia == quando:
                pontos[-1][1] = float(preco)
                variacao = meta.get("regularMarketChangePercent")
                quando = hora.astimezone(SP).isoformat(timespec="minutes")
        return Dado(YAHOO, pontos, quando, {"moeda": meta.get("currency"), "variacao": variacao,
                     "desdobramentos": _desdobramentos(tabela), "dividendos": _dividendos(tabela),
                     "nome": meta.get("longName") or meta.get("shortName")})

    return _buscar(f"yahoo:{codigo}", YAHOO, buscar)


# ------------------------------------------------------------- lista de ativos


def _arquivo_ativos() -> Path:
    return _arquivo_cache().with_name("ativos.json")


def carregar_ativos() -> list[Ativo]:
    """A lista da pessoa, ou a padrão se ela nunca mexeu."""
    try:
        lista = [Ativo(**a) for a in json.loads(_arquivo_ativos().read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        lista = []
    return lista or list(ACOES)


def guardar_ativos(lista: list[Ativo]) -> bool:
    try:
        arquivo = _arquivo_ativos()
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(a) for a in lista], ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(arquivo)
        return True
    except OSError:
        return False


def simbolos(texto: str) -> list[str]:
    """Símbolos do Yahoo a tentar. Código da B3 (ABEV3, KNRI11) ganha o .SA."""
    codigo = texto.strip().upper()
    if not codigo or re.search(r"[^A-Z0-9.^=\-]", codigo):
        return []
    return [codigo + ".SA"] if re.fullmatch(r"[A-Z][A-Z0-9]{3}\d{1,2}", codigo) else [codigo]


def procurar(texto: str) -> tuple[Ativo, Dado] | str:
    """Confere o código no Yahoo. Devolve o ativo com a cotação, ou o motivo da recusa."""
    tentativas = simbolos(texto)
    if not tentativas:
        return "Digite só o código, sem espaços. Exemplo: ABEV3"
    for codigo in tentativas:
        dado = cotacao(codigo)
        if not dado.erro:
            moeda = dado.extra.get("moeda") or ""
            curto = codigo.removesuffix(".SA").removesuffix("-USD")
            unidade = {"BRL": "R$", "USD": "US$"}.get(moeda, moeda)
            return Ativo(codigo, dado.extra.get("nome") or curto, curto, unidade), dado
    if dado.erro == NAO_EXISTE:
        return f"O Yahoo não tem cotação para {texto.strip().upper()}. Confira o código."
    return f"{YAHOO} não respondeu ({dado.erro}). Nada foi adicionado."


# --------------------------------------------------------------------- carteira


@dataclass
class Posicao:
    ativo: Ativo
    quantidade: float
    preco_medio: float  # na moeda do ativo
    data: str | None = None  # dia da compra ou venda; compra antiga pode não ter
    tipo: str = "compra"  # ou "venda"; aí preco_medio é o preço recebido
    relatorio: str = ""  # "negociação" ou "movimentação", se veio da B3; na segunda a data é a da liquidação
    ajustado_ate: str = ""  # dia da importação da B3, já com os desdobramentos até ali; vazio se foi à mão

    @property
    def custo(self) -> float:
        return self.quantidade * self.preco_medio


def arquivo_carteira() -> Path:
    """Fica na pasta de dados do usuário, fora da pasta do programa e do GitHub."""
    return _arquivo_cache().with_name("carteira.json")


def carregar_carteira() -> tuple[list[Posicao], str | None]:
    """As posições e, se o arquivo estiver ilegível, um aviso. Ele nunca é apagado."""
    arquivo = arquivo_carteira()
    try:
        bruto = json.loads(arquivo.read_text(encoding="utf-8"))
        return [Posicao(Ativo(**p["ativo"]), float(p["quantidade"]), float(p["preco_medio"]),
                        date.fromisoformat(p["data"]).isoformat() if p.get("data") else None,
                        "venda" if p.get("tipo") == "venda" else "compra",
                        str(p.get("relatorio") or ""), str(p.get("ajustado_ate") or "")) for p in bruto], None
    except FileNotFoundError:
        return [], None
    except OSError as erro:
        return [], f"Não consegui ler a carteira ({type(erro).__name__})."
    except (ValueError, TypeError, KeyError):
        copia = arquivo.with_name(f"carteira-ilegivel-{datetime.now(SP):%Y%m%d-%H%M%S}.json")
        try:
            arquivo.replace(copia)
        except OSError:
            copia = arquivo
        return [], f"O arquivo da carteira está ilegível. Guardei uma cópia em {copia}"


def guardar_carteira(posicoes: list[Posicao]) -> bool:
    try:
        arquivo = arquivo_carteira()
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(p) for p in posicoes], ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(arquivo)
        return True
    except OSError:
        return False


def copiar_carteira() -> Path | None:
    """Guarda a carteira como está antes de uma importação."""
    arquivo = arquivo_carteira()
    if not arquivo.exists():
        return None
    copia = arquivo.with_name(f"carteira-antes-{datetime.now(SP):%Y%m%d-%H%M%S}.json")
    copia.write_bytes(arquivo.read_bytes())
    return copia


def ler_numero(texto: str) -> float | None:
    """Número positivo no jeito brasileiro: 1.234,56 · 1.000 · 0,5. Aceita 42.13."""
    t = texto.strip().removeprefix("R$").removeprefix("US$").strip()
    if not re.fullmatch(r"\d+(?:[.,]\d+)*", t):
        return None
    if "," in t:
        if not re.fullmatch(r"(?:\d+|\d{1,3}(?:\.\d{3})+),\d+", t):
            return None
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", t):
        t = t.replace(".", "")  # ponto de milhar
    elif t.count(".") > 1:
        return None
    valor = float(t)
    return valor if 0 < valor < 1e15 else None


def ler_data(texto: str) -> date | str:
    """Data no jeito brasileiro (10/03/2026, 10/03/26 ou 10032026), ou o motivo da recusa."""
    t = texto.strip()
    for forma in (r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})", r"(\d{2})(\d{2})(\d{4})"):
        if achado := re.fullmatch(forma, t):
            dia, mes, ano = map(int, achado.groups())
            try:
                d = date(ano + 2000 if ano < 100 else ano, mes, dia)
            except ValueError:
                break
            if d > hoje():
                return "A data está no futuro."
            if d < date(1994, 7, 1):
                return "A data é anterior ao real (julho de 1994)."
            return d
    return "Data inválida. Exemplo: 10/03/2026"


def historico(codigo: str, desde: str) -> Dado:
    """Fechamentos diários desde um pouco antes da data, para cobrir feriados."""
    def buscar() -> Dado:
        import yfinance as yf

        inicio = date.fromisoformat(desde) - timedelta(days=12)
        tabela = yf.Ticker(codigo).history(
            start=inicio.isoformat(), interval="1d", auto_adjust=False, actions=True,
            timeout=TIMEOUT, raise_errors=True,
        )
        pontos = [[d.date().isoformat(), float(v)] for d, v in tabela["Close"].dropna().items()]
        if not pontos:
            raise SemDados("veio sem cotações")
        return Dado(YAHOO, pontos, pontos[-1][0], {"desdobramentos": _desdobramentos(tabela), "dividendos": _dividendos(tabela)})

    return _buscar(f"hist:{codigo}", YAHOO, buscar)


def historico_ptax(desde: str) -> Dado:
    def buscar() -> Dado:
        from bcb import PTAX as ApiPTAX

        inicio = date.fromisoformat(desde) - timedelta(days=12)
        tabela = ApiPTAX().get_endpoint("CotacaoDolarPeriodo").get(
            dataInicial=inicio.isoformat(), dataFinalCotacao=hoje().isoformat(), timeout=30,
        )
        if tabela.empty:
            raise SemDados("veio sem cotações")
        tabela = tabela.sort_values("dataHoraCotacao")
        pontos = [[d.date().isoformat(), float(v)]
                  for d, v in zip(tabela["dataHoraCotacao"], tabela["cotacaoVenda"])]
        return Dado(PTAX, pontos, pontos[-1][0])

    return _buscar("hist:ptax", PTAX, buscar)


def em(serie: list, dia: str) -> float | None:
    """Último valor da série até o dia, ou nada se ela começa depois."""
    onde = bisect.bisect_right(serie, dia, key=lambda p: p[0])
    return serie[onde - 1][1] if onde else None


def juntar(*dados: Dado | None) -> list:
    """Une séries da mesma coisa. No mesmo dia vale a última informada."""
    return [list(p) for p in sorted({d: v for x in dados if x for d, v in x.pontos}.items())]


@dataclass
class Venda:
    mov: Posicao
    medio: float  # preço médio das compras na hora da venda, na moeda do ativo
    resultado: float  # na moeda do ativo
    recebido_reais: float
    resultado_reais: float


@dataclass
class Apuracao:
    """Situação de um ativo depois de todas as compras e vendas dele."""

    quantidade: float = 0.0
    custo: float = 0.0  # do que ainda está na carteira, na moeda do ativo
    custo_reais: float = 0.0
    vendas: list = field(default_factory=list)
    caminho: dict = field(default_factory=dict)  # dia -> (quantidade, custo em reais)
    sem_saldo: tuple | None = None  # (venda, quantidade que havia)

    @property
    def medio(self) -> float:
        return self.custo / self.quantidade if self.quantidade else 0.0


def apurar(movs: list[Posicao], taxa=lambda dia: 1.0) -> Apuracao:
    """Preço médio ponderado: a venda baixa o custo pela média e não muda o preço médio.

    `taxa(dia)` converte para reais. Compra sem data entra antes de todas; no mesmo
    dia, as compras entram antes das vendas.
    """
    a = Apuracao()
    for p in sorted(movs, key=lambda p: (p.data or "", p.tipo == "venda")):
        if p.tipo == "venda":
            if p.quantidade > a.quantidade + 1e-9:
                a.sem_saldo = (p, a.quantidade)
                return a
            parte = p.quantidade / a.quantidade
            medio, baixa_reais = a.medio, a.custo_reais * parte
            recebido = p.custo * taxa(p.data)
            a.vendas.append(Venda(p, medio, p.custo - medio * p.quantidade, recebido, recebido - baixa_reais))
            a.quantidade -= p.quantidade
            a.custo -= medio * p.quantidade
            a.custo_reais -= baixa_reais
            if a.quantidade < 1e-9:
                a.quantidade = a.custo = a.custo_reais = 0.0
        else:
            a.quantidade += p.quantidade
            a.custo += p.custo
            a.custo_reais += p.custo * taxa(p.data)
        a.caminho[p.data or ""] = (a.quantidade, a.custo_reais)
    return a


def por_ativo(posicoes: list[Posicao]) -> dict[str, list[Posicao]]:
    grupos: dict[str, list[Posicao]] = {}
    for p in posicoes:
        grupos.setdefault(p.ativo.codigo, []).append(p)
    return grupos


def ativos_em_carteira(posicoes: list[Posicao]) -> list[Ativo]:
    """Só os que ainda têm saldo; o que foi todo vendido não entra."""
    return [movs[0].ativo for movs in por_ativo(posicoes).values() if apurar(movs).quantidade > 1e-9]


@dataclass
class Total:
    """Soma em reais só do que dá para somar; o resto vai nomeado em `fora`."""

    custo: float = 0.0  # do que ainda está na carteira
    valor: float = 0.0
    vendido: float = 0.0
    realizado: float = 0.0  # resultado das vendas
    vendas: int = 0
    contadas: int = 0
    em_dolar: bool = False
    dolar_de_hoje: list = field(default_factory=list)  # custo convertido pelo dólar de hoje
    fora: list = field(default_factory=list)  # [(código, motivo)]


def somar(posicoes: list[Posicao], cotacoes: dict[str, Dado], dolar: list) -> Total:
    """`dolar` é a série do PTAX. Compras e vendas usam o do dia delas; o valor, o último."""
    total = Total()
    for codigo, movs in por_ativo(posicoes).items():
        ativo, dado = movs[0].ativo, cotacoes.get(codigo)
        if ativo.unidade not in ("R$", "US$"):
            total.fora.append((ativo.curto, f"em {ativo.unidade or 'moeda desconhecida'}"))
            continue
        em_dolar, faltou = ativo.unidade == "US$", []
        if em_dolar and not dolar:
            total.fora.append((ativo.curto, "sem dólar PTAX para converter"))
            continue

        def taxa(dia: str | None) -> float:
            if not em_dolar:
                return 1.0
            do_dia = em(dolar, dia) if dia else None
            if do_dia is None:
                faltou.append(dia)
                return dolar[-1][1]
            return do_dia

        a = apurar(movs, taxa)
        if a.sem_saldo:
            total.fora.append((ativo.curto, "venda maior que o saldo"))
            continue
        if a.quantidade and (dado is None or dado.valor is None):
            total.fora.append((ativo.curto, "sem cotação"))
            continue
        total.custo += a.custo_reais
        total.valor += a.quantidade * dado.valor * (dolar[-1][1] if em_dolar else 1) if a.quantidade else 0
        total.vendido += sum(v.recebido_reais for v in a.vendas)
        total.realizado += sum(v.resultado_reais for v in a.vendas)
        total.vendas += len(a.vendas)
        total.contadas += 1
        total.em_dolar |= em_dolar
        if faltou:
            total.dolar_de_hoje.append(ativo.curto)
    return total


def evolucao(posicoes: list[Posicao], series: dict[str, list], dolar: list) -> tuple[list, list]:
    """[[dia, valor, investido]] em reais desde a primeira compra, e o que ficou de fora.

    O investido é o custo do que está na carteira em cada dia. Um movimento só conta
    se houver preço (e dólar, se for o caso) no dia dele; senão ele sai das duas linhas.
    """
    contam, fora = [], []
    for codigo, movs in por_ativo(posicoes).items():
        ativo, serie = movs[0].ativo, series.get(codigo) or []
        em_dolar = ativo.unidade == "US$"
        bons, motivo = [], None
        for p in movs:
            if not p.data:
                motivo = "sem data da compra"
            elif ativo.unidade not in ("R$", "US$"):
                motivo = f"em {ativo.unidade or 'moeda desconhecida'}"
            elif em(serie, p.data) is None:
                motivo = f"sem preço na data da {p.tipo}"
            elif em_dolar and em(dolar, p.data) is None:
                motivo = f"sem PTAX na data da {p.tipo}"
            else:
                bons.append(p)
        if motivo:
            fora.append((ativo.curto, motivo))
            if any(p.tipo == "venda" for p in movs):
                continue  # faltando uma compra, o saldo depois da venda sairia errado
        if not bons:
            continue
        a = apurar(bons, (lambda dia: em(dolar, dia)) if em_dolar else (lambda dia: 1.0))
        if a.sem_saldo:
            fora.append((ativo.curto, "venda maior que o saldo"))
            continue
        contam.append((serie, em_dolar, [[d, v] for d, v in sorted(a.caminho.items())]))
    if not contam:
        return [], fora
    comeco = min(caminho[0][0] for _, _, caminho in contam)
    dias = {d for serie, _, _ in contam for d, _ in serie if d >= comeco} | {d for _, _, c in contam for d, _ in c}
    pontos = []
    for dia in sorted(dias):
        valor = investido = 0.0
        for serie, em_dolar, caminho in contam:
            if situacao := em(caminho, dia):
                quantidade, custo = situacao
                if quantidade:
                    valor += quantidade * em(serie, dia) * (em(dolar, dia) if em_dolar else 1)
                    investido += custo
        pontos.append([dia, valor, investido])
    return pontos, fora


# --------------------------------------------------------------------- notícias

# jornal -> (endereço do RSS, páginas, seções que interessam; None = todas).
# O RSS de mercados da InfoMoney vem vazio, por isso o geral, filtrado por seção.
JORNAIS = {
    "InfoMoney": ("https://www.infomoney.com.br/feed/", 3,
                  {"Mercados", "Economia", "Onde Investir", "Business"}),
    "Money Times": ("https://www.moneytimes.com.br/mercados/feed/", 2, None),
    "Valor": ("https://pox.globo.com/rss/valor/financas/", 1, None),
    "Brazil Journal": ("https://braziljournal.com/feed/", 1, None),
    "NeoFeed": ("https://neofeed.com.br/feed/", 2, None),
}
MAX_NOTICIAS = 150
POR_DIA = {"Valor": 15}  # publica umas 45 por dia; sem limite, tomaria a lista das outras fontes
# Os que publicam pouco ficam mais dias, para um feriado longo não esvaziar a lista.
DIAS_NOTICIAS = {"Brazil Journal": 10, "NeoFeed": 10}


def dias_noticias(jornal: str) -> int:
    return DIAS_NOTICIAS.get(jornal, 3)


class _SoTexto(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []

    def handle_data(self, dados: str) -> None:
        self.partes.append(dados)


def _limpo(texto: str | None) -> str:
    """Tira HTML, espaços repetidos e caracteres de controle."""
    leitor = _SoTexto()
    leitor.feed(texto or "")
    leitor.close()
    return " ".join("".join(c if c.isprintable() else " " for c in " ".join(leitor.partes)).split())


def noticias(jornal: str) -> Dado:
    """Manchetes do RSS do jornal, da mais nova para a mais velha."""

    endereco, paginas, secoes = JORNAIS[jornal]

    def ler(pagina: int) -> list[dict]:
        import xml.etree.ElementTree as ET

        import httpx

        resposta = httpx.get(endereco, params={"paged": pagina} if pagina > 1 else None,
                             timeout=TIMEOUT, follow_redirects=True,
                             headers={"User-Agent": "terminal-brasil/1.0 (leitor de RSS)"})
        resposta.raise_for_status()
        itens = []
        for item in ET.fromstring(resposta.content).iter("item"):
            if secoes and not secoes & {c.text for c in item.findall("category")}:
                continue
            titulo, link = _limpo(item.findtext("title")), (item.findtext("link") or "").strip()
            try:
                hora = parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(SP)
            except ValueError:
                continue  # sem hora confiável a manchete não entra
            if titulo and link.startswith(("https://", "http://")):
                resumo = re.sub(r"\s*The post .* appeared first on .*$", "", _limpo(item.findtext("description")))
                itens.append({"titulo": titulo, "link": link,
                              "hora": hora.isoformat(timespec="minutes"), "resumo": resumo})
        return itens

    def buscar() -> Dado:
        novos = ler(1)
        for pagina in range(2, paginas + 1):
            try:
                novos += ler(pagina)
            except Exception:
                break  # as páginas seguintes só trazem as mais antigas
        if not novos:
            raise SemDados("veio sem notícias")
        # O RSS só traz as últimas; as que já vimos continuam por alguns dias.
        desde = (datetime.now(SP) - timedelta(days=dias_noticias(jornal))).isoformat()
        todos = {i["link"]: i for i in guardado(f"noticias:{jornal}", jornal).extra.get("itens", [])}
        todos.update((i["link"], i) for i in novos)
        itens = sorted((i for i in todos.values() if i["hora"] >= desde), key=lambda i: i["hora"], reverse=True)
        if not itens:
            raise SemDados("sem notícias recentes")
        return Dado(jornal, [], itens[0]["hora"], {"itens": itens[:MAX_NOTICIAS]})

    return _buscar(f"noticias:{jornal}", jornal, buscar)


# Como a imprensa chama quem tem outro nome no cadastro do Yahoo.
APELIDOS = {
    "ASAI": ["Assaí"], "AXIA": ["Axia", "Eletrobras"], "BBAS": ["BB"], "BBDC": ["Bradesco"], "BHIA": ["Casas Bahia"],
    "BPAC": ["BTG Pactual", "BTG"], "CMIG": ["Cemig"], "CPFE": ["CPFL"], "CPLE": ["Copel"], "CSMG": ["Copasa"],
    "CSNA": ["CSN"], "CXSE": ["Caixa Seguridade"], "EGIE": ["Engie"], "GOAU": ["Metalúrgica Gerdau"], "HAPV": ["Hapvida"],
    "IRBR": ["IRB"], "ISAE": ["Isa Energia"], "MGLU": ["Magalu"], "MRVE": ["MRV"], "PCAR": ["GPA", "Pão de Açúcar"],
    "PETR": ["Petrobras"], "PSSA": ["Porto Seguro"], "RADL": ["RD Saúde", "Raia Drogasil"], "RDOR": ["Rede D'Or", "Rede D’Or"],
    "RENT": ["Localiza"], "SANB": ["Santander"], "SAPR": ["Sanepar"], "SBSP": ["Sabesp"], "TAEE": ["Taesa"],
    "USIM": ["Usiminas"], "VBBR": ["Vibra"], "VIVT": ["Vivo", "Telefônica"], "WEGE": ["Weg"],
}
# Continuações que mudam o sentido: "Vale a pena", "BB Seguridade", "Itaú BBA" (relatório do banco sobre outros).
MENOS = {"Vale": "a pena|lembrar|mais|tudo|ressaltar|destacar|a ", "BB": "Seguridade|Seguros|Investimentos|BI",
         "Banco do Brasil": "Seguridade", "Itaú": "BBA", "Bradesco": "BBI"}


def _nomes(ativo: Ativo) -> list[str]:
    """Como a imprensa costuma chamar a empresa, a partir do nome cadastrado."""
    curto = re.split(r" (?:S[./]?A\b|Inc\b|Corp|USD|ON\b|PN\b|Unibanco|Holding|Participações|Fundo|-|\()|,", ativo.nome)[0]
    curto = re.sub(r"^(?:Banco|Companhia|Cia\.?) (?!d[aeo]\b)", "", curto).strip()
    return [n for n in dict.fromkeys([curto, *APELIDOS.get(ativo.curto[:4], [])]) if len(n) > 1]


def citados(titulo: str, ativos: list[Ativo]) -> list[str]:
    """Ativos da lista citados no título, pelo código ou pelo nome."""
    achados = []
    for a in ativos:
        nomes = "|".join(re.escape(n) + (rf"(?! (?:{MENOS[n]})\b)" if n in MENOS else "") for n in _nomes(a))
        raiz = re.match(r"([A-Z][A-Z0-9]{3})\d{1,2}$", a.curto)
        codigo = raiz[1] + r"\d{1,2}" if raiz else re.escape(a.curto)
        if re.search(rf"(?<!\w)(?:{codigo}{'|' + nomes if nomes else ''})(?!\w)", titulo):
            achados.append(a.curto)
    return achados


# ---------------------------------------------------------------- Banco Central


def hoje() -> date:
    return datetime.now(SP).date()


def serie_sgs(codigo: str) -> Dado:
    def buscar() -> Dado:
        from bcb import sgs

        # A meta da Selic é publicada com datas futuras (até o próximo Copom),
        # por isso o corte em hoje.
        fim = hoje()
        tabela = sgs.get(
            {"v": int(codigo)}, start=(fim - timedelta(days=150)).isoformat(),
            end=fim.isoformat(), timeout=TIMEOUT,
        )
        serie = tabela["v"].dropna()
        pontos = [[d.date().isoformat(), float(v)] for d, v in serie.items() if d.date() <= fim]
        if not pontos:
            raise SemDados("veio sem dados")
        return Dado(SGS, pontos, pontos[-1][0])

    return _buscar(f"sgs:{codigo}", SGS, buscar)


def dolar_ptax() -> Dado:
    def buscar() -> Dado:
        from bcb import PTAX as ApiPTAX

        ponto = ApiPTAX().get_endpoint("CotacaoDolarPeriodo")
        fim = hoje()
        tabela = ponto.get(
            dataInicial=(fim - timedelta(days=20)).isoformat(),
            dataFinalCotacao=fim.isoformat(), timeout=TIMEOUT,
        )
        if tabela.empty:
            raise SemDados("veio sem cotações")
        tabela = tabela.sort_values("dataHoraCotacao")
        pontos = [[d.date().isoformat(), float(v)]
                  for d, v in zip(tabela["dataHoraCotacao"], tabela["cotacaoVenda"])]
        ultima = tabela.iloc[-1]
        quando = ultima["dataHoraCotacao"].to_pydatetime().replace(tzinfo=SP)
        return Dado(PTAX, pontos, quando.isoformat(timespec="minutes"),
                    {"compra": float(ultima["cotacaoCompra"])})

    return _buscar("ptax", PTAX, buscar)


def focus() -> Dado:
    """Mediana do Focus para o ano que vem, na pesquisa mais recente."""
    ano = str(hoje().year + 1)

    def buscar() -> Dado:
        from bcb import Expectativas

        ponto = Expectativas().get_endpoint("ExpectativasMercadoAnuais")
        desde = (hoje() - timedelta(days=21)).isoformat()
        valores: dict[str, dict] = {}
        for indicador in FOCUS_INDICADORES:
            # baseCalculo 0 = respostas dos últimos 30 dias, a do relatório Focus
            tabela = ponto.get(
                filter=(ponto.Indicador == indicador) & (ponto.DataReferencia == ano)
                & (ponto.Data >= desde) & (ponto.baseCalculo == 0),
                timeout=TIMEOUT,
            )
            if tabela.empty:
                continue
            linha = tabela.sort_values("Data").iloc[-1]
            valores[indicador] = {
                "mediana": float(linha["Mediana"]),
                "data": linha["Data"].date().isoformat(),
            }
        if not valores:
            raise SemDados(f"veio sem projeções para {ano}")
        quando = max(v["data"] for v in valores.values())
        return Dado(FOCUS, [], quando, {"ano": ano, "valores": valores})

    return _buscar(f"focus:{ano}", FOCUS, buscar)
