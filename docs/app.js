/* Radar ML — painel dos mais vendidos do Mercado Livre.
   Lê os arquivos de dados/ gerados por coletor/agregar.py. Sem dependências além do Chart.js. */
"use strict";
(function () {
  const RAIZ = document.body;
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const INICIAIS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
  const PERIODOS = [7, 30, 90];
  const inteiro = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
  const umaCasa = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
  const estado = { indice: null, cats: new Map(), cat: "", periodo: 30, cache: new Map(), graficos: [], pendentes: [] };
  const $ = (sel) => document.querySelector(sel);

  // ------------------------------------------------------------ utilidades

  function h(tag, props, ...filhos) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k === "style") for (const [p, val] of Object.entries(v)) e.style.setProperty(p, val);
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : String(v));
    }
    for (const f of filhos.flat(Infinity)) {
      if (f == null || f === false) continue;
      e.append(f instanceof Node ? f : document.createTextNode(String(f)));
    }
    return e;
  }
  const cor = (nome) => getComputedStyle(RAIZ).getPropertyValue(nome).trim();
  const dataCurta = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "");
  const dataLonga = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");
  const mesLongo = (ym) => `${MESES[+ym.slice(5, 7) - 1]}/${ym.slice(0, 4)}`;
  const n0 = (v) => inteiro.format(Math.round(v));
  const comSinal = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + inteiro.format(Math.abs(Math.round(v)));
  const semAcento = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const slug = (t) => semAcento(t).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

  function linkSeguro(u) {
    try {
      const x = new URL(u);
      const hostOk = /(^|\.)mercadolivre\.com\.br$/.test(x.hostname) || /(^|\.)mercadolibre\.com$/.test(x.hostname);
      return x.protocol === "https:" && hostOk ? x.href : null;
    } catch (_) {
      return null;
    }
  }
  const linkBusca = (t) => `https://lista.mercadolivre.com.br/${slug(t)}`;
  const linkTrends = (t) => `https://trends.google.com.br/trends/explore?date=today%205-y&geo=BR&q=${encodeURIComponent(t)}`;

  /* Termo curto para o Google Trends: as primeiras palavras do nome, sem medidas nem "kit". */
  function termo(nome) {
    const pular = new Set(["kit", "combo", "novo", "nova", "original", "promocao", "oferta", "c/", "com", "de", "da", "do", "para", "e", "o", "a", "em"]);
    const palavras = nome.toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, " ").split(/\s+/).filter(Boolean);
    const saida = [];
    for (const p of palavras) {
      if (/\d/.test(p)) {
        if (saida.length) break;
        continue;
      }
      if (!saida.length && pular.has(semAcento(p))) continue;
      saida.push(p);
      if (saida.length >= 3) break;
    }
    while (saida.length > 1 && pular.has(semAcento(saida[saida.length - 1]))) saida.pop();
    return saida.join(" ") || palavras.slice(0, 3).join(" ");
  }

  async function carregar(nome) {
    if (window.RADAR_DADOS) {
      if (nome in window.RADAR_DADOS) return window.RADAR_DADOS[nome];
      throw new Error(`arquivo ${nome} não encontrado`);
    }
    if (estado.cache.has(nome)) return estado.cache.get(nome);
    const r = await fetch(`dados/${nome}`, { cache: "no-cache" });
    if (!r.ok) throw new Error(`não consegui abrir ${nome} (HTTP ${r.status})`);
    const j = await r.json();
    estado.cache.set(nome, j);
    return j;
  }

  function cartao(titulo, nota, ...filhos) {
    return h("section", { class: "cartao" }, h("h2", { text: titulo }), nota ? h("p", { class: "nota", text: nota }) : null, filhos);
  }

  function alternador(tabela, rotulo = "Ver tabela") {
    const caixa = h("div", { class: "rolagem", hidden: true }, tabela);
    const botao = h("button", {
      class: "alternar", type: "button", "aria-expanded": "false",
      onclick: () => {
        caixa.hidden = !caixa.hidden;
        botao.setAttribute("aria-expanded", String(!caixa.hidden));
        botao.textContent = caixa.hidden ? rotulo : "Esconder tabela";
      },
    }, rotulo);
    return [botao, caixa];
  }

  function nomeDe(d, id) {
    return (d.itens[id] && d.itens[id].n) || `Produto ${id} (nome ainda não carregado)`;
  }

  // ------------------------------------------------------------ gráfico de posição

  const cruz = {
    id: "cruz",
    afterDatasetsDraw(g) {
      const ativos = g.getActiveElements();
      if (!ativos.length) return;
      const x = ativos[0].element.x;
      const { top, bottom } = g.chartArea;
      const ctx = g.ctx;
      ctx.save();
      ctx.strokeStyle = cor("--eixo");
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, bottom);
      ctx.stroke();
      ctx.restore();
    },
  };

  function curto(t, max = 34) {
    return t.length > max ? t.slice(0, max - 1).trimEnd() + "…" : t;
  }

  function graficoPosicao(canvas, datas, series, pequeno) {
    if (!window.Chart) return null;
    const pior = Math.max(1, ...series.flatMap((s) => s.p.filter((v) => v != null)));
    const fundo = Math.min(20, Math.max(10, Math.ceil(pior / 5) * 5));
    const marcas = [1, 5, 10, 15, 20].filter((v) => v <= fundo);
    const g = new window.Chart(canvas, {
      type: "line",
      data: {
        labels: datas.map(dataCurta),
        datasets: series.map((s) => ({
          label: s.nome,
          data: s.p.map((v) => (v == null ? null : v)),
          borderColor: cor(s.cor),
          backgroundColor: cor(s.cor),
          borderWidth: 2,
          borderJoinStyle: "round",
          borderCapStyle: "round",
          pointRadius: 0,
          pointHoverRadius: 5,
          pointHoverBorderWidth: 2,
          pointHoverBorderColor: cor("--superficie"),
          spanGaps: false,
          tension: 0,
        })),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "index", intersect: false },
        layout: { padding: { top: 6, right: 6 } },
        scales: {
          y: {
            reverse: true, min: 1, max: fundo,
            afterBuildTicks: (eixo) => { eixo.ticks = marcas.map((value) => ({ value })); },
            ticks: { color: cor("--texto-2"), font: { size: 11 }, callback: (v) => `${v}º` },
            grid: { color: cor("--grade"), lineWidth: 1 },
            border: { display: false },
          },
          x: {
            ticks: { color: cor("--texto-2"), font: { size: 11 }, maxRotation: 0, autoSkip: true, maxTicksLimit: pequeno ? 4 : 6 },
            grid: { display: false },
            border: { color: cor("--eixo") },
          },
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: cor("--superficie"),
            borderColor: cor("--eixo"),
            borderWidth: 1,
            titleColor: cor("--texto-2"),
            titleFont: { weight: "normal", size: 12 },
            bodyColor: cor("--texto"),
            bodyFont: { size: 13 },
            padding: 10,
            usePointStyle: true,
            boxWidth: 16,
            boxHeight: 2,
            filter: (it) => it.parsed.y != null,
            itemSort: (a, b) => a.parsed.y - b.parsed.y,
            callbacks: {
              title: (it) => (it.length ? `Dia ${it[0].label}` : ""),
              label: (ctx) => ` ${ctx.parsed.y}º  ${curto(ctx.dataset.label)}`,
              labelPointStyle: () => ({ pointStyle: "line", rotation: 0 }),
            },
          },
        },
      },
      plugins: [cruz],
    });
    estado.graficos.push(g);
    return g;
  }

  function tabelaPosicoes(datas, series) {
    const cab = h("tr", null, h("th", { scope: "col", text: "Dia" }), series.map((s) => h("th", { scope: "col", class: "num", text: s.nome })));
    const linhas = datas.map((d, k) => [d, k]).reverse().map(([d, k]) =>
      h("tr", null, h("th", { scope: "row", text: dataLonga(d) }),
        series.map((s) => h("td", { class: "num", text: s.p[k] == null ? "fora" : `${s.p[k]}º` }))));
    return h("table", { class: "tabela" }, h("caption", { class: "vazio", text: "Posição diária (fora = fora do top 20)" }), h("thead", null, cab), h("tbody", null, linhas));
  }

  // ------------------------------------------------------------ linhas de produto

  function botaoLinha({ ordem, ordemRotulo, nome, valor, barraClasse, largura, meta, tag, rotulo, onclick, expansivel }) {
    const props = { class: "linha-botao", type: "button", onclick, "aria-label": rotulo };
    if (expansivel) props["aria-expanded"] = "false";
    return h("button", props,
      h("span", { class: "ordem", "aria-hidden": "true", text: ordemRotulo || String(ordem) }),
      h("span", { class: "nome", text: nome }),
      h("span", { class: "valor", text: valor }),
      h("span", { class: `barra ${barraClasse}`, "aria-hidden": "true" }, h("span", { style: { width: `${Math.max(2, Math.min(100, largura))}%` } })),
      h("span", { class: "meta" }, meta, tag ? h("span", { class: "tag", text: tag }) : null));
  }

  function linhaComDetalhe(d, j, id, config) {
    const det = h("div", { class: "detalhe", hidden: true });
    const botao = botaoLinha({
      ...config,
      expansivel: true,
      onclick: () => {
        const abrir = det.hidden;
        det.hidden = !abrir;
        botao.setAttribute("aria-expanded", String(abrir));
        if (abrir && !det.dataset.pronto) {
          det.dataset.pronto = "1";
          montarDetalhe(det, d, j, id);
        }
      },
    });
    return h("li", { class: "linha" }, botao, det);
  }

  function montarDetalhe(det, d, j, id) {
    const it = d.itens[id] || {};
    const n = j.dias;
    const datas = d.datas.slice(-n);
    const p = (it.p || []).slice(-n);
    const presentes = p.filter((v) => v != null);
    det.append(h("p", {
      class: "meta",
      text: presentes.length
        ? `Melhor posição: ${Math.min(...presentes)}º · pior: ${Math.max(...presentes)}º · ${presentes.length} de ${n} dias no top 20`
        : "Ficou fora do top 20 em todos os dias deste período.",
    }));
    if (presentes.length && window.Chart) {
      const canvas = h("canvas", { role: "img", "aria-label": `Posição diária de ${nomeDe(d, id)} nos últimos ${n} dias de coleta` });
      det.append(h("div", { class: "grafico pequeno" }, canvas));
      graficoPosicao(canvas, datas, [{ nome: nomeDe(d, id), p, cor: "--s1" }], true);
    }
    det.append(linksProduto(it));
  }

  function linksProduto(it) {
    const nome = it.n || "";
    if (!nome) return h("p", { class: "links vazio", text: "O nome deste produto ainda não foi carregado; ele chega numa próxima coleta." });
    const t = termo(nome);
    const ml = linkSeguro(it.l);
    return h("p", { class: "links" },
      h("a", { href: ml || linkBusca(t), target: "_blank", rel: "noopener noreferrer", text: ml ? "Abrir o anúncio no Mercado Livre ↗" : `Buscar “${t}” no Mercado Livre ↗` }),
      h("a", { href: linkTrends(t), target: "_blank", rel: "noopener noreferrer", text: `Época de “${t}” em 5 anos de Google Trends ↗` }));
  }

  // ------------------------------------------------------------ cartões da categoria

  function notaPeriodo(j) {
    return j.dias < estado.periodo
      ? `Período parcial: ${j.dias} de ${estado.periodo} dias coletados.`
      : `Últimos ${estado.periodo} dias de coleta.`;
  }

  function cartaoMaisVendidos(d, j) {
    if (!j.top.length) {
      return cartao("Mais vendidos", notaPeriodo(j), h("p", { class: "vazio", text: "O Mercado Livre não publicou ranking para esta categoria neste período." }));
    }
    const linhas = j.top.map(([id, f, hoje, dias], k) => {
      const nome = nomeDe(d, id);
      const meta = `${hoje ? `Hoje em ${hoje}º` : "Fora do top 20 hoje"} · no top 20 em ${dias} de ${j.dias} dias`;
      return linhaComDetalhe(d, j, id, {
        ordem: k + 1, nome, valor: n0(f), barraClasse: "medidor", largura: f, meta,
        rotulo: `${k + 1}º no período: ${nome}. Força ${n0(f)} de 100. ${meta}. Toque para ver o gráfico e os links.`,
      });
    });
    return cartao("Mais vendidos", `${notaPeriodo(j)} Número = força no ranking (100 = 1º todo dia). Toque num produto para ver o gráfico e os links.`, h("ol", { class: "lista" }, linhas));
  }

  function cartaoMovimento(d, j) {
    const titulo = "Subindo e em queda";
    if (!j.dias_ant) {
      const faltam = 2 * estado.periodo;
      return cartao(titulo, null, h("p", { class: "vazio", text: `A comparação aparece quando houver ${faltam} dias coletados nesta categoria (agora: ${d.dias_coletados}). Até lá, troque para 7 dias.` }));
    }
    const todos = [...(j.sobe || []), ...(j.cai || [])];
    const maior = Math.max(1, ...todos.map((x) => Math.abs(x[1])));
    const bloco = (rotulo, lista, tipo) => {
      if (!lista.length) return [h("h3", { class: "subtitulo", text: rotulo }), h("p", { class: "vazio", text: tipo === "sobe" ? "Nenhum produto subiu." : "Nenhum produto caiu." })];
      return [h("h3", { class: "subtitulo", text: rotulo }), h("ul", { class: "lista" }, lista.map(([id, delta, marco, agora, antes]) => {
        const nome = nomeDe(d, id);
        const tag = marco ? (tipo === "sobe" ? "entrou no top 20" : "saiu do top 20") : null;
        const meta = `Força ${n0(antes)} → ${n0(agora)}`;
        return linhaComDetalhe(d, j, id, {
          ordemRotulo: tipo === "sobe" ? "▲" : "▼", nome, valor: comSinal(delta), barraClasse: tipo,
          largura: (100 * Math.abs(delta)) / maior, meta, tag,
          rotulo: `${tipo === "sobe" ? "Subiu" : "Caiu"} ${n0(Math.abs(delta))} pontos: ${nome}. ${meta}${tag ? `, ${tag}` : ""}. Toque para ver o gráfico e os links.`,
        });
      }))];
    };
    return cartao(titulo, `Força nos últimos ${j.dias} dias comparada aos ${j.dias_ant} anteriores.`,
      bloco("Subindo", j.sobe || [], "sobe"), bloco("Em queda", j.cai || [], "cai"));
  }

  function cartaoPosicoes(d, j) {
    const top = j.top.slice(0, 5);
    if (!top.length || !window.Chart) return null;
    const n = j.dias;
    const datas = d.datas.slice(-n);
    const series = top.map(([id], k) => ({ nome: nomeDe(d, id), p: ((d.itens[id] && d.itens[id].p) || []).slice(-n), cor: `--s${k + 1}` }));
    const canvas = h("canvas", { role: "img", "aria-label": `Posição diária dos 5 mais fortes nos últimos ${n} dias. A tabela abaixo traz os números.` });
    let grafico = null;
    let destaque = -1;
    const botoes = [];
    const legenda = h("ul", { class: "legenda" });
    const destacar = (k) => {
      destaque = destaque === k ? -1 : k;
      botoes.forEach((b, i) => b.setAttribute("aria-pressed", String(i === destaque)));
      legenda.toggleAttribute("data-destaque", destaque >= 0);
      if (!grafico) return;
      grafico.data.datasets.forEach((ds, i) => {
        const c = destaque < 0 || i === destaque ? cor(series[i].cor) : cor("--eixo");
        ds.borderColor = c;
        ds.backgroundColor = c;
        ds.order = i === destaque ? -1 : 0;
      });
      grafico.update("none");
    };
    series.forEach((s, k) => {
      const b = h("button", { class: "item-legenda", type: "button", "aria-pressed": "false", onclick: () => destacar(k) },
        h("span", { class: "chave", style: { background: `var(${s.cor})` } }), h("span", { class: "rot", text: s.nome }));
      botoes.push(b);
      legenda.append(h("li", null, b));
    });
    estado.pendentes.push(() => { grafico = graficoPosicao(canvas, datas, series, false); });
    return cartao("Posição no ranking", "Os 5 mais fortes do período, dia a dia. Linha interrompida = fora do top 20. Toque num nome para destacar a linha.",
      h("div", { class: "grafico" }, canvas), legenda, alternador(tabelaPosicoes(datas, series)));
  }

  // ------------------------------------------------------------ buscas em alta

  function linhaBusca(kw, pos, nova, url) {
    return h("li", { class: "busca" },
      h("span", { class: "pos", text: String(pos) }),
      h("a", { class: "kw", href: linkSeguro(url) || linkBusca(kw), target: "_blank", rel: "noopener noreferrer", text: kw }),
      nova ? h("span", { class: "tag", text: "nova" }) : null,
      h("a", { class: "trends", href: linkTrends(kw), target: "_blank", rel: "noopener noreferrer", "aria-label": `Ver a época de “${kw}” em 5 anos de Google Trends`, text: "5 anos ↗" }));
  }

  function cartaoBuscas(t, titulo) {
    const k = t.semanas.length - 1;
    if (k < 0) return null;
    const atual = Object.entries(t.kw).filter(([, r]) => r[k] != null).sort((a, b) => a[1][k] - b[1][k]);
    if (!atual.length) return null;
    const grupos = [["Cresceram mais na semana", 1, 10], ["Mais procuradas", 11, 30], ["Populares da semana", 31, 50]];
    const blocos = grupos.map(([nome, de, ate]) => {
      const itens = atual.filter(([, r]) => r[k] >= de && r[k] <= ate);
      if (!itens.length) return null;
      const lis = itens.map(([kw, r]) => linhaBusca(kw, r[k], k > 0 && r[k - 1] == null, t.url[kw]));
      const lista = h("ol", { class: "lista" }, lis.slice(0, 5));
      const resto = lis.slice(5);
      const mais = resto.length
        ? h("button", { class: "mais", type: "button", onclick: (ev) => { lista.append(...resto); ev.currentTarget.remove(); } }, `Ver mais ${resto.length}`)
        : null;
      return [h("h3", { class: "subtitulo", text: nome }), lista, mais];
    });
    const data = t.datas && t.datas[k] ? ` de ${dataLonga(t.datas[k])}` : "";
    return cartao(titulo, `Lista semanal do Mercado Livre${data}. “Nova” = não estava na lista da semana anterior.`, blocos);
  }

  // ------------------------------------------------------------ época (mapa de calor)

  function faixa(v) {
    if (!v) return "";
    return v <= 15 ? "q1" : v <= 30 ? "q2" : v <= 45 ? "q3" : v <= 60 ? "q4" : v <= 80 ? "q5" : "q6";
  }

  function mapaCalor(meses, linhas, unidade, formatar) {
    const ult = meses.slice(-12);
    const off = meses.length - ult.length;
    const ls = linhas
      .map((l) => ({ ...l, v: l.v.slice(off) }))
      .filter((l) => Math.max(...l.v) > 0)
      .map((l) => ({ ...l, pico: l.v.indexOf(Math.max(...l.v)) }))
      .sort((a, b) => a.pico - b.pico || Math.max(...b.v) - Math.max(...a.v));
    if (!ls.length) return h("p", { class: "vazio", text: "Ainda sem dados suficientes." });
    const leitura = h("p", { class: "leitura", "aria-live": "polite", text: "Toque num quadrado para ver o valor." });
    const grade = h("div", { class: "mapa", style: { "--n": String(ult.length) } });
    grade.append(h("span"));
    ult.forEach((m, k) => grade.append(h("span", { class: "ano", text: k === 0 || m.endsWith("-01") ? m.slice(0, 4) : "" })));
    grade.append(h("span"));
    ult.forEach((m) => grade.append(h("span", { class: "mes", "aria-hidden": "true", text: INICIAIS[+m.slice(5, 7) - 1] })));
    for (const l of ls) {
      grade.append(h("span", { class: "rot", title: l.nome, text: l.nome }));
      l.v.forEach((v, k) => {
        const texto = `${l.nome} · ${mesLongo(ult[k])}: ${formatar(v)}`;
        const mostrar = () => { leitura.textContent = texto; };
        grade.append(h("button", { class: `cel ${faixa(v)}`, type: "button", "aria-label": texto, onclick: mostrar, onfocus: mostrar, onmouseenter: mostrar }));
      });
    }
    const escala = h("div", { class: "escala", "aria-hidden": "true" },
      h("span", { class: "amostra", style: { background: "var(--vazio)" } }), h("span", { class: "texto", text: "zero" }),
      ["q1", "q2", "q3", "q4", "q5", "q6"].map((q) => h("span", { class: "amostra", style: { background: `var(--${q})` } })),
      h("span", { class: "texto", text: `até 100 (${unidade})` }));
    const cab = h("tr", null, h("th", { scope: "col", text: "Nome" }), ult.map((m) => h("th", { scope: "col", class: "num", text: mesLongo(m) })));
    const corpo = ls.map((l) => h("tr", null, h("th", { scope: "row", text: l.nome }), l.v.map((v) => h("td", { class: "num", text: v && v < 10 ? umaCasa.format(v) : n0(v) }))));
    const tabela = h("table", { class: "tabela" }, h("thead", null, cab), h("tbody", null, corpo));
    return [grade, escala, leitura, alternador(tabela)];
  }

  function cartaoEpoca(d, t, nomeGrupo, linkCategoria) {
    const meses = (d && d.mensal && d.mensal.meses) || [];
    const mesesBuscas = (t && t.mensal && t.mensal.meses) || [];
    const titulo = "Época de cada um";
    const poucos = Math.max(meses.length, mesesBuscas.length) < 3;
    if (poucos) {
      return cartao(titulo, null,
        h("p", { class: "vazio", text: "O mapa por mês aparece a partir de 3 meses de coleta. Até lá, veja 5 anos de buscas no Google:" }),
        h("p", { class: "links" }, h("a", { href: linkTrends(linkCategoria), target: "_blank", rel: "noopener noreferrer", text: `Época de “${linkCategoria}” no Google Trends ↗` })));
    }
    const conteudo = h("div");
    const abas = [];
    const mostrar = (qual) => {
      abas.forEach((a) => a.setAttribute("aria-selected", String(a.dataset.qual === qual)));
      if (qual === "produtos") {
        const linhas = Object.entries(d.mensal.itens).map(([id, v]) => ({ nome: nomeDe(d, id), v }));
        conteudo.replaceChildren(h("p", { class: "nota", text: "Força média no ranking em cada mês. Linhas em ordem do mês mais forte." }),
          ...[mapaCalor(meses, linhas, "força média", (v) => (v ? `força ${v < 10 ? umaCasa.format(v) : n0(v)}` : "fora do top 20"))].flat(Infinity));
      } else {
        const linhas = Object.entries(t.mensal.kw).map(([kw, v]) => ({ nome: kw, v }));
        conteudo.replaceChildren(h("p", { class: "nota", text: `Buscas em alta${nomeGrupo ? ` em ${nomeGrupo}` : ""}: % das semanas do mês em que o termo esteve na lista.` }),
          ...[mapaCalor(mesesBuscas, linhas, "% das semanas", (v) => (v ? `${n0(v)}% das semanas na lista` : "fora da lista"))].flat(Infinity));
      }
    };
    if (d && meses.length >= 3) abas.push(h("button", { class: "aba", type: "button", role: "tab", "data-qual": "produtos", onclick: () => mostrar("produtos") }, "Produtos"));
    if (t && mesesBuscas.length >= 3) abas.push(h("button", { class: "aba", type: "button", role: "tab", "data-qual": "buscas", onclick: () => mostrar("buscas") }, "Buscas"));
    mostrar(abas[0].dataset.qual);
    return cartao(titulo, "Em que meses cada produto ou busca ficou forte. É isso que diz quando ter estoque pronto.",
      abas.length > 1 ? h("div", { class: "abas", role: "tablist" }, abas) : null, conteudo);
  }

  // ------------------------------------------------------------ telas

  function caminho(c) {
    const pai = c.pai && estado.cats.get(c.pai);
    return pai ? `${pai.nome} › ${c.nome}` : c.nome;
  }

  async function telaCategoria(cid) {
    const c = estado.cats.get(cid);
    const grupo = c.nivel === 1 ? c.id : c.pai;
    const [d, t] = await Promise.all([carregar(`cat/${cid}.json`), carregar(`tend/${grupo}.json`).catch(() => null)]);
    const j = d.janelas[String(estado.periodo)];
    const nomeGrupo = estado.cats.get(grupo) ? estado.cats.get(grupo).nome : "";
    const nos = [
      h("p", { class: "sub", text: caminho(c) }),
      cartaoMaisVendidos(d, j),
      cartaoMovimento(d, j),
      cartaoPosicoes(d, j),
      t ? cartaoBuscas(t, `Buscas em alta em ${nomeGrupo}`) : null,
      cartaoEpoca(d, t, nomeGrupo, c.nome.toLowerCase()),
    ];
    const filhas = [...estado.cats.values()].filter((x) => x.pai === cid && x.tem);
    if (filhas.length) nos.push(cartao("Subcategorias", null, h("div", { class: "chips" }, filhas.map((f) => h("button", { class: "chip", type: "button", onclick: () => irPara(f.id) }, f.nome)))));
    return nos;
  }

  async function telaGeral() {
    const ind = estado.indice;
    if (!ind.dias_coletados) {
      return [cartao("Ainda sem dados", null, h("p", { text: "A primeira coleta ainda não rodou. No GitHub, abra Actions › Coletar mais vendidos › Run workflow." }))];
    }
    const [resumo, t] = await Promise.all([carregar("resumo.json").catch(() => null), carregar("tend/MLB.json").catch(() => null)]);
    const nos = [];
    const altas = (resumo && resumo.altas) || [];
    if (altas.length) {
      const maior = Math.max(1, ...altas.map((a) => a.d));
      nos.push(cartao("Maiores altas da semana", "Todas as categorias: força nos últimos 7 dias comparada aos 7 anteriores. Toque para abrir a categoria.",
        h("ul", { class: "lista" }, altas.slice(0, 10).map((a) => {
          const cat = estado.cats.get(a.cat);
          const nome = a.n || `Produto ${a.id}`;
          const meta = `${cat ? cat.nome : a.cat} · força ${n0(a.antes)} → ${n0(a.agora)}`;
          return h("li", { class: "linha" }, botaoLinha({
            ordemRotulo: "▲", nome, valor: comSinal(a.d), barraClasse: "sobe", largura: (100 * a.d) / maior, meta,
            tag: a.novo ? "entrou no top 20" : null,
            rotulo: `Subiu ${n0(a.d)} pontos: ${nome}. ${meta}. Toque para abrir a categoria.`,
            onclick: () => irPara(a.cat, 7),
          }));
        }))));
    } else {
      nos.push(cartao("Maiores altas da semana", null, h("p", { class: "vazio", text: `A comparação semanal aparece com 14 dias de coleta (agora: ${ind.dias_coletados}). Escolha uma categoria para ver os mais vendidos.` })));
    }
    if (t) nos.push(cartaoBuscas(t, "Buscas em alta no Brasil"));
    if (t) nos.push(cartaoEpoca(null, t, "", "mercado livre"));
    const principais = [...estado.cats.values()].filter((c) => c.nivel === 1 && c.tem);
    nos.push(cartao("Categorias", "Ou digite no campo de busca acima.", h("div", { class: "chips" },
      principais.map((c) => h("button", { class: "chip", type: "button", onclick: () => irPara(c.id) }, c.nome)))));
    return nos;
  }

  // ------------------------------------------------------------ navegação e filtros

  function lerEndereco() {
    const p = new URLSearchParams(location.hash.slice(1));
    const c = p.get("c") || "";
    const per = Number(p.get("p"));
    estado.cat = estado.cats.has(c) && estado.cats.get(c).tem ? c : "";
    estado.periodo = PERIODOS.includes(per) ? per : 30;
  }

  function irPara(cat, periodo = estado.periodo) {
    if (window.RADAR_DADOS) {
      // prévia embutida: navega sem mexer no endereço
      estado.cat = estado.cats.has(cat) && estado.cats.get(cat).tem ? cat : "";
      estado.periodo = PERIODOS.includes(periodo) ? periodo : 30;
      desenhar();
      window.scrollTo({ top: 0 });
      return;
    }
    const p = new URLSearchParams();
    if (cat) p.set("c", cat);
    if (periodo !== 30) p.set("p", String(periodo));
    const novo = p.toString() ? `#${p}` : "#";
    if (location.hash === novo || (novo === "#" && !location.hash)) {
      lerEndereco();
      desenhar();
    } else {
      location.hash = novo;
    }
    window.scrollTo({ top: 0 });
  }

  function montarFiltros() {
    const input = $("#busca");
    const lista = $("#sugestoes");
    let opcoes = [];
    let ativo = -1;
    const todas = () => [
      { id: "", nome: "Todas as categorias", caminho: "Resumo geral" },
      ...[...estado.cats.values()].filter((c) => c.tem).map((c) => ({
        id: c.id, nome: c.nome, caminho: c.pai ? (estado.cats.get(c.pai) || {}).nome || "" : "Categoria principal",
      })),
    ];
    const fechar = () => {
      lista.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
      ativo = -1;
    };
    const marcar = (k) => {
      const lis = lista.querySelectorAll("li[role=option]");
      lis.forEach((li, i) => li.setAttribute("aria-selected", String(i === k)));
      ativo = k;
      if (lis[k]) {
        input.setAttribute("aria-activedescendant", lis[k].id);
        lis[k].scrollIntoView({ block: "nearest" });
      }
    };
    const escolher = (op) => {
      fechar();
      input.blur();
      irPara(op.id);
    };
    const abrir = (texto) => {
      const q = semAcento(texto.trim());
      opcoes = todas().filter((c) => !q || semAcento(`${c.nome} ${c.caminho}`).includes(q)).slice(0, 40);
      lista.replaceChildren(...(opcoes.length
        ? opcoes.map((c, k) => h("li", { role: "option", id: `op-${k}`, "aria-selected": "false", onmousedown: (ev) => { ev.preventDefault(); escolher(c); } },
            h("span", { text: c.nome }), h("span", { class: "caminho", text: c.caminho })))
        : [h("li", { class: "vazio", text: "Nenhuma categoria com esse nome" })]));
      lista.hidden = false;
      input.setAttribute("aria-expanded", "true");
      ativo = -1;
    };
    input.addEventListener("focus", () => { input.select(); abrir(""); });
    input.addEventListener("input", () => abrir(input.value));
    input.addEventListener("blur", () => setTimeout(() => { fechar(); atualizarFiltros(); }, 120));
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown") { ev.preventDefault(); if (lista.hidden) abrir(input.value); marcar(Math.min(ativo + 1, opcoes.length - 1)); }
      else if (ev.key === "ArrowUp") { ev.preventDefault(); marcar(Math.max(ativo - 1, 0)); }
      else if (ev.key === "Enter") { ev.preventDefault(); const op = opcoes[ativo >= 0 ? ativo : 0]; if (op) escolher(op); }
      else if (ev.key === "Escape") { fechar(); input.blur(); }
    });
    $("#limpar").addEventListener("click", () => irPara(""));
    $("#periodo").addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-p]");
      if (b) irPara(estado.cat, Number(b.dataset.p));
    });
  }

  function atualizarFiltros() {
    const c = estado.cats.get(estado.cat);
    const input = $("#busca");
    if (document.activeElement !== input) input.value = c ? c.nome : "";
    input.placeholder = "Buscar categoria (todas)";
    $("#limpar").hidden = !c;
    $("#periodo").hidden = !c;
    for (const b of document.querySelectorAll("#periodo button")) b.setAttribute("aria-pressed", String(Number(b.dataset.p) === estado.periodo));
  }

  function mostrarSituacao() {
    const ind = estado.indice;
    $("#demo").hidden = !ind.demo;
    const sub = $("#sub");
    if (ind.ultima_data) {
      sub.textContent = `Mercado Livre Brasil · atualizado em ${dataLonga(ind.ultima_data)} · ${ind.dias_coletados} ${ind.dias_coletados === 1 ? "dia" : "dias"} de coleta`;
    }
    const aviso = $("#aviso");
    const ultima = (ind.coletas || [])[ind.coletas.length - 1];
    let texto = "";
    if (ultima && ultima.erro) {
      texto = `A última coleta (${dataCurta(ultima.data)}) falhou: ${ultima.erro}`;
    } else if (ultima && ultima.erros && ultima.categorias && ultima.erros / ultima.categorias > 0.1) {
      texto = `A última coleta (${dataCurta(ultima.data)}) teve ${ultima.erros} de ${ultima.categorias} categorias com erro.`;
    } else if (!ind.demo && ind.ultima_data) {
      const dias = Math.floor((Date.now() - Date.parse(`${ind.ultima_data}T12:00:00-03:00`)) / 864e5);
      if (dias >= 3) texto = `A última coleta foi em ${dataLonga(ind.ultima_data)}. Veja a aba Actions do seu repositório no GitHub.`;
    }
    aviso.textContent = texto;
    aviso.hidden = !texto;
  }

  async function desenhar() {
    estado.graficos.forEach((g) => g.destroy());
    estado.graficos = [];
    estado.pendentes = [];
    atualizarFiltros();
    const conteudo = $("#conteudo");
    conteudo.style.opacity = "0.5";
    try {
      const nos = estado.cat ? await telaCategoria(estado.cat) : await telaGeral();
      conteudo.replaceChildren(...nos.flat().filter(Boolean));
    } catch (e) {
      conteudo.replaceChildren(cartao("Não consegui abrir os dados", null, h("p", { text: String(e.message || e) })));
    }
    conteudo.style.opacity = "";
    estado.pendentes.forEach((f) => f());
    estado.pendentes = [];
  }

  async function iniciar() {
    try {
      estado.indice = await carregar("indice.json");
    } catch (e) {
      $("#conteudo").replaceChildren(cartao("Painel sem dados", null,
        h("p", { text: "Não encontrei dados/indice.json. Rode a coleta no GitHub (Actions › Coletar mais vendidos › Run workflow)." })));
      return;
    }
    for (const c of estado.indice.categorias) estado.cats.set(c.id, c);
    mostrarSituacao();
    montarFiltros();
    lerEndereco();
    window.addEventListener("hashchange", () => { lerEndereco(); desenhar(); });
    const escuro = window.matchMedia("(prefers-color-scheme: dark)");
    if (escuro.addEventListener) escuro.addEventListener("change", () => desenhar());
    desenhar();
  }

  iniciar();
})();
