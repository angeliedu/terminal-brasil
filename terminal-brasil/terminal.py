"""Terminal de mercado do Brasil. Rode `terminal` (Windows) ou `./terminal.sh`."""

from __future__ import annotations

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
from fontes import ACOES, FOCUS, INDICES, PTAX, SERIES, SGS, SP, YAHOO, Ativo, Dado

ALTA, BAIXA, AVISO, FRACO, DESTAQUE = "#3ddc84", "#ff6b6b", "#ffb000", "#8a8f98", "#ffb000"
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


def cor_de(dado: Dado) -> str:
    v = dado.variacao or 0
    return ALTA if v > 0 else BAIXA if v < 0 else FRACO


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


def linha_braille(valores: list[float], largura: int, altura: int) -> list[str]:
    """Desenha a série com pontos braille (2x4 por caractere)."""
    pl, pa = largura * 2, altura * 4
    menor, maior = min(valores), max(valores)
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
        ("f", "filtrar", "Só dos meus ativos / todas"),
        ("r", "atualizar", "Atualizar agora"),
        ("q", "app.quit", "Sair"),
    ]
    CSS = """
    Noticias { background: #0b0d10; layout: vertical; }
    Noticias DataTable { height: 1fr; max-height: 100%; }
    #resumo { height: 8; border: round #2c323b; border-title-color: #ffb000; border-subtitle-color: #8a8f98; padding: 0 1; }
    #jornais { height: 1; padding: 0 1; }
    """

    def __init__(self, ativos: list[Ativo]) -> None:
        super().__init__()
        self.ativos = ativos
        self.dados = {j: fontes.guardado(f"noticias:{j}", j) for j in fontes.JORNAIS}
        self.pendentes: set[str] = set()
        self.chegou: set[str] = set()
        self.so_meus = False
        self.itens: dict[str, dict] = {}  # link -> manchete na tela

    def compose(self) -> ComposeResult:
        yield DataTable(cursor_type="row")
        yield Static(id="resumo")
        yield Static(id="jornais")
        yield Footer()

    def on_mount(self) -> None:
        tabela = self.query_one(DataTable)
        for chave, titulo, largura in (("hora", "Hora", 11), ("jornal", "Fonte", 11), ("ativo", "Ativo", 6)):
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

    def action_filtrar(self) -> None:
        self.so_meus = not self.so_meus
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
        todas = []
        for jornal, dado in self.dados.items():
            for item in dado.extra.get("itens", []):
                item = {**item, "jornal": jornal, "ativos": fontes.citados(item["titulo"], self.ativos)}
                if item["ativos"] or not self.so_meus:
                    todas.append(item)
        todas.sort(key=lambda i: i["hora"], reverse=True)
        self.itens = {i["link"]: i for i in todas}
        tabela.clear()
        cabe = max(self.size.width - 45, 20)  # o que sobra depois de hora, fonte e ativo
        for link, i in self.itens.items():
            titulo = i["titulo"] if len(i["titulo"]) <= cabe else i["titulo"][: cabe - 1].rstrip() + "…"
            marca = i["ativos"][0] + ("+" if len(i["ativos"]) > 1 else "") if i["ativos"] else ""
            tabela.add_row(Text(quando(i["hora"]), FRACO), Text(i["jornal"]), Text(marca, f"bold {DESTAQUE}"),
                           Text(titulo, no_wrap=True), key=link)
        if antes and antes["link"] in self.itens:
            tabela.move_cursor(row=tabela.get_row_index(antes["link"]))
        tabela.border_title = "Notícias dos meus ativos" if self.so_meus else "Notícias do mercado"
        self.desenhar_resumo()

        estado = Text(no_wrap=True, overflow="ellipsis")
        for jornal, dado in self.dados.items():
            ultima = quando(dado.quando)
            if dado.erro:
                estado.append(f"⚠ {jornal} falhou ({dado.erro}) · " + (f"última: {ultima}" if dado.quando else "sem notícia anterior") + "   ", AVISO)
            elif jornal not in self.chegou:
                estado.append(f"… {jornal} buscando   ", FRACO)
            else:
                estado.append(f"● {jornal} · última: {ultima}   ", ALTA)
        self.query_one("#jornais", Static).update(estado)

    def desenhar_resumo(self) -> None:
        caixa, noticia = self.query_one("#resumo", Static), self.escolhida()
        if not noticia:
            if self.pendentes - self.chegou:
                aviso = "buscando…"
            elif self.so_meus and any(d.extra.get("itens") for d in self.dados.values()):
                aviso = "Nenhuma manchete recente cita os ativos da sua lista. Tecle f para ver todas."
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


# ------------------------------------------------------------------------ tela


class Terminal(App):
    TITLE = "Terminal Brasil"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        ("a", "adicionar", "Adicionar ativo"),
        ("d", "remover", "Remover o escolhido"),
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
        # Abre já com o último dado guardado, marcado como tal, até a fonte responder.
        self.cotacoes = {a.codigo: fontes.guardado(f"yahoo:{a.codigo}", YAHOO) for a in INDICES + self.acoes}
        self.sgs = {c: fontes.guardado(f"sgs:{c}", SGS) for c in SERIES}
        self.ptax = fontes.guardado("ptax", PTAX)
        self.focus_bc = fontes.guardado(f"focus:{fontes.hoje().year + 1}", FOCUS)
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
        self.set_interval(60, self.buscar_yahoo)
        self.set_interval(60, self.repetir_falhas)
        self.set_interval(30 * 60, self.buscar_bcb)

    # --- lista de ativos

    def action_noticias(self) -> None:
        self.push_screen(Noticias(list(self.acoes)))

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
            ativos = INDICES + self.acoes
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
