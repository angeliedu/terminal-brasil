"""Terminal de mercado do Brasil. Rode `terminal` (Windows) ou `./terminal.sh`."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Input, Static

import fontes
import negociacao
import planilha
import proventos
from fontes import ACOES, FOCUS, INDICES, PTAX, SERIES, SGS, SP, YAHOO, Ativo, Dado, Posicao

ALTA, BAIXA, AVISO, FRACO, DESTAQUE = "#3ddc84", "#ff6b6b", "#ffb000", "#8a8f98", "#ffb000"
AZUL = "#5aa9ff"
PREGOES_MINI = 10


# ------------------------------------------------------------------- formatação


def num(valor: float | None, casas: int = 2) -> str:
    if valor is None:
        return "—"
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def quando(iso: str | None, ano: bool = False) -> str:
    """Data que a fonte informou, com a hora quando ela informa a hora."""
    if not iso:
        return "sem data"
    d = datetime.fromisoformat(iso)
    texto = d.strftime("%d/%m/%Y" if ano or d.year != fontes.hoje().year else "%d/%m")
    return texto + d.strftime(" %H:%M") if "T" in iso else texto


def preco(ativo: Ativo, dado: Dado) -> Text:
    """Preço na lista. A moeda só aparece quando não é real."""
    if dado.valor is None or ativo.unidade == "R$":
        return Text(num(dado.valor), justify="right")
    return Text(f"{ativo.unidade} {num(dado.valor, 0 if dado.valor >= 1000 else 2)}", justify="right")


def variacao(dado: Dado) -> Text:
    v = dado.variacao
    if v is None:
        return Text("—", FRACO)
    v = round(v, 2) + 0.0
    sinal, cor = ("▲ +", ALTA) if v > 0 else ("▼ ", BAIXA) if v < 0 else ("  ", FRACO)
    return Text(f"{sinal}{num(v)}%", cor)


def cor_num(v: float) -> str:
    v = round(v, 2)
    return ALTA if v > 0 else BAIXA if v < 0 else FRACO


def cor_de(dado: Dado) -> str:
    return cor_num(dado.variacao or 0)


def mini(dado: Dado, largura: int = PREGOES_MINI) -> Text:
    valores = [v for _, v in dado.pontos[-largura:]]
    if len(valores) < 2:
        return Text("sem histórico" if not valores else "—", FRACO)
    menor, maior = min(valores), max(valores)
    faixa = (maior - menor) or 1
    return Text("".join("▁▂▃▄▅▆▇█"[round((v - menor) / faixa * 7)] for v in valores), cor_de(dado))


def rodape(fonte: str, dado: Dado, carregando: bool, data: str | None = None) -> Text:
    """Linha de fonte e data. Em caso de falha, diz quem falhou e a idade do dado."""
    dia = quando(dado.quando, ano=True).split()[0] if dado.quando else None
    if dado.erro:
        return Text(f"⚠ {fonte} falhou · " + (f"último {dia}" if dia else "sem dado anterior"), AVISO)
    if carregando:
        return Text(f"{fonte}: buscando…" + (f" · último {dia}" if dia else ""), FRACO)
    return Text(f"{fonte} · {data or quando(dado.quando, ano=True)}", FRACO)


# --------------------------------------------------------------------- gráfico


def linha_braille(valores: list[float], largura: int, altura: int, limites: tuple | None = None) -> list[str]:
    """Desenha a série com pontos braille (2x4 por caractere)."""
    pl, pa = largura * 2, altura * 4
    menor, maior = limites or (min(valores), max(valores))
    faixa = (maior - menor) or 1
    n = len(valores)
    ys = []
    for x in range(pl):
        pos = x * (n - 1) / (pl - 1)
        i = min(int(pos), n - 2)
        v = valores[i] + (valores[i + 1] - valores[i]) * (pos - i)
        ys.append(round((maior - v) / faixa * (pa - 1)))
    bits = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
    tela = [[0] * largura for _ in range(altura)]
    antes = ys[0]
    for x, y in enumerate(ys):
        a, b = sorted((antes, y))
        for yy in range(a, b + 1):
            tela[yy // 4][x // 2] |= bits[yy % 4][x % 2]
        antes = y
    return ["".join(chr(0x2800 + c) if c else " " for c in linha) for linha in tela]


class Grafico(Widget):
    """Gráfico grande da ação escolhida."""

    ativo: Ativo = ACOES[0]
    dado: Dado = Dado(YAHOO)
    carregando = True

    def mostrar(self, ativo: Ativo, dado: Dado, carregando: bool) -> None:
        self.ativo, self.dado, self.carregando = ativo, dado, carregando
        self.border_title = f"{ativo.curto} · {ativo.nome} · últimos 6 meses"
        fonte = rodape(YAHOO, dado, carregando).plain
        self.border_subtitle = fonte
        self.styles.border_subtitle_color = AVISO if dado.erro else FRACO
        self.refresh()

    def render(self) -> Text:
        d, (largura, altura) = self.dado, self.size
        if len(d.pontos) < 2:
            if d.erro:
                return Text(f"{YAHOO} não respondeu ({d.erro}).\nNenhum dado anterior guardado para {self.ativo.curto}.", AVISO)
            return Text("buscando…" if self.carregando else "sem histórico", FRACO)

        valores = [v for _, v in d.pontos]
        menor, maior = min(valores), max(valores)
        texto = Text(no_wrap=True, overflow="crop")
        texto.append(f"{self.ativo.unidade} {num(d.valor)}  ", "bold")
        texto.append_text(variacao(d))
        texto.append(f" contra {quando(d.pontos[-2][0])}", FRACO)
        no_periodo = Text(f"   mín {num(menor)}  máx {num(maior)}", FRACO)
        if texto.cell_len + no_periodo.cell_len <= largura:
            texto.append_text(no_periodo)

        linhas = max(altura - 2, 1)
        eixo = max(len(num(maior)), len(num(menor))) + 1
        util = largura - eixo
        if util < 4 or altura < 4:
            return texto
        desenho = linha_braille(valores, util, linhas)
        marcas = {0: maior, linhas - 1: menor}
        if linhas >= 5:
            meio = linhas // 2
            marcas[meio] = maior - (maior - menor) * meio / (linhas - 1)
        for i, linha in enumerate(desenho):
            rotulo = num(marcas[i]) if i in marcas else ""
            texto.append(f"\n{rotulo:>{eixo - 1}} ", FRACO)
            texto.append(linha, cor_de(d))

        # datas do primeiro, do meio e do último ponto, no lugar certo do eixo
        datas = [quando(d.pontos[i][0]) for i in (0, (len(valores) - 1) // 2, -1)]
        regua = list(" " * util)
        for rotulo, inicio in zip(datas, (0, util // 2 - len(datas[1]) // 2, util - len(datas[2]))):
            if inicio >= 0:
                regua[inicio : inicio + len(rotulo)] = rotulo
        texto.append("\n" + " " * eixo + "".join(regua[:util]), FRACO)
        return texto


# --------------------------------------------------------------- adicionar ativo


class Adicionar(ModalScreen):
    """Pede um código, confere no Yahoo e só fecha se o ativo existir."""

    BINDINGS = [("escape", "dismiss", "Cancelar")]
    CSS = """
    Adicionar { align: center middle; background: #000000 60%; }
    #caixa { width: 62; height: auto; border: round #ffb000; border-title-color: #ffb000; background: #14181d; padding: 1 2; }
    #caixa Input { margin: 1 0; }
    #caixa Static { height: auto; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa") as caixa:
            caixa.border_title = "Adicionar ativo"
            yield Static(Text("Código da B3 (ABEV3, KNRI11) ou do Yahoo (AAPL, ETH-USD)", FRACO))
            yield Input(placeholder="ABEV3", max_length=20)
            yield Static(Text("Enter adiciona · Esc cancela", FRACO), id="aviso")

    def on_input_submitted(self, evento: Input.Submitted) -> None:
        if evento.value.strip() and not evento.input.disabled:
            evento.input.disabled = True
            self.query_one("#aviso", Static).update(Text(f"Conferindo no {YAHOO}…", FRACO))
            self.conferir(evento.value)

    @work(thread=True, exclusive=True)
    def conferir(self, texto: str) -> None:
        resultado = fontes.procurar(texto)
        self.app.call_from_thread(self.respondeu, resultado)

    def respondeu(self, resultado) -> None:
        if not self.is_current:  # a pessoa cancelou enquanto o Yahoo respondia
            return
        if isinstance(resultado, str):
            self.query_one("#aviso", Static).update(Text(resultado, AVISO))
            caixa = self.query_one(Input)
            caixa.disabled = False
            caixa.focus()
        else:
            self.dismiss(resultado)


# -------------------------------------------------------------------- notícias


class Noticias(ModalScreen):
    """Tela cheia de manchetes. Esc volta para a tela principal, que não muda."""

    BINDINGS = [
        ("escape", "dismiss", "Voltar"),
        ("enter", "abrir", "Abrir no navegador"),
        ("c", "filtrar('carteira')", "Só da minha carteira"),
        ("f", "filtrar('lista')", "Só da minha lista"),
        ("r", "atualizar", "Atualizar agora"),
        ("q", "app.quit", "Sair"),
    ]
    CSS = """
    Noticias { background: #0b0d10; layout: vertical; }
    Noticias DataTable { height: 1fr; max-height: 100%; }
    #resumo { height: 8; border: round #2c323b; border-title-color: #ffb000; border-subtitle-color: #8a8f98; padding: 0 1; }
    #jornais { height: auto; max-height: 6; padding: 0 1; }
    """

    def __init__(self, lista: list[Ativo], carteira: list[Ativo]) -> None:
        super().__init__()
        self.grupos = {"lista": lista, "carteira": carteira}
        self.ativos = list({a.codigo: a for a in carteira + lista}.values())
        self.dados = {j: fontes.guardado(f"noticias:{j}", j) for j in fontes.JORNAIS}
        self.pendentes: set[str] = set()
        self.chegou: set[str] = set()
        self.filtro = ""  # "" = todas, ou "lista" ou "carteira"
        self.itens: dict[str, dict] = {}  # link -> manchete na tela

    def compose(self) -> ComposeResult:
        yield DataTable(cursor_type="row")
        yield Static(id="resumo")
        yield Static(id="jornais")
        yield Footer()

    def on_mount(self) -> None:
        tabela = self.query_one(DataTable)
        for chave, titulo, largura in (("hora", "Hora", 11), ("jornal", "Fonte", 14), ("ativo", "Ativo", 6)):
            tabela.add_column(titulo, key=chave, width=largura)
        tabela.add_column("Manchete", key="titulo")
        self.query_one("#resumo").border_title = "Notícia escolhida · Enter abre no navegador"
        tabela.focus()
        self.action_atualizar()
        self.set_interval(5 * 60, self.action_atualizar)

    def action_atualizar(self) -> None:
        for jornal in fontes.JORNAIS:
            if jornal not in self.pendentes:
                self.pendentes.add(jornal)
                self.buscar(jornal)
        self.desenhar()

    @work(thread=True)
    def buscar(self, jornal: str) -> None:
        dado = fontes.noticias(jornal)
        self.app.call_from_thread(self.recebeu, jornal, dado)

    def recebeu(self, jornal: str, dado: Dado) -> None:
        self.pendentes.discard(jornal)
        self.dados[jornal] = dado
        if not dado.erro:
            self.chegou.add(jornal)
        if self.is_attached:
            self.desenhar()

    def action_filtrar(self, grupo: str) -> None:
        self.filtro = "" if self.filtro == grupo else grupo
        self.desenhar()

    def escolhida(self) -> dict | None:
        tabela = self.query_one(DataTable)
        if not tabela.row_count:
            return None
        return self.itens.get(tabela.coordinate_to_cell_key(tabela.cursor_coordinate).row_key.value)

    def action_abrir(self) -> None:
        if noticia := self.escolhida():
            self.app.open_url(noticia["link"])

    def on_resize(self) -> None:
        self.desenhar()

    def on_data_table_row_selected(self) -> None:  # Enter com a lista em foco
        self.action_abrir()

    def on_data_table_row_highlighted(self) -> None:
        self.desenhar_resumo()

    def desenhar(self) -> None:
        tabela = self.query_one(DataTable)
        # No topo, continua no topo e mostra a mais nova; senão, segue a notícia escolhida.
        antes = self.escolhida() if tabela.cursor_row > 0 else None
        todas, por_dia, self.ocultas = [], Counter(), set()
        for jornal, dado in self.dados.items():
            for item in dado.extra.get("itens", []):  # da mais nova para a mais velha
                ativos = fontes.citados(item["titulo"], self.grupos.get(self.filtro, self.ativos))
                if self.filtro and not ativos:
                    continue
                dia = (jornal, item["hora"][:10])
                por_dia[dia] += 1
                if not self.filtro and not ativos and por_dia[dia] > fontes.POR_DIA.get(jornal, fontes.MAX_NOTICIAS):
                    self.ocultas.add(jornal)
                    continue
                todas.append({**item, "jornal": jornal, "ativos": ativos})
        todas.sort(key=lambda i: i["hora"], reverse=True)
        self.itens = {i["link"]: i for i in todas}
        tabela.clear()
        cabe = max(self.size.width - 48, 20)  # o que sobra depois de hora, fonte e ativo
        for link, i in self.itens.items():
            titulo = i["titulo"] if len(i["titulo"]) <= cabe else i["titulo"][: cabe - 1].rstrip() + "…"
            marca = i["ativos"][0] + ("+" if len(i["ativos"]) > 1 else "") if i["ativos"] else ""
            tabela.add_row(Text(quando(i["hora"]), FRACO), Text(i["jornal"]), Text(marca, f"bold {DESTAQUE}"),
                           Text(titulo, no_wrap=True), key=link)
        if antes and antes["link"] in self.itens:
            tabela.move_cursor(row=tabela.get_row_index(antes["link"]))
        tabela.border_title = {"": "Notícias do mercado", "lista": "Notícias dos ativos da minha lista",
                               "carteira": "Notícias dos ativos da minha carteira"}[self.filtro]
        self.desenhar_resumo()

        partes = [("Última notícia de cada fonte:", FRACO)]
        for jornal, dado in self.dados.items():
            ultima = quando(dado.quando)
            if dado.erro:
                partes.append((f"⚠ {jornal} falhou ({dado.erro}) · " + (f"última: {ultima}" if dado.quando else "sem notícia anterior"), AVISO))
            elif jornal not in self.chegou:
                partes.append((f"… {jornal} buscando", FRACO))
            else:
                partes.append((f"● {jornal} {ultima}", ALTA))
        for jornal in self.ocultas:
            partes.append((f"{jornal}: aqui só as {fontes.POR_DIA[jornal]} últimas de cada dia; os filtros c e f procuram em todas.", FRACO))
        estado, coluna = Text(), 0
        for texto, cor in partes:  # quebra a linha entre uma fonte e outra, nunca no meio
            if coluna and coluna + 3 + len(texto) > self.size.width - 2:
                estado.append("\n")
                coluna = 0
            estado.append(("   " if coluna else "") + texto, cor)
            coluna += len(texto) + (3 if coluna else 0)
        self.query_one("#jornais", Static).update(estado)

    def desenhar_resumo(self) -> None:
        caixa, noticia = self.query_one("#resumo", Static), self.escolhida()
        if not noticia:
            if self.pendentes - self.chegou:
                aviso = "buscando…"
            elif self.filtro == "carteira" and not self.grupos["carteira"]:
                aviso = "Sua carteira está vazia. Para montar, tecle Esc e depois c. Para ver todas as notícias, tecle c."
            elif self.filtro and any(d.extra.get("itens") for d in self.dados.values()):
                tecla = "c" if self.filtro == "carteira" else "f"
                aviso = f"Nenhuma manchete recente cita os ativos da sua {self.filtro}. Tecle {tecla} para ver todas."
            else:
                aviso = "Nenhuma notícia para mostrar."
            caixa.border_subtitle = ""
            caixa.update(Text(aviso, FRACO))
            return
        texto = Text(noticia["titulo"], "bold")
        if noticia["resumo"]:
            texto.append("\n" + noticia["resumo"], "not bold")
        caixa.update(texto)
        citados = f" · {', '.join(noticia['ativos'])}" if noticia["ativos"] else ""
        caixa.border_subtitle = f"{noticia['jornal']} · {quando(noticia['hora'], ano=True)}{citados}"


# -------------------------------------------------------------------- carteira


def data_br(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def dinheiro(valor: float, unidade: str, sinal: bool = False) -> str:
    frente = "" if unidade == "R$" else f"{unidade} "
    mais = ("+" if valor > 0 else "-" if valor < 0 else "") if sinal else ""
    return f"{mais}{frente}{num(abs(valor) if sinal else valor)}"


def quantidade(q: float) -> str:
    inteiro, _, resto = f"{q:.8f}".rstrip("0").partition(".")
    return num(int(inteiro), 0) + (f",{resto}" if resto else "")


def resultado(valor: float, texto: str) -> Text:
    valor = round(valor, 2) + 0.0
    seta, cor = ("▲ ", ALTA) if valor > 0 else ("▼ ", BAIXA) if valor < 0 else ("", FRACO)
    return Text(seta + texto, cor, justify="right")


def em_reais(valor: float) -> str:
    valor = round(valor, 2) + 0.0
    return f"{'+' if valor > 0 else '-' if valor < 0 else ''}R$ {num(abs(valor))}"


def com_sinal(valor: float, unidade: str) -> str:
    return dinheiro(round(valor, 2) + 0.0, unidade, sinal=True)


def pct_texto(pct: float) -> Text:
    pct = round(pct, 2) + 0.0
    return Text(f"{'+' if pct > 0 else ''}{num(pct)}%", cor_num(pct), justify="right")


def falta_saldo(sem_saldo: tuple) -> str:
    venda, havia = sem_saldo
    return f"Em {data_br(venda.data)} você tinha {quantidade(havia)} {venda.ativo.curto}, e a venda é de {quantidade(venda.quantidade)}."


class Movimento(ModalScreen):
    """Formulário de compra ou venda. Com um movimento pronto, só edita."""

    BINDINGS = [("escape", "dismiss", "Cancelar")]
    CSS = """
    Movimento { align: center middle; background: #000000 60%; }
    Movimento #caixa { width: 66; height: auto; border: round #ffb000; border-title-color: #ffb000; background: #14181d; padding: 1 2; }
    Movimento Static { height: auto; }
    Movimento Input { height: 1; border: none; padding: 0 1; margin-bottom: 1; background: #263445; }
    Movimento Input:focus { border: none; background: #34495f; }
    """

    def __init__(self, tipo: str, pronto: Posicao | None = None, ativo: Ativo | None = None,
                 outros: list[Posicao] = (), codigo: str = "") -> None:
        """`outros` são os demais movimentos do mesmo ativo, para conferir o saldo."""
        super().__init__()
        self.tipo, self.pronto, self.outros, self.codigo = tipo, pronto, list(outros), codigo
        self.ativo = pronto.ativo if pronto else ativo

    def compose(self) -> ComposeResult:
        p, venda = self.pronto, self.tipo == "venda"
        with Vertical(id="caixa") as caixa:
            nome = f" de {self.ativo.curto}" if self.ativo else ""
            caixa.border_title = f"{'Editar' if p else 'Registrar' if venda else 'Adicionar'} {self.tipo}{nome}"
            if not self.ativo:
                yield Static(Text("Código da B3 (PETR4) ou do Yahoo (AAPL)", FRACO))
                yield Input(self.codigo, max_length=20, id="codigo")
            yield Static(Text("Data da venda" if venda else "Data da compra (em branco se não souber)", FRACO))
            yield Input(data_br(p.data) if p else "", placeholder="10/03/2026", max_length=10, id="data")
            yield Static(Text("Quantidade vendida" if venda else "Quantidade", FRACO))
            yield Input(quantidade(p.quantidade) if p else "", placeholder="100", max_length=24, id="qtd")
            yield Static(Text(f"Preço {'recebido' if venda else 'pago'} por unidade, na moeda do ativo", FRACO))
            yield Input(f"{p.preco_medio:.8f}".rstrip("0").rstrip(".").replace(".", ",") if p else "",
                        placeholder="38,50", max_length=24, id="preco")
            yield Static(id="aviso")

    def on_mount(self) -> None:
        self.query(Input).first().focus()
        self.previa()

    def on_input_changed(self) -> None:
        self.previa()

    def campos(self) -> tuple:
        digitada = self.query_one("#data", Input).value.strip()
        return (fontes.ler_data(digitada) if digitada else None,
                fontes.ler_numero(self.query_one("#qtd", Input).value),
                fontes.ler_numero(self.query_one("#preco", Input).value))

    def previa(self) -> None:
        """Mostra como os números foram lidos e, na venda, o resultado, antes de gravar."""
        dia, q, preco = self.campos()
        texto = "Enter confirma · Esc cancela"
        if q and preco:
            u = self.ativo.unidade if self.ativo else ""
            moeda = f"{u} " if u else ""
            conta = f"{quantidade(q)} × {moeda}{num(preco)} = {moeda}{num(q * preco)}\n"
            if self.tipo == "venda" and dia and not isinstance(dia, str):
                nova = Posicao(self.ativo, q, preco, dia.isoformat(), "venda")
                a = fontes.apurar(self.outros + [nova])
                if a.sem_saldo:
                    conta += falta_saldo(a.sem_saldo) + "\n"
                else:
                    feita = next(v for v in a.vendas if v.mov is nova)
                    conta += f"Preço médio {moeda}{num(feita.medio)} · resultado {com_sinal(feita.resultado, u)}\n"
            texto = conta + texto
        self.query_one("#aviso", Static).update(Text(texto, FRACO))

    def avisar(self, texto: str, campo: str) -> None:
        self.query_one("#aviso", Static).update(Text(texto, AVISO))
        self.query_one(f"#{campo}", Input).focus()

    def on_input_submitted(self, evento: Input.Submitted) -> None:
        campos = list(self.query(Input))
        if any(c.disabled for c in campos):
            return
        if evento.input is not campos[-1]:
            campos[campos.index(evento.input) + 1].focus()
            return
        dia, q, preco = self.campos()
        if isinstance(dia, str):
            return self.avisar(dia, "data")
        if dia is None and self.tipo == "venda":
            return self.avisar("A venda precisa da data, para apurar o preço médio do dia.", "data")
        if q is None:
            return self.avisar("Quantidade inválida. Exemplos: 100 ou 0,5", "qtd")
        if preco is None:
            return self.avisar("Preço inválido. Exemplo: 38,50", "preco")
        dia = dia.isoformat() if dia else None
        if self.ativo:
            novo = Posicao(self.ativo, q, preco, dia, self.tipo)
            if sem_saldo := fontes.apurar(self.outros + [novo]).sem_saldo:
                return self.avisar(falta_saldo(sem_saldo), "data" if self.tipo == "compra" else "qtd")
            self.dismiss((novo, None))
            return
        for c in campos:
            c.disabled = True
        self.query_one("#aviso", Static).update(Text(f"Conferindo no {YAHOO}…", FRACO))
        self.conferir(self.query_one("#codigo", Input).value, q, preco, dia)

    @work(thread=True, exclusive=True)
    def conferir(self, codigo: str, q: float, preco: float, dia: str | None) -> None:
        self.app.call_from_thread(self.respondeu, fontes.procurar(codigo), q, preco, dia)

    def respondeu(self, achado, q: float, preco: float, dia: str | None) -> None:
        if not self.is_current:  # a pessoa cancelou enquanto o Yahoo respondia
            return
        if isinstance(achado, str):
            for c in self.query(Input):
                c.disabled = False
            self.avisar(achado, "codigo")
        else:
            self.dismiss((Posicao(achado[0], q, preco, dia), achado[1]))


class Evolucao(Widget):
    """Valor da carteira e total investido, em reais, desde a primeira compra."""

    pontos: list = []
    aviso = ""

    def mostrar(self, pontos: list, aviso: str) -> None:
        self.pontos, self.aviso = pontos, aviso
        self.refresh()

    def colunas(self, total: int) -> tuple[list[float], list[float]]:
        """Reparte o tempo pela largura. O valor vai em linha; o investido, em degraus."""
        dias = [datetime.fromisoformat(d).toordinal() for d, _, _ in self.pontos]
        valores, investidos, i = [], [], 0
        for x in range(total):
            t = dias[0] + (dias[-1] - dias[0]) * x / (total - 1)
            while i < len(dias) - 2 and dias[i + 1] <= t:
                i += 1
            (_, v0, c0), (_, v1, c1) = self.pontos[i], self.pontos[i + 1]
            parte = (t - dias[i]) / (dias[i + 1] - dias[i])
            valores.append(v0 + (v1 - v0) * parte)
            investidos.append(c1 if t >= dias[i + 1] else c0)
        return valores, investidos

    def render(self) -> Text:
        largura, altura = self.size
        if len(self.pontos) < 2:
            return Text(self.aviso, FRACO)
        _, valor, investido = self.pontos[-1]
        t = Text(no_wrap=True, overflow="crop")
        t.append("━ Valor ", DESTAQUE).append(f"R$ {num(valor)}", "bold")
        t.append("    ━ Investido ", AZUL).append(f"R$ {num(investido)}", "bold")
        linhas = altura - 2
        todos = [v for p in self.pontos for v in p[1:]]
        menor, maior = min(todos), max(todos)
        eixo = max(len(num(maior, 0)), len(num(menor, 0))) + 1
        util = largura - eixo
        if linhas < 2 or util < 10:
            return t
        valores, investidos = self.colunas(util * 2)
        frente = linha_braille(valores, util, linhas, (menor, maior))
        fundo = linha_braille(investidos, util, linhas, (menor, maior))
        marcas = {0: maior, linhas - 1: menor}
        if linhas >= 5:
            marcas[linhas // 2] = maior - (maior - menor) * (linhas // 2) / (linhas - 1)
        for y in range(linhas):
            t.append(f"\n{num(marcas[y], 0) if y in marcas else '':>{eixo - 1}} ", FRACO)
            for a, b in zip(frente[y], fundo[y]):  # na mesma célula, os pontos das duas com a cor do valor
                if a != " " and b != " ":
                    a = chr(ord(a) | ord(b))
                t.append(a if a != " " else b, DESTAQUE if a != " " else AZUL)
        inicio, fim = data_br(self.pontos[0][0]), data_br(self.pontos[-1][0])
        t.append("\n" + " " * eixo + inicio + " " * max(util - len(inicio) - len(fim), 1) + fim, FRACO)
        return t


class Carteira(ModalScreen):
    """Posição por ativo ou, com a tecla m, as compras e vendas uma a uma."""

    BINDINGS = [
        ("escape", "dismiss", "Voltar"),
        ("a", "comprar", "Compra"),
        ("v", "vender", "Venda"),
        ("m", "alternar", "Posição / lista"),
        ("e", "editar", "Editar"),
        ("d", "apagar", "Apagar"),
        ("p", "dividendos", "Dividendos"),
        ("i", "importar", "Importar"),
        ("r", "atualizar", "Atualizar"),
        ("q", "app.quit", "Sair"),
    ]
    CSS = """
    Carteira { background: #0b0d10; layout: vertical; }
    Carteira DataTable { height: auto; min-height: 4; max-height: 40%; scrollbar-size: 1 1; }
    Evolucao { height: 1fr; min-height: 8; border: round #2c323b; border-title-color: #ffb000; padding: 0 1; }
    #total { height: auto; border: round #2c323b; border-title-color: #ffb000; border-subtitle-color: #8a8f98; padding: 0 1; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.apagando: str | None = None
        self.detalhe = False  # False: uma linha por ativo; True: uma por compra ou venda
        self.linhas: list[str] = []  # chave de cada linha: código do ativo ou índice do movimento

    def compose(self) -> ComposeResult:
        yield DataTable(cursor_type="row")
        yield Static(id="total")
        yield Evolucao()
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#total").border_title = "Total em reais"
        self.query_one(Evolucao).border_title = "Evolução da carteira"
        self.query_one(DataTable).focus()
        self.app.buscar_historico()
        self.desenhar()

    def action_atualizar(self) -> None:
        self.app.action_atualizar()
        self.app.buscar_historico(tudo=True)

    # --- o que está escolhido

    def chave(self) -> str | None:
        linha = self.query_one(DataTable).cursor_row
        return self.linhas[linha] if 0 <= linha < len(self.linhas) else None

    def codigo_escolhido(self) -> str | None:
        chave = self.chave()
        return self.app.carteira[int(chave)].ativo.codigo if chave is not None and self.detalhe else chave

    def movimento_escolhido(self) -> int | None:
        """Índice do movimento. Na posição, só se o ativo tiver um único; senão abre a lista."""
        chave = self.chave()
        if chave is None:
            return None
        if self.detalhe:
            return int(chave)
        do_ativo = [i for i, p in enumerate(self.app.carteira) if p.ativo.codigo == chave]
        if len(do_ativo) == 1:
            return do_ativo[0]
        self.detalhe = True
        self.desenhar(str(do_ativo[0]))
        self.notify("Este ativo tem mais de um movimento. Escolha qual deles e tecle de novo.")
        return None

    def outros(self, codigo: str, menos: int | None = None) -> list[Posicao]:
        return [p for i, p in enumerate(self.app.carteira) if p.ativo.codigo == codigo and i != menos]

    def on_data_table_row_highlighted(self, evento: DataTable.RowHighlighted) -> None:
        if evento.row_key.value != self.apagando:
            self.apagando = None

    def on_data_table_row_selected(self) -> None:  # Enter
        self.action_editar()

    # --- ações

    def action_alternar(self) -> None:
        codigo, self.detalhe = self.codigo_escolhido(), not self.detalhe
        if self.detalhe:
            codigo = next((str(i) for i, p in enumerate(self.app.carteira) if p.ativo.codigo == codigo), None)
        self.desenhar(codigo)

    def action_importar(self) -> None:
        self.app.push_screen(Importar("negociação", "movimentação"), self.leu)

    def leu(self, lido) -> None:
        if lido:
            self.app.push_screen(Conferir(lido), self.importou)

    def importou(self, propostas) -> None:
        if not propostas:
            return
        try:
            fontes.copiar_carteira()
        except OSError:
            self.notify("Não consegui guardar uma cópia da carteira atual, então não importei nada.", severity="error", timeout=15)
            return
        app = self.app
        app.carteira[:] = negociacao.aplicar(app.carteira, propostas)
        app.cotacoes.update({p.ativo.codigo: p.dado for p in propostas if p.ativo})
        app.guardar_carteira()
        app.buscar_historico()
        quantos = sum(p.novas for p in propostas if p.usar_b3 and not p.recusa)
        self.notify("1 lançamento importado da B3." if quantos == 1 else f"{quantos} lançamentos importados da B3.")
        if app.ultimo_arquivo:
            self.notify("Este arquivo também traz seus dividendos: tecle p, depois i e Enter.", timeout=15)
        self.detalhe = False
        self.desenhar()

    def action_dividendos(self) -> None:
        self.app.push_screen(Dividendos())

    def action_comprar(self) -> None:
        sugestao = self.codigo_escolhido() or self.app.escolhida.codigo
        self.app.push_screen(Movimento("compra", codigo=sugestao.removesuffix(".SA")), self.gravar)

    def action_vender(self) -> None:
        codigo = self.codigo_escolhido()
        if codigo is None:
            self.notify("Adicione a compra antes de registrar a venda.", severity="warning")
            return
        movs = self.outros(codigo)
        if not fontes.apurar(movs).quantidade:
            self.notify(f"Você não tem mais {movs[0].ativo.curto} para vender.", severity="warning")
            return
        self.app.push_screen(Movimento("venda", ativo=movs[0].ativo, outros=movs), self.gravar)

    def action_editar(self) -> None:
        onde = self.movimento_escolhido()
        if onde is not None:
            p = self.app.carteira[onde]
            self.app.push_screen(Movimento(p.tipo, pronto=p, outros=self.outros(p.ativo.codigo, onde)),
                                 lambda resposta: self.gravar(resposta, onde))

    def gravar(self, resposta, onde: int | None = None) -> None:
        if not resposta:
            return
        novo, dado = resposta
        posicoes = self.app.carteira
        if dado:
            self.app.cotacoes[novo.ativo.codigo] = dado
        if onde is None:
            posicoes.append(novo)
        else:
            posicoes[onde] = novo
        self.app.guardar_carteira()
        self.app.buscar_historico()
        indice = next(i for i, p in enumerate(posicoes) if p is novo)
        self.desenhar(str(indice) if self.detalhe else novo.ativo.codigo)

    def action_apagar(self) -> None:
        onde = self.movimento_escolhido()
        if onde is None:
            return
        p = self.app.carteira[onde]
        if sem_saldo := fontes.apurar(self.outros(p.ativo.codigo, onde)).sem_saldo:
            self.notify(f"A venda de {data_br(sem_saldo[0].data)} depende desta compra. Apague a venda antes.", severity="warning")
            return
        if self.apagando != self.chave():
            self.apagando = self.chave()
            quando_foi = f" de {data_br(p.data)}" if p.data else ""
            self.notify(f"Tecle d de novo para apagar a {p.tipo} de {p.ativo.curto}{quando_foi}.", severity="warning")
            return
        self.apagando = None
        del self.app.carteira[onde]
        self.app.guardar_carteira()
        self.desenhar()

    # --- desenho

    def desenhar(self, escolher: str | None = None) -> None:
        """`escolher` é a chave da linha que deve ficar marcada; sem ela, mantém a atual."""
        tabela = self.query_one(DataTable)
        linha, escolher = tabela.cursor_row, escolher or self.chave()
        tabela.clear(columns=True)
        self.linhas = []
        (self.linhas_movimentos if self.detalhe else self.linhas_posicao)(tabela)
        if self.linhas:
            linha = self.linhas.index(escolher) if escolher in self.linhas else min(max(linha, 0), len(self.linhas) - 1)
            tabela.move_cursor(row=linha)
        self.desenhar_total()
        self.desenhar_evolucao()

    def colunas(self, tabela: DataTable, texto: str, numeros: str, fim: str = "") -> None:
        # sem largura fixa: um número grande alarga a coluna em vez de ser cortado
        for titulo in texto.split("|"):
            tabela.add_column(titulo)
        for titulo in numeros.split("|"):
            tabela.add_column(Text(titulo, justify="right"))
        if fim:
            tabela.add_column(fim)

    def linhas_posicao(self, tabela: DataTable) -> None:
        tabela.border_title = "Minha carteira · posição por ativo"
        tabela.border_subtitle = "guardada só neste computador"
        self.colunas(tabela, "Código|Desde", "Quantidade|Preço médio|Preço|Valor hoje|Resultado|%", "Dado de")
        for codigo, movs in fontes.por_ativo(self.app.carteira).items():
            a, ativo = fontes.apurar(movs), movs[0].ativo
            if not a.quantidade and not a.sem_saldo:
                continue  # todo vendido: aparece só nos movimentos e no total
            u, d = ativo.unidade, self.app.cotacoes.get(codigo) or Dado(YAHOO)
            datas = [p.data for p in movs if p.tipo == "compra"]
            celulas = [Text(codigo.removesuffix(".SA"), f"bold {DESTAQUE}"),
                       Text("sem data", AVISO) if None in datas or not datas else Text(data_br(min(datas)))]
            if a.sem_saldo:
                celulas += [Text("venda maior que o saldo", AVISO)] + [Text("—", FRACO, justify="right")] * 5
            else:
                celulas += [Text(quantidade(a.quantidade), justify="right"), Text(dinheiro(a.medio, u), justify="right")]
                if d.valor is None:
                    celulas += [Text("—", FRACO, justify="right")] * 4
                else:
                    valor = a.quantidade * d.valor
                    lucro = round(valor, 2) - round(a.custo, 2)
                    celulas += [Text(dinheiro(d.valor, u), justify="right"), Text(dinheiro(valor, u), justify="right"),
                                resultado(lucro, com_sinal(lucro, u)), pct_texto((valor / a.custo - 1) * 100)]
            if d.erro:
                celulas.append(Text(f"⚠ {quando(d.quando).split()[0]}" if d.quando else "⚠ sem dado", AVISO))
            else:
                celulas.append(Text(quando(d.quando) if d.quando else "buscando…", FRACO))
            tabela.add_row(*celulas, key=codigo)
            self.linhas.append(codigo)

    def linhas_movimentos(self, tabela: DataTable) -> None:
        tabela.border_title = "Minha carteira · compras e vendas"
        tabela.border_subtitle = "resultado da venda: preço recebido menos o preço médio das compras até o dia"
        self.colunas(tabela, "Código|Tipo|Data", "Quantidade|Preço|Total|Preço médio|Resultado|%")
        posicoes = self.app.carteira
        for movs in fontes.por_ativo(posicoes).values():
            feitas = {id(v.mov): v for v in fontes.apurar(movs).vendas}
            for p in sorted(movs, key=lambda p: (p.data or "", p.tipo == "venda")):
                u, v = p.ativo.unidade, feitas.get(id(p))
                celulas = [Text(p.ativo.codigo.removesuffix(".SA"), f"bold {DESTAQUE}"), Text(p.tipo.capitalize(), AZUL if p.tipo == "venda" else ""),
                           Text(data_br(p.data)) if p.data else Text("sem data", AVISO),
                           Text(quantidade(p.quantidade), justify="right"), Text(dinheiro(p.preco_medio, u), justify="right"),
                           Text(dinheiro(p.custo, u), justify="right")]
                if v:
                    celulas += [Text(dinheiro(v.medio, u), justify="right"), resultado(v.resultado, com_sinal(v.resultado, u)),
                                pct_texto((p.preco_medio / v.medio - 1) * 100)]
                else:
                    celulas += [Text("")] * 3
                chave = str(next(i for i, x in enumerate(posicoes) if x is p))
                tabela.add_row(*celulas, key=chave)
                self.linhas.append(chave)

    def desenhar_total(self) -> None:
        caixa, posicoes = self.query_one("#total", Static), self.app.carteira
        if not posicoes:
            caixa.border_subtitle = ""
            caixa.update(Text("Sua carteira está vazia. Tecle a para adicionar uma compra ou i para importar da B3.\n"
                              "Os dados ficam só neste computador.", FRACO))
            return
        cotacoes, ptax = self.app.cotacoes, self.app.ptax
        total = fontes.somar(posicoes, cotacoes, self.app.serie_dolar())
        com_saldo = {c for c, movs in fontes.por_ativo(posicoes).items() if fontes.apurar(movs).quantidade}
        t = Text()
        if total.contadas:
            lucro = round(total.valor, 2) - round(total.custo, 2)  # fecha com os números da tela
            t.append("Valor hoje  ", FRACO).append(f"R$ {num(total.valor)}", "bold")
            t.append("     Investido  ", FRACO).append(f"R$ {num(total.custo)}", "bold")
            t.append("     Resultado  ", FRACO)
            pct = f" ({pct_texto(lucro / total.custo * 100).plain})" if total.custo else ""
            t.append_text(resultado(lucro, em_reais(lucro) + pct))
            if total.vendas:
                realizado = round(total.realizado, 2)
                t.append("\nJá vendido  ", FRACO).append(f"R$ {num(total.vendido)}", "bold")
                t.append("     Resultado das vendas  ", FRACO).append_text(resultado(realizado, em_reais(realizado)))
                t.append("     Somando tudo  ", FRACO).append_text(resultado(lucro + realizado, em_reais(lucro + realizado)))
        else:
            t.append("Ainda não dá para somar.", AVISO)
        if total.em_dolar:
            t.append(f"\nDólar: {PTAX} de venda, o do dia em cada compra e venda e o de {quando(ptax.quando, ano=True)} (R$ {num(ptax.valor, 4)}) no valor.", FRACO)
            if ptax.erro:
                t.append(f"\n⚠ {PTAX} falhou. Usei o último dólar recebido.", AVISO)
        if total.dolar_de_hoje:
            t.append(f"\n⚠ Sem o câmbio da compra: {', '.join(dict.fromkeys(total.dolar_de_hoje))}. O investido usa o dólar de hoje.", AVISO)
        if total.fora:
            t.append("\n⚠ Fora do total: " + ", ".join(f"{c} ({m})" for c, m in dict.fromkeys(total.fora)), AVISO)
        velhas = list(dict.fromkeys(p.ativo.curto for p in posicoes if p.ativo.codigo in com_saldo and (d := cotacoes.get(p.ativo.codigo)) and d.erro and d.valor is not None))
        if velhas:
            t.append(f"\n⚠ {YAHOO} não respondeu para {', '.join(velhas)}. Usei o último preço recebido.", AVISO)
        for codigo, curto, dia, fator in self.app.desdobramentos():
            t.append(f"\n⚠ {curto} teve desdobramento ou grupamento em {data_br(dia)} (cada ação virou {quantidade(fator)}), depois da compra. "
                     "Confira se a quantidade e o preço já estão ajustados.", AVISO)
        t.append("\nNão entram dividendos (tecle p para ver), taxas nem impostos.", FRACO)
        caixa.update(t)
        datas = [d.quando for p in posicoes if p.ativo.codigo in com_saldo and (d := cotacoes.get(p.ativo.codigo)) and d.quando]
        # a mais antiga: o total é tão atual quanto o seu preço mais velho
        caixa.border_subtitle = f"{YAHOO} · preços a partir de {quando(min(datas), ano=True)}" if datas else YAHOO

    def desenhar_evolucao(self) -> None:
        app, quadro = self.app, self.query_one(Evolucao)
        pontos, fora = fontes.evolucao(app.carteira, {p.ativo.codigo: app.serie(p.ativo.codigo) for p in app.carteira}, app.serie_dolar())
        falhas = list(dict.fromkeys(d.fonte for c, d in app.historicos.items()
                                    if d.erro and (c == "ptax" or c in {p.ativo.codigo for p in app.carteira})))
        com_data = [p for p in app.carteira if p.data]
        if not app.carteira:
            aviso = "O gráfico aparece quando você adicionar uma compra com data."
        elif not com_data:
            aviso = "Falta a data das compras. Escolha uma linha e tecle e para preencher."
        elif app.buscando_historico and not pontos:
            aviso = "Buscando o histórico desde a primeira compra…"
        elif len(pontos) == 1:
            aviso = "A primeira compra é de hoje. O gráfico começa no próximo pregão."
        else:
            aviso = "Não consegui montar o gráfico com os dados que chegaram."
        quadro.mostrar(pontos, aviso)
        if app.buscando_historico:
            legenda, cor = "buscando histórico…", FRACO
        elif falhas or fora:
            partes = [f"{' e '.join(falhas)}: sem resposta" + (f", dados até {data_br(pontos[-1][0])}" if pontos else "")] if falhas else []
            if fora:
                partes.append("fora do gráfico: " + ", ".join(f"{c} ({m})" for c, m in dict.fromkeys(fora)))
            legenda, cor = "⚠ " + " · ".join(partes), AVISO
        else:
            dolar = f" e {PTAX}" if any(p.ativo.unidade == "US$" for p in app.carteira) else ""
            legenda, cor = (f"{YAHOO}{dolar} · até {data_br(pontos[-1][0])}" if pontos else ""), FRACO
        quadro.border_subtitle = legenda
        quadro.styles.border_subtitle_color = cor


# ------------------------------------------------------------------ dividendos

MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()


def nome_periodo(chave: str) -> str:
    return f"{MESES[int(chave[5:]) - 1]}/{chave[:4]}" if "-" in chave else chave


class Importar(ModalScreen):
    """Pede um relatório em Excel da Área do Investidor: proventos recebidos ou negociação."""

    ajuda = Text("Enter importa · Esc cancela. O arquivo só é lido, e os dados ficam neste computador.", FRACO)
    BINDINGS = [("escape", "dismiss", "Cancelar")]
    CSS = """
    Importar { align: center middle; background: #0b0d10 70%; }
    #caixa { width: 84; height: auto; border: round #ffb000; border-title-color: #ffb000; background: #14181d; padding: 1 2; }
    #caixa Input { border: none; height: 1; margin: 1 0; padding: 0 1; background: #263445; }
    #aviso { height: auto; }
    """

    def __init__(self, *relatorios: str) -> None:
        super().__init__()
        self.relatorios = relatorios

    def compose(self) -> ComposeResult:
        with Vertical(id="caixa"):
            yield Static(Text("1. Entre na Área do Investidor: https://www.investidor.b3.com.br\n"
                              f"2. Abra o relatório de {self.relatorios[0]} (o de {self.relatorios[1]} também serve) e escolha o período.\n"
                              "3. Baixe em Excel e cole abaixo o caminho do arquivo.", FRACO))
            nome = "negociacao" if self.relatorios[0] == "negociação" else "proventos"
            yield Input(self.app.ultimo_arquivo or planilha.sugestao(nome[:8], "movimentacao", "b3"), placeholder=rf"C:\Users\voce\Downloads\{nome}.xlsx")
            yield Static(self.ajuda, id="aviso")

    def on_mount(self) -> None:
        self.query_one("#caixa").border_title = f"Importar da B3 · {self.relatorios[0]}"

    def on_input_submitted(self, evento: Input.Submitted) -> None:
        if not evento.value.strip():
            return
        try:
            ler = negociacao.ler if self.relatorios[0] == "negociação" else proventos.ler_extrato
            lido = ler(evento.value)
        except planilha.ArquivoRecusado as erro:
            self.query_one("#caixa").styles.border = ("round", BAIXA)
            self.query_one("#aviso", Static).update(Text.assemble((" NÃO IMPORTEI ", f"bold #000000 on {BAIXA}"), "\n", (str(erro), f"bold {BAIXA}")))
            self.app.bell()
        else:
            self.app.ultimo_arquivo = evento.value if "movimentacao" in planilha.simples(getattr(lido, "relatorio", "")) else ""
            self.dismiss(lido)

    def on_input_changed(self) -> None:
        self.query_one("#caixa").styles.border = ("round", DESTAQUE)
        self.query_one("#aviso", Static).update(self.ajuda)


class Conferir(ModalScreen):
    """O que o relatório de negociação faria com a carteira. Só grava com a tecla g."""

    BINDINGS = [
        ("escape", "dismiss", "Cancelar"),
        ("t", "trocar", "Manter a minha / usar a da B3"),
        ("g", "gravar", "Gravar na carteira"),
    ]
    CSS = """
    Conferir { background: #0b0d10; layout: vertical; }
    Conferir DataTable { height: 1fr; max-height: 100%; scrollbar-size: 1 1; }
    #notas { height: auto; max-height: 50%; border: round #2c323b; border-title-color: #ffb000; border-subtitle-color: #8a8f98; padding: 0 1; }
    """

    def __init__(self, lido: negociacao.Lido) -> None:
        super().__init__()
        self.lido, self.propostas, self.feitas, self.pronto = lido, [], 0, False

    def compose(self) -> ComposeResult:
        yield DataTable(cursor_type="row")
        yield Static(id="notas")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(DataTable).border_title = "Conferir antes de gravar"
        self.query_one(DataTable).focus()
        self.query_one("#notas").border_title = "Importação da B3"
        self.desenhar()
        self.consultar(list(self.app.carteira))

    @work(thread=True, exclusive=True)
    def consultar(self, carteira: list[Posicao]) -> None:
        por_codigo: dict[str, list] = {}
        for n in self.lido.negocios:
            por_codigo.setdefault(n.codigo, []).append(n)

        def um(par):
            proposta = negociacao.propor(par[0], par[1], self.lido, carteira)
            self.app.call_from_thread(self.andou)
            return proposta

        with ThreadPoolExecutor(4) as fila:
            propostas = list(fila.map(um, por_codigo.items()))
        self.app.call_from_thread(self.chegou, propostas)

    def andou(self) -> None:
        self.feitas += 1
        if self.is_attached:
            self.desenhar_notas()

    def chegou(self, propostas: list) -> None:
        self.propostas, self.pronto = propostas, True
        if self.is_attached:
            self.desenhar()

    def action_trocar(self) -> None:
        linha = self.query_one(DataTable).cursor_row
        if 0 <= linha < len(self.propostas) and self.propostas[linha].conflito and not self.propostas[linha].recusa:
            self.propostas[linha].usar_b3 = not self.propostas[linha].usar_b3
            self.desenhar()
        else:
            self.notify("Só dá para trocar nos ativos que você já tinha cadastrado de outro jeito.")

    def action_gravar(self) -> None:
        if not self.pronto:
            self.notify("Espere terminar a consulta.")
        elif not any(p.novas and p.usar_b3 and not p.recusa for p in self.propostas):
            self.notify("Não há nada novo para gravar.")
        else:
            self.dismiss(self.propostas)

    def desenhar(self) -> None:
        tabela = self.query_one(DataTable)
        linha = tabela.cursor_row
        tabela.clear(columns=True)
        for titulo in ("Código", "Compras", "Vendas", "Saldo", "Preço médio", "O que acontece"):
            tabela.add_column(Text(titulo, justify="left" if titulo in ("Código", "O que acontece") else "right"))
        for p in self.propostas:
            movs = p.final if not p.recusa else []
            a = fontes.apurar(movs)
            if p.recusa:
                nota, cor = f"⚠ fora: {p.recusa}", AVISO
            elif p.conflito and not p.usar_b3:
                nota, cor = "⚠ difere do que você cadastrou: mantém o seu (t troca)", AVISO
            elif p.conflito:
                nota, cor = "usa a B3 no lugar do que você cadastrou (t desfaz)", AZUL
            elif not p.novas:
                nota, cor = "já está na carteira", FRACO
            else:
                nota, cor = f"{p.novas} {'lançamento novo' if p.novas == 1 else 'lançamentos novos'}", ALTA
            numeros = [str(sum(m.tipo == t for m in movs)) for t in ("compra", "venda")]
            numeros += [quantidade(a.quantidade), dinheiro(a.medio, p.ativo.unidade) if a.quantidade else "—"] if movs else ["—", "—"]
            tabela.add_row(Text(p.codigo, f"bold {DESTAQUE}"), *[Text(n if movs else "—", justify="right") for n in numeros], Text(nota, cor))
        tabela.move_cursor(row=max(linha, 0))
        self.desenhar_notas()

    def desenhar_notas(self) -> None:
        caixa, t = self.query_one("#notas", Static), Text()
        inicio, fim = self.lido.periodo
        if not self.pronto:
            total = len({n.codigo for n in self.lido.negocios})
            t.append(f"Consultando o {YAHOO}: {self.feitas} de {total} ativos…", FRACO)
        else:
            t.append("Compare o saldo com a sua posição no site da B3 antes de gravar.", "bold")
            t.append("\nQuantidade e preço já estão ajustados pelos desdobramentos que o Yahoo informa.", FRACO)
            if any(p.recusa.startswith("falta a compra") for p in self.propostas):
                t.append("\n⚠ Faltou compra: o histórico da B3 começa em 01/11/2019 e pode não trazer IPO nem transferência. "
                         "Cadastre essa compra com a tecla a e importe de novo.", AVISO)
            if self.lido.relatorio == "movimentação":
                t.append("\nEste relatório traz a data da liquidação, dois dias úteis depois do negócio. O de negociação traz a data exata.", FRACO)
            if self.lido.avisos:
                t.append(f"\n⚠ Houve subscrição em {', '.join(dict.fromkeys(self.lido.avisos))}. Essa compra não vem no relatório: confira o saldo.", AVISO)
            if self.lido.outros:
                t.append(f"\n⚠ Não entram opções, termo, renda fixa e Tesouro: {', '.join(self.lido.outros[:8])}{'…' if len(self.lido.outros) > 8 else ''}", AVISO)
            if self.lido.ruins:
                t.append(f"\n⚠ {self.lido.ruins} linhas ficaram de fora, sem data, quantidade ou preço legível.", AVISO)
        caixa.border_subtitle = f"B3, {self.lido.relatorio.capitalize()} · de {data_br(inicio)} a {data_br(fim)}"
        caixa.update(t)


class Dividendos(ModalScreen):
    """Evolução por mês (padrão) ou por ano, com o detalhe do período escolhido."""

    BINDINGS = [
        ("escape", "dismiss", "Voltar"),
        ("m", "alternar", "Mês / ano"),
        ("i", "importar", "Importar extrato da B3"),
        ("f", "fonte", "Extrato / estimativa"),
        ("r", "atualizar", "Atualizar"),
        ("q", "app.quit", "Sair"),
    ]
    CSS = """
    Dividendos { background: #0b0d10; layout: vertical; }
    #meio { height: 1fr; }
    Dividendos DataTable { width: 1fr; height: 100%; max-height: 100%; scrollbar-size: 0 1; }
    #detalhe { width: 50; border: round #2c323b; border-title-color: #ffb000; padding: 0 1; scrollbar-size-vertical: 1; }
    #detalhe Static { height: auto; }
    #resumo { height: auto; border: round #2c323b; border-title-color: #ffb000; border-subtitle-color: #8a8f98; padding: 0 1; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.anual = False
        self.periodos: list[proventos.Periodo] = []
        self.extrato, self.aviso = proventos.carregar()
        self.da_b3 = bool(self.extrato.proventos)

    def compose(self) -> ComposeResult:
        with Horizontal(id="meio"):
            yield DataTable(cursor_type="row")
            with VerticalScroll(id="detalhe", can_focus=False):
                yield Static(id="itens")
        yield Static(id="resumo")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(DataTable).focus()
        if self.aviso:
            self.notify(self.aviso, severity="warning", timeout=15)
        self.app.buscar_historico()
        self.call_after_refresh(self.desenhar, True)

    def on_resize(self) -> None:
        self.call_after_refresh(self.desenhar)

    # --- ações

    def action_atualizar(self) -> None:
        self.app.action_atualizar()
        self.app.buscar_historico(tudo=True)

    def action_alternar(self) -> None:
        self.anual = not self.anual
        self.desenhar(True)

    def action_fonte(self) -> None:
        if not self.extrato.proventos:
            self.notify("Ainda não há extrato da B3. Tecle i para importar.")
            return
        self.da_b3 = not self.da_b3
        self.desenhar(True)

    def action_importar(self) -> None:
        self.app.push_screen(Importar("proventos recebidos", "movimentação"), self.importou)

    def importou(self, lido) -> None:
        if not lido:
            return
        novos, ruins = lido
        self.extrato, quantos = proventos.importar(self.extrato, novos)
        self.da_b3 = True
        if not proventos.guardar(self.extrato):
            self.notify("Não consegui gravar o extrato. Ele vale só até fechar.", severity="error", timeout=15)
        self.notify(f"{quantos} proventos novos, de {len(novos)} no arquivo.")
        if ruins:
            self.notify(f"{ruins} linhas ficaram de fora, sem data ou valor legível.", severity="warning", timeout=15)
        self.desenhar(True)

    def on_data_table_row_highlighted(self) -> None:
        self.desenhar_detalhe()

    # --- desenho

    def desenhar(self, no_fim: bool = False) -> None:
        app, tabela = self.app, self.query_one(DataTable)
        fora, velhos = [], []
        if self.da_b3:
            lista, cobre = self.extrato.proventos, self.extrato.periodos
        else:
            por_acao, velhos = app.dividendos_por_acao()
            lista, fora = proventos.estimar(app.carteira, por_acao, app.serie_dolar())
            excluidos = {c for c, _ in fora}
            datas = [p.data for p in app.carteira if p.data and p.ativo.curto not in excluidos]
            cobre = [[min(datas), fontes.hoje().isoformat()]] if datas else []
        self.periodos = proventos.agrupar(lista, cobre, self.anual)
        linha = len(self.periodos) - 1 if no_fim else min(tabela.cursor_row, len(self.periodos) - 1)
        maior = max((p.valor for p in self.periodos), default=0)
        espaco = max(tabela.size.width - 38, 8)
        tabela.clear(columns=True)
        tabela.add_column("Ano" if self.anual else "Mês", width=8)
        tabela.add_column(Text("R$", justify="right"), width=14)
        tabela.add_column("", width=espaco)
        tabela.add_column("", width=5)
        for p in self.periodos:
            tem = p.meses or p.itens
            barra = "█" * max(round(p.valor / maior * espaco), 1) if p.valor and maior else ""
            tabela.add_row(Text(nome_periodo(p.chave), f"bold {DESTAQUE}"),
                           Text(num(p.valor), "bold" if p.valor else FRACO, justify="right") if tem else Text("—", FRACO, justify="right"),
                           Text(barra, ALTA) if tem else Text("sem dado", FRACO),
                           Text(f"{p.meses} m" if tem and p.meses < p.total_meses else "", FRACO), key=p.chave)
        tabela.move_cursor(row=max(linha, 0))
        titulo = "por ano" if self.anual else "últimos 12 meses"
        tabela.border_title = f"Dividendos recebidos · {titulo}" if self.da_b3 else f"ESTIMATIVA de dividendos pela data ex · {titulo}"
        self.desenhar_detalhe()
        self.desenhar_resumo(fora, velhos)

    def desenhar_detalhe(self) -> None:
        linha, caixa = self.query_one(DataTable).cursor_row, self.query_one("#detalhe")
        if not 0 <= linha < len(self.periodos):
            return
        p, t = self.periodos[linha], Text()
        caixa.border_title = f"{nome_periodo(p.chave)} · {'por ativo' if self.anual else 'pagamentos' if self.da_b3 else 'data ex'}"
        if self.anual:
            somas: dict[str, float] = {}
            for i in p.itens:
                somas[i.codigo] = somas.get(i.codigo, 0) + i.valor
            for codigo, valor in sorted(somas.items(), key=lambda s: -s[1]):
                t.append(f"{codigo[:18]:<18}", DESTAQUE).append(f"{num(valor):>14}", "bold").append(f"{num(valor / p.valor * 100, 1):>7}%\n", FRACO)
        else:
            for i in p.itens:
                t.append(f"{data_br(i.data)[:5]}  ", FRACO).append(f"{i.codigo[:9]:<9} ", DESTAQUE)
                t.append(f"{i.tipo[:13]:<13} ").append(f"{num(i.valor):>12}\n", "bold")
        if not p.itens:
            t.append("Nenhum provento neste período." if p.meses else "A fonte não cobre este período.", FRACO)
        t.rstrip()
        self.query_one("#itens", Static).update(t)

    def desenhar_resumo(self, fora: list, velhos: list) -> None:
        app, caixa, t = self.app, self.query_one("#resumo", Static), Text()
        itens = [i for p in self.periodos for i in p.itens]
        meses = sum(p.meses for p in self.periodos)
        total = sum(i.valor for i in itens)
        caixa.border_title = "Resumo do período"
        t.append("Total  ", FRACO).append(f"R$ {num(total)}", "bold")
        if meses:
            t.append("     Média por mês  ", FRACO).append(f"R$ {num(total / meses)}", "bold")
            t.append(f" ({meses} {'mês' if meses == 1 else 'meses'} com dado)", FRACO)
        if self.da_b3:
            tipos: dict[str, float] = {}
            for i in itens:
                tipos[i.tipo] = tipos.get(i.tipo, 0) + i.valor
            if tipos:
                t.append("\n" + "     ".join(f"{k} R$ {num(v)}" for k, v in sorted(tipos.items(), key=lambda s: -s[1])))
            ultimo = max(fim for _, fim in self.extrato.periodos)
            t.append(f"\nValor líquido, na data do pagamento. O extrato vai até {data_br(ultimo)}; para atualizar, baixe outro e tecle i.", FRACO)
            caixa.border_subtitle = f"B3, Área do Investidor · importado em {quando(self.extrato.quando, ano=True)}"
        else:
            t.append("\nNão é o que caiu na conta: o Yahoo informa a data ex, não a do pagamento, e o valor bruto, sem separar JCP.", AVISO)
            t.append("\nPara ver igual ao site da B3, tecle i e importe o relatório de proventos recebidos ou de movimentação.", FRACO)
            if fora:
                t.append("\n⚠ Fora da estimativa: " + ", ".join(f"{c} ({m})" for c, m in fora), AVISO)
            if velhos:
                t.append(f"\n⚠ {YAHOO} não respondeu para {', '.join(velhos)}. Usei o último dado recebido.", AVISO)
            if not app.carteira:
                t.append("\nSua carteira está vazia. Volte com Esc e tecle a para registrar uma compra.", FRACO)
            dolar = f" e {PTAX}" if any(p.ativo.unidade == "US$" for p in app.carteira) else ""
            caixa.border_subtitle = "buscando histórico…" if app.buscando_historico else f"{YAHOO}{dolar} · até {data_br(fontes.hoje().isoformat())}"
        caixa.update(t)


# ------------------------------------------------------------------------ tela


class Terminal(App):
    TITLE = "Terminal Brasil"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        ("a", "adicionar", "Adicionar ativo"),
        ("d", "remover", "Remover o escolhido"),
        ("c", "carteira", "Minha carteira"),
        ("n", "noticias", "Notícias"),
        ("r", "atualizar", "Atualizar agora"),
        ("q", "quit", "Sair"),
    ]
    HORIZONTAL_BREAKPOINTS = [(0, "-estreita"), (108, "-larga")]
    CSS = """
    Screen { background: #0b0d10; color: #e6e6e6; layout: vertical; }
    #faixa { height: 5; }
    #faixa Static { width: 1fr; height: 5; border: round #2c323b; border-title-color: #ffb000; padding: 0 1; }
    #corpo { height: 1fr; }
    #esquerda { width: 1fr; }
    DataTable, Grafico, #brasil { border: round #2c323b; border-title-color: #ffb000; border-subtitle-color: #8a8f98; background: #0b0d10; }
    DataTable { height: auto; max-height: 55%; scrollbar-size: 0 1; }
    DataTable:focus { background-tint: transparent; }
    DataTable > .datatable--header { background: #0b0d10; color: #8a8f98; text-style: none; }
    DataTable > .datatable--cursor { background: #263445; color: #ffffff; text-style: bold; }
    Grafico { height: 1fr; min-height: 10; padding: 0 1; }
    #brasil { width: 44; padding: 0 1; scrollbar-size-vertical: 1; }
    #brasil Static { height: auto; }
    #estado { height: 1; padding: 0 1; }
    Footer { background: #14181d; }
    .-estreita #corpo { layout: vertical; overflow-y: auto; }
    .-estreita #esquerda { width: 100%; height: 26; }
    .-estreita #brasil { width: 100%; height: 26; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.acoes = fontes.carregar_ativos()
        self.carteira, self.aviso_carteira = fontes.carregar_carteira()
        # Abre já com o último dado guardado, marcado como tal, até a fonte responder.
        self.cotacoes = {a.codigo: fontes.guardado(f"yahoo:{a.codigo}", YAHOO) for a in self.a_buscar()}
        self.sgs = {c: fontes.guardado(f"sgs:{c}", SGS) for c in SERIES}
        self.ptax = fontes.guardado("ptax", PTAX)
        self.focus_bc = fontes.guardado(f"focus:{fontes.hoje().year + 1}", FOCUS)
        self.historicos: dict[str, Dado] = {}  # código ou "ptax" -> série longa, só da carteira
        self.desde: dict[str, tuple] = {}  # código -> (primeira compra, dia em que buscou)
        self.buscando_historico = False
        self.ultimo_arquivo = ""  # a movimentação serve à carteira e aos dividendos
        self.pendentes: set[str] = set()
        self.chegou: dict[str, datetime] = {}  # fonte -> última resposta boa nesta sessão
        self.escolhida = self.acoes[0]

    def compose(self) -> ComposeResult:
        with Horizontal(id="faixa"):
            for i, _ in enumerate(INDICES):
                yield Static(id=f"indice{i}")
        with Horizontal(id="corpo"):
            with Vertical(id="esquerda"):
                yield DataTable(cursor_type="row", zebra_stripes=False)
                yield Grafico()
            with VerticalScroll(id="brasil", can_focus=False):
                yield Static(id="painel")
        yield Static(id="estado")
        yield Footer()

    def on_mount(self) -> None:
        tabela = self.query_one(DataTable)
        for chave, titulo, largura in (
            ("acao", "Código", 6), ("nome", "Nome", 15), ("preco", "Preço", 10),
            ("var", "Var. dia", 9), ("mini", f"{PREGOES_MINI} pregões", PREGOES_MINI), ("data", "Dado de", 11),
        ):
            tabela.add_column(Text(titulo, justify="right") if chave == "preco" else titulo, key=chave, width=largura)
        for a in self.acoes:
            tabela.add_row(*[""] * 6, key=a.codigo)
        tabela.border_title = "Ativos"
        self.query_one("#brasil").border_title = "Brasil"
        tabela.focus()
        self.buscar_yahoo()
        self.buscar_bcb()
        if self.aviso_carteira:
            self.notify(self.aviso_carteira, severity="warning", timeout=30)
        self.set_interval(60, self.buscar_yahoo)
        self.set_interval(60, self.repetir_falhas)
        self.set_interval(30 * 60, self.buscar_bcb)

    # --- lista de ativos

    def a_buscar(self) -> list[Ativo]:
        """Tudo que precisa de cotação, sem repetir: índices, lista e carteira."""
        todos = INDICES + self.acoes + [p.ativo for p in self.carteira]
        return list({a.codigo: a for a in todos}.values())

    def serie(self, codigo: str) -> list:
        return fontes.juntar(self.historicos.get(codigo), self.cotacoes.get(codigo))

    def desdobramentos(self) -> list[tuple]:
        """(código, nome curto, dia, fator) dos que vieram depois de alguma compra."""
        achados = {}
        for p in self.carteira:
            if p.tipo == "venda":
                continue
            for dado in (self.historicos.get(p.ativo.codigo), self.cotacoes.get(p.ativo.codigo)):
                for dia, fator in (dado.extra.get("desdobramentos") or []) if dado else []:
                    antes = [m for m in self.carteira if m.ativo.codigo == p.ativo.codigo and (m.data or "") < dia]
                    if p.data and max(p.data, p.ajustado_ate) < dia and fontes.apurar(antes).quantidade:
                        achados[p.ativo.codigo, dia] = (p.ativo.codigo, p.ativo.curto, dia, fator)
        return list(achados.values())

    def serie_dolar(self) -> list:
        return fontes.juntar(self.historicos.get("ptax"), self.ptax)

    def dividendos_por_acao(self) -> tuple[dict[str, list | None], list[str]]:
        """O que o Yahoo informou de cada ativo da carteira, e quem ficou desatualizado."""
        achados, velhos = {}, []
        for codigo, movs in fontes.por_ativo(self.carteira).items():
            longa, curta = self.historicos.get(codigo), self.cotacoes.get(codigo)
            datas = [p.data for p in movs if p.data]
            # sem a série longa, a curta só serve se já cobrir a primeira compra
            if longa is None and not (curta and curta.pontos and datas and curta.pontos[0][0] <= min(datas)):
                achados[codigo] = None
                continue
            partes = [d.extra["dividendos"] for d in (longa, curta) if d and d.extra.get("dividendos") is not None]
            if longa is not None and longa.extra.get("dividendos") is None:
                partes = []
            achados[codigo] = sorted({dia: [dia, v] for parte in partes for dia, v in parte}.values()) if partes else None
            if partes and any(d and d.erro for d in (longa, curta)):
                velhos.append(movs[0].ativo.curto)
        return achados, velhos

    def buscar_historico(self, tudo: bool = False) -> None:
        """Busca só o que falta: compra mais antiga que a série, dia virado ou falha."""
        if self.buscando_historico:
            return
        precisa: dict[str, str] = {}
        for p in self.carteira:
            if p.data:
                for chave in (p.ativo.codigo, *(["ptax"] if p.ativo.unidade == "US$" else [])):
                    precisa[chave] = min(precisa.get(chave, p.data), p.data)
        hoje, falta = fontes.hoje().isoformat(), {}
        for chave, desde in precisa.items():
            curta = self.ptax if chave == "ptax" else self.cotacoes.get(chave)
            if curta and curta.pontos and curta.pontos[0][0] <= desde:
                self.historicos.pop(chave, None)  # a série da tela principal já cobre
                self.desde.pop(chave, None)
                continue
            antes = self.desde.get(chave)
            if tudo or not antes or antes[0] > desde or antes[1] != hoje or self.historicos[chave].erro:
                falta[chave] = desde
        if falta:
            self.buscando_historico = True
            self._historico(falta, hoje)

    @work(thread=True, group="historico")
    def _historico(self, falta: dict[str, str], hoje: str) -> None:
        def um(par):
            chave, desde = par
            return chave, desde, fontes.historico_ptax(desde) if chave == "ptax" else fontes.historico(chave, desde)

        with ThreadPoolExecutor(4) as fila:
            novos = list(fila.map(um, falta.items()))
        self.call_from_thread(self.chegou_historico, novos, hoje)

    def chegou_historico(self, novos: list, hoje: str) -> None:
        self.buscando_historico = False
        for chave, desde, dado in novos:
            self.historicos[chave], self.desde[chave] = dado, (desde, hoje)
        self.redesenhar_carteira()
        if any(not d.erro for _, _, d in novos):
            self.buscar_historico()  # uma compra pode ter entrado durante a busca

    def redesenhar_carteira(self) -> None:
        for tela in self.screen_stack:
            if isinstance(tela, (Carteira, Dividendos)):
                tela.desenhar()

    def action_carteira(self) -> None:
        self.push_screen(Carteira())

    def guardar_carteira(self) -> None:
        if not fontes.guardar_carteira(self.carteira):
            self.notify("Não consegui gravar a carteira. A mudança vale só até fechar.", severity="error", timeout=15)

    def action_noticias(self) -> None:
        self.push_screen(Noticias(list(self.acoes), fontes.ativos_em_carteira(self.carteira)))

    def action_adicionar(self) -> None:
        self.push_screen(Adicionar(), self.adicionar)

    def adicionar(self, resultado) -> None:
        if not resultado:
            return
        ativo, dado = resultado
        tabela = self.query_one(DataTable)
        self.cotacoes[ativo.codigo] = dado
        if ativo.codigo in [a.codigo for a in self.acoes]:
            self.notify(f"{ativo.curto} já está na lista.")
        else:
            self.acoes.append(ativo)
            tabela.add_row(*[""] * 6, key=ativo.codigo)
            self.guardar_lista()
        self.escolhida = next(a for a in self.acoes if a.codigo == ativo.codigo)
        self.desenhar()
        # só depois do layout a tabela sabe rolar até a linha nova
        self.call_after_refresh(tabela.move_cursor, row=tabela.get_row_index(ativo.codigo))

    def action_remover(self) -> None:
        if len(self.acoes) == 1:
            self.notify("A lista precisa de pelo menos um ativo.", severity="warning")
            return
        saiu, tabela = self.escolhida, self.query_one(DataTable)
        onde = self.acoes.index(saiu)
        self.acoes.remove(saiu)
        self.escolhida = self.acoes[min(onde, len(self.acoes) - 1)]
        tabela.remove_row(saiu.codigo)
        tabela.move_cursor(row=self.acoes.index(self.escolhida))
        self.guardar_lista()
        self.desenhar()
        self.notify(f"{saiu.curto} saiu da lista. Para trazer de volta, tecle a.")

    def guardar_lista(self) -> None:
        if not fontes.guardar_ativos(self.acoes):
            self.notify("Não consegui gravar a lista. A mudança vale só até fechar.", severity="warning")

    # --- busca, fora da linha da tela

    def action_atualizar(self) -> None:
        self.buscar_yahoo()
        self.buscar_bcb()

    def buscar_yahoo(self) -> None:
        if YAHOO not in self.pendentes:
            self.pendentes.add(YAHOO)
            self.desenhar()
            self._yahoo()

    @work(thread=True, group="yahoo")
    def _yahoo(self) -> None:
        with ThreadPoolExecutor(4) as fila:
            ativos = self.a_buscar()
            for a, dado in zip(ativos, fila.map(lambda a: fontes.cotacao(a.codigo), ativos)):
                self.cotacoes[a.codigo] = dado
        self.call_from_thread(self.terminou, YAHOO)

    def repetir_falhas(self) -> None:
        falhas = [f for f in (SGS, PTAX, FOCUS) if any(d.erro for d in self.dados_de(f))]
        if falhas:
            self.buscar_bcb(falhas)

    def buscar_bcb(self, quais=(SGS, PTAX, FOCUS)) -> None:
        for fonte in quais:
            if fonte not in self.pendentes:
                self.pendentes.add(fonte)
                self._bcb(fonte)
        self.desenhar()

    @work(thread=True, group="bcb")
    def _bcb(self, fonte: str) -> None:
        if fonte == SGS:
            with ThreadPoolExecutor(4) as fila:
                novos = dict(zip(SERIES, fila.map(fontes.serie_sgs, SERIES)))
            self.sgs.update(novos)
        elif fonte == PTAX:
            self.ptax = fontes.dolar_ptax()
        else:
            self.focus_bc = fontes.focus()
        self.call_from_thread(self.terminou, fonte)

    def terminou(self, fonte: str) -> None:
        self.pendentes.discard(fonte)
        if any(not d.erro for d in self.dados_de(fonte)):
            self.chegou[fonte] = datetime.now(SP)
        self.desenhar()
        self.redesenhar_carteira()
        if fonte == YAHOO and any(isinstance(tela, Carteira) for tela in self.screen_stack):
            self.buscar_historico()

    def dados_de(self, fonte: str) -> list[Dado]:
        return {YAHOO: [self.cotacoes[a.codigo] for a in INDICES + self.acoes], SGS: list(self.sgs.values()),
                PTAX: [self.ptax], FOCUS: [self.focus_bc]}[fonte]

    # --- desenho

    def on_data_table_row_highlighted(self, evento: DataTable.RowHighlighted) -> None:
        self.escolhida = next((a for a in self.acoes if a.codigo == evento.row_key.value), self.escolhida)
        self.desenhar_grafico()

    def velho(self, fonte: str) -> bool:
        """A fonte ainda não respondeu nenhuma vez desde que a tela abriu."""
        return fonte in self.pendentes and fonte not in self.chegou

    def desenhar(self) -> None:
        self.desenhar_faixa()
        self.desenhar_lista()
        self.desenhar_grafico()
        self.desenhar_brasil()
        self.desenhar_estado()

    def desenhar_faixa(self) -> None:
        for i, a in enumerate(INDICES):
            d, caixa = self.cotacoes[a.codigo], self.query_one(f"#indice{i}", Static)
            caixa.border_title = a.nome
            texto = Text(no_wrap=True, overflow="ellipsis")
            texto.append(num(d.valor, 0 if (d.valor or 0) > 10_000 else 2), "bold")
            texto.append(" ").append_text(variacao(d))
            texto.append(f"\n{a.unidade}", FRACO)
            if d.erro:
                texto.append(f"\n⚠ Yahoo falhou · {quando(d.quando) if d.quando else 'sem dado'}", AVISO)
            elif self.velho(YAHOO):
                texto.append("\nYahoo: buscando…", FRACO)
            else:
                texto.append(f"\nYahoo {quando(d.quando)}", FRACO)
            caixa.update(texto)

    def desenhar_lista(self) -> None:
        tabela = self.query_one(DataTable)
        velho = self.velho(YAHOO)
        for a in self.acoes:
            d = self.cotacoes[a.codigo]
            if d.erro:
                data = Text(f"⚠ {quando(d.quando).split()[0]}" if d.quando else "⚠ sem dado", AVISO)
            else:
                data = Text(quando(d.quando) if d.quando else "buscando…", FRACO)
            for chave, celula in (
                ("acao", Text(a.curto, f"bold {DESTAQUE}", no_wrap=True, overflow="ellipsis")), ("nome", Text(a.nome.removesuffix(" ON").removesuffix(" PN").removesuffix(" Unibanco"), no_wrap=True, overflow="ellipsis")),
                ("preco", preco(a, d)), ("var", variacao(d)),
                ("mini", mini(d)), ("data", data),
            ):
                tabela.update_cell(a.codigo, chave, celula)
        falhas = [a.curto for a in self.acoes if self.cotacoes[a.codigo].erro]
        datas = [d.quando for a in self.acoes if (d := self.cotacoes[a.codigo]).quando]
        recente = quando(max(datas), ano=True) if datas else None
        if falhas:
            quem = "" if len(falhas) == len(self.acoes) else f" para {', '.join(falhas)}"
            legenda = f"⚠ {YAHOO} não respondeu{quem} · " + (f"último dado: {recente}" if recente else "nenhum dado anterior")
        elif velho:
            legenda = f"{YAHOO}: buscando…" + (f" · último: {recente}" if recente else "")
        else:
            legenda = f"{YAHOO} · {recente}"
        tabela.border_subtitle = legenda
        tabela.styles.border_subtitle_color = AVISO if falhas else FRACO

    def desenhar_grafico(self) -> None:
        a = self.escolhida
        self.query_one(Grafico).mostrar(a, self.cotacoes[a.codigo], self.velho(YAHOO))

    def desenhar_brasil(self) -> None:
        t = Text()

        def titulo(nome: str) -> None:
            t.append(("\n" if t.plain else "") + nome + "\n", f"bold {DESTAQUE}")

        def linha(rotulo: str, valor: str, nota: str = "") -> None:
            t.append(f"{rotulo:<17}").append(f"{valor:>10}", "bold").append(f" {nota}\n", FRACO)

        def serie(codigo: str, nota: str) -> None:
            linha(SERIES[codigo], num(self.sgs[codigo].valor) + ("%" if self.sgs[codigo].valor is not None else ""), nota)

        def pe(fonte: str, dados: list[Dado], data=lambda d: quando(d.quando, ano=True)) -> None:
            pior = next((d for d in dados if d.erro), dados[0])
            distintas = list(dict.fromkeys(data(d) for d in dados if d.quando))
            t.append_text(rodape(fonte, pior, self.velho(fonte), " e ".join(distintas) or None)).append("\n")

        titulo("Juros")
        serie("432", "ao ano")
        serie("1178", "ao ano")
        pe(SGS, [self.sgs["432"], self.sgs["1178"]])

        titulo("Inflação")
        serie("433", "")
        serie("13522", "")
        pe(SGS, [self.sgs["433"], self.sgs["13522"]],
           lambda d: datetime.fromisoformat(d.quando).strftime("ref. %m/%Y"))

        titulo("Dólar PTAX")
        linha("Venda", num(self.ptax.valor, 4), "R$")
        linha("Compra", num(self.ptax.extra.get("compra"), 4), "R$")
        pe(PTAX, [self.ptax])

        ano = fontes.hoje().year + 1
        titulo(f"Focus: mercado espera para {ano}")
        valores = self.focus_bc.extra.get("valores", {})
        for chave, rotulo, unidade, nota in (
            ("IPCA", "IPCA", "%", "no ano"), ("Selic", "Selic", "%", "fim do ano"),
            ("Câmbio", "Dólar", "", "R$ fim ano"), ("PIB Total", "PIB", "%", "no ano"),
        ):
            m = valores.get(chave, {}).get("mediana")
            linha(rotulo, num(m) + (unidade if m is not None else ""), nota)
        pe(FOCUS, [self.focus_bc], lambda d: "mediana de " + quando(d.quando, ano=True))
        t.rstrip()
        self.query_one("#painel", Static).update(t)

    def desenhar_estado(self) -> None:
        t = Text(no_wrap=True, overflow="ellipsis")
        for fonte in (YAHOO, SGS, PTAX, FOCUS):
            falhas = [d for d in self.dados_de(fonte) if d.erro]
            if falhas:
                t.append(f"⚠ {fonte}: {falhas[0].erro}   ", AVISO)
            elif fonte not in self.chegou:
                t.append(f"… {fonte} buscando   ", FRACO)
            else:
                t.append(f"● {fonte} ok {self.chegou[fonte]:%H:%M}   ", ALTA)
        self.query_one("#estado", Static).update(t)


if __name__ == "__main__":
    Terminal().run()
