/* PWA /arquivo — envia arquivos do aparelho ao servidor sem alterar os bytes.
 *
 * Cada arquivo vai em blocos (tamanho definido pelo servidor). Os bytes saem
 * direto de File.slice(): nada de canvas, redimensionamento ou recompressão.
 * Se a rede cair, o envio espera e continua do último bloco confirmado.
 */
(() => {
  'use strict';

  const API = new URL('api/', document.baseURI);
  const CHAVE_TOKEN = 'arquivo.token';
  const CHAVE_USUARIO = 'arquivo.usuario';
  const CHAVE_PASTA = 'arquivo.pasta';
  const CHAVE_SEM_INSTALAR = 'arquivo.instalar.dispensado';
  const MAX_TENTATIVAS = 40;
  // Proxies no caminho da internet podem limitar o corpo (ex.: 1 MB) e devolver 413.
  // O app então reduz o bloco pela metade e guarda o tamanho que funcionou.
  const CHAVE_BLOCO = 'arquivo.bloco.max';
  const BLOCO_MINIMO = 256 * 1024;

  const $ = (id) => document.getElementById(id);
  const el = {
    carregando: $('tela-carregando'),
    login: $('tela-login'),
    envio: $('tela-envio'),
    formLogin: $('form-login'),
    loginErro: $('login-erro'),
    btnEntrar: $('btn-entrar'),
    conta: $('conta'),
    contaNome: $('conta-nome'),
    btnSair: $('btn-sair'),
    pasta: $('pasta'),
    inputs: [$('in-arquivos'), $('in-foto'), $('in-video')],
    cartaoFila: $('cartao-fila'),
    fila: $('fila'),
    resumo: $('fila-resumo'),
    btnLimpar: $('btn-limpar'),
    cartaoRecentes: $('cartao-recentes'),
    recentes: $('recentes'),
    btnAtualizar: $('btn-atualizar'),
    offline: $('faixa-offline'),
    cartaoInstalar: $('cartao-instalar'),
    instalarTexto: $('instalar-texto'),
    btnInstalar: $('btn-instalar'),
    btnFecharInstalar: $('btn-fechar-instalar'),
  };

  const estado = {
    token: lerArmazenado(CHAVE_TOKEN),
    usuario: lerArmazenado(CHAVE_USUARIO),
    fila: [],
    processando: false,
    wakeLock: null,
    seq: 0,
    promptInstalar: null,
  };

  // ---------------------------------------------------------------- utilidades
  function lerArmazenado(chave) {
    try { return localStorage.getItem(chave); } catch { return null; }
  }
  function gravarArmazenado(chave, valor) {
    try {
      if (valor === null || valor === undefined) localStorage.removeItem(chave);
      else localStorage.setItem(chave, valor);
    } catch { /* modo privado: segue sem persistir */ }
  }

  const numero = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
  function tamanho(bytes) {
    if (!Number.isFinite(bytes)) return '';
    if (bytes < 1024) return `${bytes} B`;
    const unidades = ['KB', 'MB', 'GB', 'TB'];
    let v = bytes / 1024;
    let i = 0;
    while (v >= 1024 && i < unidades.length - 1) { v /= 1024; i += 1; }
    return `${numero.format(v)} ${unidades[i]}`;
  }
  function duracao(segundos) {
    if (!Number.isFinite(segundos) || segundos <= 0) return '';
    if (segundos < 60) return `${Math.ceil(segundos)} s`;
    const m = Math.floor(segundos / 60);
    if (m < 60) return `${m} min`;
    return `${Math.floor(m / 60)} h ${m % 60} min`;
  }
  const dataHora = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

  function criar(tag, classe, texto) {
    const n = document.createElement(tag);
    if (classe) n.className = classe;
    if (texto !== undefined) n.textContent = texto;
    return n;
  }

  function esperar(ms, item) {
    return new Promise((resolve) => {
      const t = setTimeout(fim, ms);
      function fim() {
        clearTimeout(t);
        window.removeEventListener('online', fim);
        if (item) item.acordar = null;
        resolve();
      }
      window.addEventListener('online', fim);
      if (item) item.acordar = fim;
    });
  }

  class ErroHttp extends Error {
    constructor(status, dados) {
      super((dados && dados.erro) || `Erro ${status}`);
      this.status = status;
      this.dados = dados || {};
    }
  }

  class Cancelado extends Error {
    constructor() { super('Cancelado'); this.name = 'Cancelado'; }
  }

  async function api(caminho, opcoes = {}) {
    const headers = new Headers(opcoes.headers || {});
    if (estado.token) headers.set('Authorization', `Bearer ${estado.token}`);
    let body;
    if (opcoes.json !== undefined) {
      headers.set('Content-Type', 'application/json');
      body = JSON.stringify(opcoes.json);
    }
    const resp = await fetch(new URL(caminho, API), {
      method: opcoes.method || 'GET',
      headers,
      body,
      cache: 'no-store',
      credentials: 'omit',
    });
    let dados = null;
    try { dados = await resp.json(); } catch { /* corpo vazio ou HTML do proxy */ }
    if (resp.status === 401 && caminho !== 'login') sessaoExpirada();
    if (!resp.ok) throw new ErroHttp(resp.status, dados);
    return dados;
  }

  async function sha256Hex(buffer) {
    if (!window.crypto || !crypto.subtle) return null;
    try {
      const digest = await crypto.subtle.digest('SHA-256', buffer);
      return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
    } catch { return null; }
  }

  // ------------------------------------------------------------------- telas
  function mostrar(tela) {
    el.carregando.hidden = tela !== 'carregando';
    el.login.hidden = tela !== 'login';
    el.envio.hidden = tela !== 'envio';
    el.conta.hidden = tela !== 'envio';
    if (tela === 'envio') el.contaNome.textContent = estado.usuario || '';
  }

  function sessaoExpirada() {
    if (!estado.token) return;
    definirSessao(null, null);
    for (const item of estado.fila) {
      if (item.status === 'enviando' || item.status === 'esperando') item.xhr?.abort();
    }
    el.loginErro.textContent = 'Sua sessão expirou. Entre novamente; os envios pendentes continuam depois.';
    el.loginErro.hidden = false;
    mostrar('login');
  }

  function definirSessao(token, usuario) {
    estado.token = token;
    estado.usuario = usuario;
    gravarArmazenado(CHAVE_TOKEN, token);
    gravarArmazenado(CHAVE_USUARIO, usuario);
  }

  async function iniciar() {
    el.pasta.value = lerArmazenado(CHAVE_PASTA) || '';
    atualizarOffline();
    configurarInstalacao();
    await receberCompartilhados();

    if (!estado.token) { mostrar('login'); return; }
    try {
      const me = await api('me');
      estado.usuario = me.usuario;
      gravarArmazenado(CHAVE_USUARIO, me.usuario);
      entrouNoApp();
    } catch (erro) {
      if (erro instanceof ErroHttp) { if (erro.status !== 401) entrouNoApp(); }
      else entrouNoApp(); // sem rede: confia no token guardado
    }
  }

  function entrouNoApp() {
    mostrar('envio');
    carregarRecentes();
    processarFila();
  }

  el.formLogin.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const dados = new FormData(el.formLogin);
    const usuario = String(dados.get('usuario') || '').trim();
    const senha = String(dados.get('senha') || '');
    el.loginErro.hidden = true;
    if (!usuario || !senha) {
      el.loginErro.textContent = 'Informe usuário e senha.';
      el.loginErro.hidden = false;
      return;
    }
    el.btnEntrar.disabled = true;
    el.btnEntrar.textContent = 'Entrando…';
    try {
      const r = await api('login', { method: 'POST', json: { usuario, senha } });
      definirSessao(r.token, r.usuario);
      el.formLogin.reset();
      entrouNoApp();
    } catch (erro) {
      el.loginErro.textContent = erro instanceof ErroHttp
        ? erro.message
        : 'Sem conexão com o servidor. Verifique a internet e tente de novo.';
      el.loginErro.hidden = false;
    } finally {
      el.btnEntrar.disabled = false;
      el.btnEntrar.textContent = 'Entrar';
    }
  });

  el.btnSair.addEventListener('click', () => {
    const ativos = estado.fila.some((i) => ['aguardando', 'enviando', 'esperando'].includes(i.status));
    if (ativos && !confirm('Há envios em andamento. Sair mesmo assim? Eles serão cancelados.')) return;
    for (const item of estado.fila) {
      if (['aguardando', 'enviando', 'esperando'].includes(item.status)) cancelar(item);
    }
    definirSessao(null, null);
    el.recentes.replaceChildren();
    el.cartaoRecentes.hidden = true;
    mostrar('login');
  });

  el.pasta.addEventListener('change', () => gravarArmazenado(CHAVE_PASTA, el.pasta.value.trim()));

  // ------------------------------------------------------------------- fila
  for (const input of el.inputs) {
    input.addEventListener('change', () => {
      adicionarArquivos(Array.from(input.files || []));
      input.value = ''; // permite escolher o mesmo arquivo de novo
    });
  }

  function adicionarArquivos(arquivos) {
    if (!arquivos.length) return;
    const pasta = el.pasta.value.trim();
    gravarArmazenado(CHAVE_PASTA, pasta);
    for (const file of arquivos) {
      const item = {
        id: ++estado.seq,
        file,
        pasta,
        status: 'aguardando',
        enviado: 0,
        parcial: 0,
        uploadId: null,
        bloco: 0,
        erro: '',
        destino: '',
        xhr: null,
        cancelado: false,
        amostras: [],
        dom: null,
      };
      estado.fila.push(item);
      renderizarItem(item);
    }
    atualizarResumo();
    if (estado.token) processarFila();
  }

  function chaveDoArquivo(file, pasta) {
    return [file.name, file.size, file.lastModified || 0, pasta].join('|');
  }

  async function processarFila() {
    if (estado.processando || !estado.token) return;
    estado.processando = true;
    await manterTelaLigada(true);
    try {
      let item;
      while (estado.token && (item = estado.fila.find((i) => i.status === 'aguardando'))) {
        try {
          await enviar(item);
          item.status = 'concluido';
        } catch (erro) {
          if (item.cancelado || erro instanceof Cancelado) {
            item.status = 'cancelado';
          } else if (erro instanceof ErroHttp && erro.status === 401) {
            item.status = 'aguardando'; // volta à fila depois do novo login
            break;
          } else {
            item.status = 'erro';
            item.erro = mensagemDeErro(erro);
          }
        }
        item.xhr = null;
        item.parcial = 0;
        atualizarItem(item);
        atualizarResumo();
        if (item.status === 'concluido') carregarRecentes();
      }
    } finally {
      estado.processando = false;
      await manterTelaLigada(false);
      atualizarResumo();
      // Login refeito enquanto o laço terminava: retoma a fila.
      if (estado.token && estado.fila.some((i) => i.status === 'aguardando')) setTimeout(processarFila, 0);
    }
  }

  function mensagemDeErro(erro) {
    if (erro instanceof ErroHttp) return erro.message;
    if (erro && (erro.name === 'NotReadableError' || erro.name === 'NotFoundError')) {
      return 'Não foi possível ler o arquivo no aparelho. Escolha-o de novo.';
    }
    return 'Falha de conexão repetida. Toque em “Tentar de novo”.';
  }

  async function enviar(item) {
    const file = item.file;
    let tentativas = 0;
    item.status = 'enviando';
    item.erro = '';
    atualizarItem(item);

    for (;;) {
      if (item.cancelado) throw new Cancelado();
      if (!estado.token) throw new ErroHttp(401, {});
      try {
        if (!item.uploadId) {
          const info = await api('uploads', {
            method: 'POST',
            json: {
              nome: file.name,
              tamanho: file.size,
              tipo: file.type || '',
              modificado: file.lastModified || null,
              pasta: item.pasta,
              chave: chaveDoArquivo(file, item.pasta),
            },
          });
          item.uploadId = info.id;
          item.enviado = info.recebido;
          item.bloco = info.bloco;
          atualizarItem(item);
        }

        while (item.enviado < file.size) {
          if (item.cancelado) throw new Cancelado();
          const inicio = item.enviado;
          const fim = Math.min(inicio + tamanhoDoBloco(item), file.size);
          const buffer = await file.slice(inicio, fim).arrayBuffer();
          const hash = await sha256Hex(buffer);
          try {
            const r = await enviarBloco(item, inicio, buffer, hash);
            item.enviado = r.recebido;
            registrarVelocidade(item, fim - inicio);
          } catch (erro) {
            if (erro instanceof ErroHttp && erro.status === 409 && Number.isFinite(erro.dados.recebido)) {
              item.enviado = erro.dados.recebido; // servidor já tinha este bloco
              continue;
            }
            if (erro instanceof ErroHttp && erro.status === 413 && reduzirBloco(fim - inicio)) {
              continue; // tenta de novo o mesmo trecho com bloco menor
            }
            throw erro;
          }
          tentativas = 0;
          if (item.status !== 'enviando') item.status = 'enviando';
          atualizarItem(item);
        }

        const r = await api(`uploads/${item.uploadId}/concluir`, { method: 'POST', json: {} });
        item.enviado = file.size;
        item.destino = r.caminho || r.arquivo || '';
        return;
      } catch (erro) {
        if (item.cancelado || erro instanceof Cancelado) throw new Cancelado();
        if (erro instanceof ErroHttp) {
          if (erro.status === 401) throw erro;
          if (erro.status === 404 && item.uploadId) {
            // Envio expirou no servidor (muito tempo parado): recomeça do zero.
            item.uploadId = null;
            item.enviado = 0;
            continue;
          }
          if (erro.status === 409 && Number.isFinite(erro.dados.recebido)) {
            item.enviado = erro.dados.recebido;
            continue;
          }
          const temporario = erro.status >= 500 || erro.status === 408 || erro.status === 429 || erro.status === 0;
          // 507 = disco cheio: não adianta insistir.
          if (!temporario || erro.status === 507) throw erro;
        } else if (erro && (erro.name === 'NotReadableError' || erro.name === 'NotFoundError')) {
          throw erro;
        }
        tentativas += 1;
        if (tentativas > MAX_TENTATIVAS) throw erro;
        item.status = 'esperando';
        item.amostras = [];
        atualizarItem(item);
        const atraso = Math.min(30000, 1000 * 2 ** Math.min(tentativas - 1, 5));
        await esperar(navigator.onLine ? atraso : 60000, item);
        item.status = 'enviando';
        atualizarItem(item);
      }
    }
  }

  function tamanhoDoBloco(item) {
    const limite = Number(lerArmazenado(CHAVE_BLOCO)) || Infinity;
    return Math.max(BLOCO_MINIMO, Math.min(item.bloco, limite));
  }

  function reduzirBloco(tentado) {
    if (tentado <= BLOCO_MINIMO) return false;
    // Maior potência de 2 abaixo do que falhou: 8 → 4 → 2 → 1 MB (cabe num limite de 1m).
    const novo = Math.max(BLOCO_MINIMO, 2 ** Math.floor(Math.log2(tentado - 1)));
    gravarArmazenado(CHAVE_BLOCO, String(novo));
    return true;
  }

  function enviarBloco(item, offset, buffer, hash) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      item.xhr = xhr;
      xhr.open('PUT', new URL(`uploads/${item.uploadId}?offset=${offset}`, API));
      xhr.setRequestHeader('Authorization', `Bearer ${estado.token}`);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      if (hash) xhr.setRequestHeader('X-Chunk-SHA256', hash);
      xhr.timeout = 5 * 60 * 1000;
      xhr.upload.onprogress = (ev) => {
        item.parcial = ev.loaded;
        atualizarItemSuave(item);
      };
      const terminar = () => { item.xhr = null; item.parcial = 0; };
      xhr.onload = () => {
        terminar();
        let dados = null;
        try { dados = JSON.parse(xhr.responseText); } catch { /* proxy devolveu HTML */ }
        if (xhr.status >= 200 && xhr.status < 300 && dados) resolve(dados);
        else {
          if (xhr.status === 401) sessaoExpirada();
          reject(new ErroHttp(xhr.status, dados));
        }
      };
      xhr.onerror = () => { terminar(); reject(new TypeError('Falha de rede')); };
      xhr.ontimeout = () => { terminar(); reject(new TypeError('Tempo esgotado')); };
      xhr.onabort = () => {
        terminar();
        reject(item.cancelado ? new Cancelado() : new TypeError('Interrompido'));
      };
      xhr.send(buffer);
    });
  }

  function registrarVelocidade(item, bytes) {
    const agora = performance.now();
    item.amostras.push({ t: agora, bytes });
    item.amostras = item.amostras.filter((a) => agora - a.t < 20000);
  }

  function velocidade(item) {
    const a = item.amostras;
    if (a.length < 2) return 0;
    const bytes = a.slice(1).reduce((s, x) => s + x.bytes, 0);
    const seg = (a[a.length - 1].t - a[0].t) / 1000;
    return seg > 0 ? bytes / seg : 0;
  }

  function cancelar(item) {
    item.cancelado = true;
    if (item.xhr) item.xhr.abort();
    if (item.acordar) item.acordar();
    if (item.status === 'aguardando') item.status = 'cancelado';
    if (item.uploadId && estado.token) {
      api(`uploads/${item.uploadId}`, { method: 'DELETE' }).catch(() => {});
    }
    atualizarItem(item);
    atualizarResumo();
  }

  function tentarDeNovo(item) {
    item.status = 'aguardando';
    item.erro = '';
    item.cancelado = false;
    atualizarItem(item);
    atualizarResumo();
    processarFila();
  }

  function remover(item) {
    estado.fila = estado.fila.filter((i) => i !== item);
    item.dom?.raiz.remove();
    atualizarResumo();
  }

  // ------------------------------------------------------------- renderização
  function renderizarItem(item) {
    const raiz = criar('li', 'item');
    const nome = criar('div', 'item-nome', item.file.name || 'arquivo');
    const acoes = criar('div', 'item-acoes');
    const barra = criar('div', 'barra');
    const preenchido = criar('span');
    barra.append(preenchido);
    barra.setAttribute('role', 'progressbar');
    barra.setAttribute('aria-valuemin', '0');
    barra.setAttribute('aria-valuemax', '100');
    const info = criar('div', 'item-info');
    const estadoTxt = criar('span');
    const detalhe = criar('span');
    info.append(estadoTxt, detalhe);
    raiz.append(nome, acoes, barra, info);
    item.dom = { raiz, acoes, barra, preenchido, estadoTxt, detalhe, ultimo: 0 };
    el.fila.prepend(raiz);
    el.cartaoFila.hidden = false;
    atualizarItem(item);
  }

  function botao(texto, aoClicar) {
    const b = criar('button', 'link', texto);
    b.type = 'button';
    b.addEventListener('click', aoClicar);
    return b;
  }

  function atualizarItemSuave(item) {
    const agora = performance.now();
    if (agora - item.dom.ultimo < 150) return;
    item.dom.ultimo = agora;
    atualizarItem(item);
  }

  function atualizarItem(item) {
    const d = item.dom;
    if (!d) return;
    const total = item.file.size;
    const feito = Math.min(total, item.enviado + item.parcial);
    const pct = total > 0 ? Math.floor((feito / total) * 100) : (item.status === 'concluido' ? 100 : 0);
    d.preenchido.style.width = `${item.status === 'concluido' ? 100 : pct}%`;
    d.barra.setAttribute('aria-valuenow', String(pct));
    d.raiz.classList.toggle('concluido', item.status === 'concluido');
    d.raiz.classList.toggle('erro', item.status === 'erro');

    let texto = '';
    let classe = '';
    let detalhe = tamanho(total);
    switch (item.status) {
      case 'aguardando':
        texto = estado.token ? 'Na fila' : 'Aguardando login';
        break;
      case 'enviando': {
        texto = `Enviando ${pct}%`;
        const v = velocidade(item);
        detalhe = `${tamanho(feito)} de ${tamanho(total)}`;
        if (v > 0) detalhe += ` · ${tamanho(v)}/s · faltam ${duracao((total - feito) / v)}`;
        break;
      }
      case 'esperando':
        texto = navigator.onLine ? 'Reconectando…' : 'Sem rede — aguardando';
        classe = 'estado-aviso';
        detalhe = `${tamanho(item.enviado)} de ${tamanho(total)} já no servidor`;
        break;
      case 'concluido':
        texto = 'Enviado';
        classe = 'estado-ok';
        detalhe = `${tamanho(total)}${item.destino ? ` · ${item.destino}` : ''}`;
        break;
      case 'erro':
        texto = item.erro || 'Erro';
        classe = 'estado-erro';
        break;
      case 'cancelado':
        texto = 'Cancelado';
        break;
      default:
        break;
    }
    d.estadoTxt.textContent = texto;
    d.estadoTxt.className = classe;
    d.detalhe.textContent = detalhe;

    const chave = item.status;
    if (d.acoesDe !== chave) {
      d.acoesDe = chave;
      const botoes = [];
      if (['aguardando', 'enviando', 'esperando'].includes(item.status)) {
        botoes.push(botao('Cancelar', () => cancelar(item)));
      } else if (item.status === 'erro' || item.status === 'cancelado') {
        botoes.push(botao('Tentar de novo', () => tentarDeNovo(item)));
        botoes.push(botao('Remover', () => remover(item)));
      }
      d.acoes.replaceChildren(...botoes);
    }
  }

  function atualizarResumo() {
    const f = estado.fila;
    const concluidos = f.filter((i) => i.status === 'concluido').length;
    const erros = f.filter((i) => i.status === 'erro').length;
    const pendentes = f.filter((i) => ['aguardando', 'enviando', 'esperando'].includes(i.status));
    const partes = [`${concluidos} de ${f.filter((i) => i.status !== 'cancelado').length} enviados`];
    if (pendentes.length) {
      const faltam = pendentes.reduce((s, i) => s + (i.file.size - i.enviado - i.parcial), 0);
      partes.push(`${tamanho(Math.max(0, faltam))} restantes`);
    }
    if (erros) partes.push(`${erros} com erro`);
    el.resumo.textContent = f.length ? partes.join(' · ') : '';
    el.btnLimpar.hidden = !f.some((i) => i.status === 'concluido' || i.status === 'cancelado');
    el.cartaoFila.hidden = f.length === 0;
    document.title = pendentes.length ? `(${pendentes.length}) Enviando… · Arquivo` : 'Enviar arquivos · CGraf';
  }

  el.btnLimpar.addEventListener('click', () => {
    for (const item of estado.fila.filter((i) => i.status === 'concluido' || i.status === 'cancelado')) remover(item);
  });

  // ---------------------------------------------------------------- recentes
  async function carregarRecentes() {
    if (!estado.token) return;
    try {
      const r = await api('recentes');
      const itens = r.itens || [];
      el.recentes.replaceChildren(...itens.map((it) => {
        const li = criar('li', 'item');
        li.append(criar('div', 'item-nome', it.arquivo));
        const info = criar('div', 'item-info');
        const quando = it.quando ? dataHora.format(new Date(it.quando)) : '';
        info.append(criar('span', '', [tamanho(it.tamanho), quando].filter(Boolean).join(' · ')));
        li.append(info, criar('div', 'item-caminho', it.caminho));
        return li;
      }));
      el.cartaoRecentes.hidden = itens.length === 0;
    } catch { /* lista é só informativa */ }
  }
  el.btnAtualizar.addEventListener('click', carregarRecentes);

  // ------------------------------------------------------ rede / tela / saída
  function atualizarOffline() {
    el.offline.hidden = navigator.onLine;
    for (const item of estado.fila) if (item.status === 'esperando') atualizarItem(item);
  }
  window.addEventListener('online', atualizarOffline);
  window.addEventListener('offline', atualizarOffline);

  async function manterTelaLigada(ligar) {
    if (!('wakeLock' in navigator)) return;
    try {
      if (ligar && !estado.wakeLock && document.visibilityState === 'visible') {
        estado.wakeLock = await navigator.wakeLock.request('screen');
        estado.wakeLock.addEventListener('release', () => { estado.wakeLock = null; });
      } else if (!ligar && estado.wakeLock) {
        await estado.wakeLock.release();
        estado.wakeLock = null;
      }
    } catch { estado.wakeLock = null; }
  }

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible') return;
    if (estado.processando) manterTelaLigada(true);
    // Volta do segundo plano: acorda envios que esperavam rede.
    for (const item of estado.fila) if (item.status === 'esperando' && item.acordar) item.acordar();
    carregarRecentes();
  });

  window.addEventListener('beforeunload', (ev) => {
    if (estado.fila.some((i) => ['aguardando', 'enviando', 'esperando'].includes(i.status))) {
      ev.preventDefault();
      ev.returnValue = '';
    }
  });

  // ------------------------------------------- compartilhamento (Android)
  function abrirDbCompartilhados() {
    return new Promise((resolve, reject) => {
      const pedido = indexedDB.open('arquivo-compartilhados', 1);
      pedido.onupgradeneeded = () => pedido.result.createObjectStore('arquivos', { autoIncrement: true });
      pedido.onsuccess = () => resolve(pedido.result);
      pedido.onerror = () => reject(pedido.error);
    });
  }

  async function receberCompartilhados() {
    const params = new URLSearchParams(location.search);
    if (!params.has('compartilhado')) return;
    history.replaceState(null, '', location.pathname);
    if (!('indexedDB' in window)) return;
    try {
      const db = await abrirDbCompartilhados();
      const arquivos = await new Promise((resolve, reject) => {
        const tx = db.transaction('arquivos', 'readwrite');
        const store = tx.objectStore('arquivos');
        const pedido = store.getAll();
        pedido.onsuccess = () => { store.clear(); };
        tx.oncomplete = () => resolve(pedido.result || []);
        tx.onerror = () => reject(tx.error);
      });
      db.close();
      const files = arquivos.map((b, i) => (b instanceof File ? b : new File([b], `compartilhado-${i + 1}`, { type: b.type })));
      adicionarArquivos(files);
    } catch { /* nada a recuperar */ }
  }

  // --------------------------------------------------------------- instalação
  function ehIOS() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent)
      || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  }
  function instalado() {
    return window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  }

  function configurarInstalacao() {
    if (instalado() || lerArmazenado(CHAVE_SEM_INSTALAR)) return;
    if (ehIOS()) {
      el.instalarTexto.textContent = 'No Safari, toque em Compartilhar (quadrado com seta) e depois em “Adicionar à Tela de Início”.';
      el.cartaoInstalar.hidden = false;
    }
    window.addEventListener('beforeinstallprompt', (ev) => {
      ev.preventDefault();
      estado.promptInstalar = ev;
      el.instalarTexto.textContent = 'Acesse direto da tela inicial e envie arquivos pela opção Compartilhar da galeria.';
      el.btnInstalar.hidden = false;
      el.cartaoInstalar.hidden = false;
    });
    window.addEventListener('appinstalled', () => { el.cartaoInstalar.hidden = true; });
  }

  el.btnInstalar.addEventListener('click', async () => {
    const p = estado.promptInstalar;
    if (!p) return;
    estado.promptInstalar = null;
    p.prompt();
    try { await p.userChoice; } catch { /* ignorado */ }
    el.cartaoInstalar.hidden = true;
  });
  el.btnFecharInstalar.addEventListener('click', () => {
    gravarArmazenado(CHAVE_SEM_INSTALAR, '1');
    el.cartaoInstalar.hidden = true;
  });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('sw.js', { scope: './' }).catch(() => {});
    });
  }

  iniciar();
})();
