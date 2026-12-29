"""Busca de dados: Banco Central (python-bcb) e Yahoo Finance (yfinance).

Regra da casa: nenhum valor nasce aqui. Tudo vem de uma fonte e carrega a data
que a fonte informou. Se a fonte falha, devolvemos o último dado que ela já
entregou (guardado em disco), com o erro ao lado, ou nada.
"""

from __future__ import annotations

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


def _arquivo_cache() -> Path:
    pasta = os.environ.get("TERMINAL_BR_CACHE")
    if not pasta:
        pasta = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "terminal-br"
    return Path(pasta) / "ultimo_dado.json"


_trava = threading.Lock()
_memoria: dict[str, dict] | None = None


def _carregar() -> dict[str, dict]:
    global _memoria
    if _memoria is None:
        try:
            _memoria = json.loads(_arquivo_cache().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _memoria = {}
    return _memoria


def guardado(chave: str, fonte: str) -> Dado:
    """Último dado que a fonte entregou, ou um Dado vazio."""
    with _trava:
        bruto = _carregar().get(chave)
    try:
        return Dado(**{**bruto, "fonte": fonte, "erro": None}) if bruto else Dado(fonte)
    except TypeError:  # arquivo de uma versão antiga
        return Dado(fonte)


def _guardar(chave: str, dado: Dado) -> None:
    with _trava:
        memoria = _carregar()
        memoria[chave] = asdict(dado)
        try:
            arquivo = _arquivo_cache()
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


def cotacao(codigo: str) -> Dado:
    def buscar() -> Dado:
        import yfinance as yf

        papel = yf.Ticker(codigo)
        tabela = papel.history(
            period="6mo", interval="1d", auto_adjust=False, actions=False,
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


# --------------------------------------------------------------------- notícias

# jornal -> (endereço do RSS, páginas, seções que interessam; None = todas).
# O RSS de mercados da InfoMoney vem vazio, por isso o geral, filtrado por seção.
JORNAIS = {
    "InfoMoney": ("https://www.infomoney.com.br/feed/", 3,
                  {"Mercados", "Economia", "Onde Investir", "Business"}),
    "Money Times": ("https://www.moneytimes.com.br/mercados/feed/", 2, None),
}
DIAS_NOTICIAS, MAX_NOTICIAS = 3, 80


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
        desde = (datetime.now(SP) - timedelta(days=DIAS_NOTICIAS)).isoformat()
        todos = {i["link"]: i for i in guardado(f"noticias:{jornal}", jornal).extra.get("itens", [])}
        todos.update((i["link"], i) for i in novos)
        itens = sorted((i for i in todos.values() if i["hora"] >= desde), key=lambda i: i["hora"], reverse=True)
        if not itens:
            raise SemDados("sem notícias recentes")
        return Dado(jornal, [], itens[0]["hora"], {"itens": itens[:MAX_NOTICIAS]})

    return _buscar(f"noticias:{jornal}", jornal, buscar)


APELIDOS = {"MGLU": ["Magalu"], "WEGE": ["Weg"], "PETR": ["Petrobras"], "BBAS": ["BB"]}


def _nomes(ativo: Ativo) -> list[str]:
    """Como a imprensa costuma chamar a empresa, a partir do nome cadastrado."""
    curto = re.split(r" (?:S[./]?A\b|Inc\b|Corp|USD|ON\b|PN\b|Unibanco|Holding|Participações|Fundo|-|\()|,", ativo.nome)[0]
    curto = re.sub(r"^(?:Banco|Companhia|Cia\.?) (?!d[aeo]\b)", "", curto).strip()
    return [n for n in [curto, *APELIDOS.get(ativo.curto[:4], [])] if len(n) > 1]


def citados(titulo: str, ativos: list[Ativo]) -> list[str]:
    """Ativos da lista citados no título, pelo código ou pelo nome."""
    achados = []
    for a in ativos:
        # "Vale" também é verbo: "Vale a pena", "Vale lembrar"
        nomes = "|".join(re.escape(n) + (r"(?! (?:a pena|lembrar|mais|tudo|ressaltar|destacar|a )\b)" if n == "Vale" else "")
                         for n in _nomes(a))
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
