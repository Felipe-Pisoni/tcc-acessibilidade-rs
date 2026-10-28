import {Gatherer} from '../node_modules/lighthouse/core/index.js';

function contarDom(antes, textoInicioChars) {
  function descendentes(raiz) {
    let total = 0;
    const pendentes = [raiz];
    if (raiz.shadowRoot) pendentes.push(raiz.shadowRoot);
    while (pendentes.length) {
      for (const elemento of pendentes.pop().querySelectorAll('*')) {
        total++;
        if (elemento.shadowRoot) pendentes.push(elemento.shadowRoot);
      }
    }
    return total;
  }

  // Recorta primeiro e soma as células cobertas da grade de coordenadas únicas.
  function areaUniao(retangulos, largura, altura) {
    if (largura <= 0 || altura <= 0) return 0;
    const recortados = retangulos.map(([x1, y1, x2, y2]) => [
      Math.max(0, x1), Math.max(0, y1), Math.min(largura, x2), Math.min(altura, y2),
    ]).filter(([x1, y1, x2, y2]) => x2 > x1 && y2 > y1);
    const xs = [...new Set(recortados.flatMap(r => [r[0], r[2]]))].sort((a, b) => a - b);
    const ys = [...new Set(recortados.flatMap(r => [r[1], r[3]]))].sort((a, b) => a - b);
    let area = 0;
    for (let x = 0; x + 1 < xs.length; x++) {
      for (let y = 0; y + 1 < ys.length; y++) {
        if (recortados.some(([x1, y1, x2, y2]) =>
          x1 <= xs[x] && xs[x + 1] <= x2 && y1 <= ys[y] && ys[y + 1] <= y2)) {
          area += (xs[x + 1] - xs[x]) * (ys[y + 1] - ys[y]);
        }
      }
    }
    return area / (largura * altura);
  }

  const frames = [...document.querySelectorAll('iframe, frame')];
  const hosts = new Set();
  const retangulos = [];
  for (const frame of frames) {
    const src = frame.getAttribute('src');
    if (src) {
      try {
        const host = new URL(src, document.baseURI).hostname;
        if (host) hosts.add(host.toWellFormed());
      } catch {
        // Um src inválido não impede a contagem dos demais frames.
      }
    }
    const retangulo = frame.getBoundingClientRect();
    if (retangulo.width > 0 && retangulo.height > 0 &&
        getComputedStyle(frame).visibility !== 'hidden') {
      retangulos.push([
        retangulo.left + scrollX, retangulo.top + scrollY,
        retangulo.right + scrollX, retangulo.bottom + scrollY,
      ]);
    }
  }

  const body = document.body?.localName === 'body' ? document.body : null;
  const texto = body?.innerText ?? '';
  const pontos = Array.from(texto);
  const raiz = document.documentElement;
  const resultado = {
    body: body ? descendentes(body) : null,
    documento: document.querySelectorAll('*').length,
    iframes: frames.length,
    hosts_iframe: [...hosts].sort(),
    area_iframes_viewport: areaUniao(retangulos, innerWidth, innerHeight),
    area_iframes_documento: areaUniao(retangulos, raiz.scrollWidth, raiz.scrollHeight),
    titulo: document.title.toWellFormed(),
    url: location.href.toWellFormed(),
    t: Date.now(),
    texto_tamanho: pontos.length,
  };
  if (antes) resultado.texto_inicio = pontos.slice(0, textoInicioChars).join('').toWellFormed();
  return resultado;
}

export default class ContagemDom extends Gatherer {
  meta = {supportedModes: ['navigation']};

  constructor(antes = true) {
    super();
    this.antes = antes;
  }

  getArtifact(contexto) {
    const valor = process.env.TCC_TEXTO_INICIO_CHARS;
    const limite = Number(valor);
    if (!valor || !/^\d+$/.test(valor) || !Number.isSafeInteger(limite) || limite <= 0) {
      throw new Error('TCC_TEXTO_INICIO_CHARS ausente ou inválida');
    }
    return contexto.driver.executionContext.evaluate(contarDom, {
      args: [this.antes, limite],
      useIsolation: true,
    });
  }
}
