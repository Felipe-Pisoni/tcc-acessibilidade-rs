# Protocolo de coleta

Este documento registra como os dados da pesquisa foram coletados: as fontes, as decisões e suas justificativas, as regras de cálculo e as limitações. Ele acompanha o código deste repositório, que é parte da metodologia. O artigo resume esses procedimentos na seção Metodologia; os detalhes de execução e de implementação ficam aqui. Os dados que ficam fora do git (brutos, fontes externas e tabelas derivadas) estão nos pacotes de dados da versão `censo-2026-10-29`, descritos no README.

## 1. Objeto e delimitação

O estudo observa as **páginas iniciais** dos portais oficiais das prefeituras dos **497 municípios** do Rio Grande do Sul. Ele mede as violações de critérios WCAG 2.x (níveis A e AA) que as auditorias automatizadas do Lighthouse 13.5.0 conseguem detectar.

Três delimitações decorrem dessa escolha:

- **Detecção automática não é conformidade.** Ferramentas automáticas verificam só parte dos critérios, e só parte de cada critério (por exemplo, que um `alt` existe, mas não que ele descreve a imagem). Os resultados são "problemas detectados pela ferramenta", nunca "o portal não cumpre a WCAG".
- **O eMAG não é avaliado diretamente.** Nesta versão, as violações WCAG detectadas não foram relacionadas às recomendações do eMAG 3.1: `data/mappings/emag_wcag.csv` ficou só com o cabeçalho. Essa relação, assim como uma avaliação pelo ASES, fica como trabalho futuro.
- **Só a página inicial.** As conclusões não se estendem ao portal inteiro nem aos serviços online.

## 2. Universo e fontes externas

| Dado | Fonte | Retrato |
|---|---|---|
| Municípios | API de localidades do IBGE, `servicodados.ibge.gov.br/api/v1/localidades/estados/43/municipios` | `data/fontes/ibge_municipios_<data>.json`; exatamente 497 municípios, senão erro |
| Sites oficiais (semente) | Wikidata, propriedade P856 pelo código IBGE (P1585) | consulta única, `data/fontes/wikidata_p856_<data>.csv`, reutilizada em todas as sondagens |
| População | Censo 2022, SIDRA/IBGE, tabela 4709, variável 93 ("População residente"), período 2022, municípios do RS (`N6[N3[43]]`) | `data/fontes/ibge_populacao_2022_<data>.json`; 497 municípios, senão a resposta é guardada como `.invalido.json` |

Os municípios são identificados sempre pelo código IBGE de 7 dígitos, o que permite cruzar os resultados com outros indicadores do IBGE.

Na consulta de 28/10/2026, o Wikidata trouxe um site para cada um dos 497 municípios. Parte desses endereços estava desatualizada, e em 53 municípios o endereço estava num domínio `.com.br`, fora do domínio governamental; por isso a descoberta gera também candidatos em `rs.gov.br` (§3).

## 3. Descoberta dos portais

**Candidatos.** Para cada município, os candidatos são:
- as URLs do Wikidata (todas, quando há mais de uma);
- endereços gerados a partir do nome normalizado — junto (`santamaria`), com hífen (`santa-maria`) e sem preposições (`santanalivramento`) —, em `<rótulo>.rs.gov.br` e `www.<rótulo>.rs.gov.br`.

**Sondagem.**
- **DNS e GET:** primeiro o DNS; depois, só para os hosts que resolvem, um GET em `https://` que segue até 10 redirecionamentos.
- **Tempos e intervalo:** 10 s para conectar e 20 s para ler, com 2 s entre requisições.
- **Fallback para http:** se o https falhar por conexão ou timeout, tenta `http://`; as duas tentativas são registradas.
- **Destino privado:** redirecionamento para endereço de loopback, rede privada ou reservado é interrompido (`destino_privado`).
- **TLS:** cada tentativa registra o estado: `valido`, `invalido` (certificado não verificável; o conteúdo é obtido sem verificação), `obsoleto` (o handshake falha mesmo sem verificação), `nao_https` ou `sem_conexao`.
- **Decodificação do HTML:** nesta precedência: BOM, charset do cabeçalho HTTP, `<meta charset>` e detecção automática.

**Identidade do portal.** Uma página é aceita como portal da prefeitura se, ao mesmo tempo:
- respondeu HTTP 200 com HTML;
- tem o nome do município no título ou o host é uma variante gerada `*.rs.gov.br` do nome. O nome é comparado por palavra inteira, como nome **máximo**: "Prefeitura de Estrela Velha" não vale para Estrela;
- menciona "prefeitura" ou "município";
- não é da Câmara (verificado só no título e no host, porque o link para a Câmara no rodapé é comum);
- não é página de erro, manutenção, bloqueio ou domínio estacionado. No título esses padrões valem sempre; no texto, só em páginas curtas (menos de 1 000 caracteres), para não confundir uma notícia sobre "manutenção" com uma página em manutenção.

**Classificação.**
- **`auto`:** a identidade foi confirmada, e todos os candidatos aprovados levam ao mesmo host.
- **`manual`:** algum candidato respondeu, mas a identidade não se confirmou, ou houve hosts diferentes, ou o domínio é de terceiro (fora de `*.rs.gov.br`, dos sites do Wikidata e de `prefeitura.poa.br`).
- **`inconclusivo`:** nada respondeu. Esses municípios são sondados de novo até completar três sondagens, cada uma ao menos 12 h depois da anterior; só então vão para revisão.
- **`sem_site`:** só por decisão da revisão manual. Um "sem site" falso contaminaria uma métrica do trabalho.

**Critérios da revisão manual.** Cada caso da fila é aberto no navegador, e a decisão registra a URL que o próprio município entrega como página inicial:
- **Plataforma de terceiro:** quando o domínio oficial leva a uma plataforma de terceiro (por exemplo, `*.atende.net`), essa página é o portal oficial.
- **Meta refresh:** quando o domínio oficial só redireciona por meta refresh, a página inicial é o destino.
- **Dois domínios:** quando o mesmo site responde em dois domínios, vale o `*.rs.gov.br`.
- **https:** quando a mesma página responde em `https://` com certificado válido, vale o https, como na classificação automática.
- **Endereço final:** a URL registrada é a do fim dos redirecionamentos HTTP.
- **Conferido à mão:** quando a sonda não consegue ler a página (desafio anti-bot, resposta sem `Content-Type`) mas o portal é confirmado no navegador, a decisão `confirmado` registra a URL. O município entra na coleta, e o que o Lighthouse receber (portal, bloqueio ou erro) fica registrado em cada execução.
- **Inconclusivos com portal achado em outro endereço** são resolvidos pela revisão sem esperar a terceira sondagem, que só repetiria os endereços errados; `sem_site` continua exigindo as três sondagens.

**Registro.**
- As sondagens de cada município são gravadas de uma vez só (arquivo temporário e substituição atômica): uma interrupção não deixa registro parcial.
- O HTML de cada resposta é guardado comprimido, endereçado pelo conteúdo.
- A revisão manual fica num arquivo próprio, escrito só na revisão, nunca pelo código.
- A coleta usa uma cópia de `portais.csv` congelada no início de cada fase. O SHA-256 dessa cópia vai para cada linha do manifesto.

## 4. Ferramenta e ambiente

- **Versões fixas:** Lighthouse **13.5.0** (versão exata, com `package-lock.json`), axe-core **4.14.0** (pelo lock), Chrome for Testing **156.0.8078.73** (baixado para o projeto, em vez do Chrome do sistema, que se atualiza sozinho) e Python com dependências em versões exatas (`requirements.lock`).
- **Prova de configuração:** cada execução registra as versões efetivas, o User-Agent e o SHA-256 dos arquivos de configuração. Isso permite provar que duas execuções usaram exatamente as mesmas regras.
- **Ambiente desktop:** Chrome sem interface gráfica (`--headless=new`), viewport 1350×940, escala 1, User-Agent desktop do próprio Lighthouse, sem throttling (a categoria de acessibilidade não o usa). Justificativa:
  1. no desktop, o menu e a navegação completos ficam visíveis; no celular eles costumam ficar recolhidos, e o axe não avalia conteúdo oculto, o que subestimaria problemas de navegação;
  2. uma viewport única e fixa favorece a reprodutibilidade;
  3. permite comparação metodológica com estudos anteriores.

  Como o acesso no Brasil é majoritariamente por celular, "só desktop" é uma limitação declarada (§11).
- **Identificação:** a descoberta se identifica no User-Agent, com um contato institucional. A coleta usa o User-Agent desktop padrão do Lighthouse, sem contato, para que o site não responda de forma diferente ao avaliador.
- **robots.txt:** não é consultado para decidir o acesso. A coleta busca uma única página pública (a inicial), o equivalente a uma visita, sem seguir links, de forma sequencial e com intervalo entre requisições.

## 5. Coleta

**Rodadas intercaladas.** A rodada r avalia todos os municípios antes da rodada r+1, em ordem embaralhada com semente registrada (`semente + r`). Assim, nenhum município é sempre avaliado no mesmo horário.

**Execução.**
- **Uma página por vez,** com 10 s entre execuções.
- **Limites de tempo:** até 45 s de espera pela carga e 150 s por processo. O processo e todos os filhos são encerrados em timeout, Ctrl+C ou qualquer erro.
- **Perfil limpo:** cada execução usa um perfil temporário próprio e é sempre uma primeira visita, sem interação (o banner de cookies aparece como o cidadão vê).
- **Certificados:** todas as execuções usam `--ignore-certificate-errors`, de forma uniforme. A validade original do certificado é registrada.

**Tentativas.**
- **Limite:** até 3 tentativas contadas por município e rodada, somando todas as sessões, com esperas de 60 s e 180 s.
- **Bloqueio por excesso de acessos:** uma resposta 429 ou 503 pausa aquele host por 10 min.
- **Interrupções da máquina não contam:** interrupção, suspensão e arquivo corrompido não consomem tentativa.
- **Suspensão:** é impedida durante a coleta e, se ocorrer, a execução é descartada (`SUSPENSAO`).
- **Reposição:** município com menos execuções válidas que o necessário ao fim das rodadas recebe até duas rodadas extras.

**Critério de sucesso.** A avaliação segue esta ordem, e a primeira condição que falha define o resultado:
1. `SUSPENSAO`;
2. `TIMEOUT`;
3. sem relatório;
4. erro do Lighthouse (`HTTP_429`, `HTTP_503` ou o código do erro);
5. código de saída diferente de zero;
6. score nulo;
7. pacote do axe inválido;
8. página que não é o portal esperado (`divergente`: outro host, erro, manutenção, bloqueio ou CAPTCHA);
9. `sucesso`.

Páginas de erro, manutenção e bloqueio nunca contam como portal avaliado.

**Retomada.** Cada execução é uma transação, e a linha no manifesto é o ponto de confirmação:
1. pasta de trabalho com o registro de início;
2. Lighthouse;
3. registro do desfecho do processo;
4. pacote do axe;
5. arquivos movidos para os nomes finais;
6. linha no manifesto;
7. limpeza.

Na partida seguinte, uma reconciliação classifica cada execução interrompida:
- **registrável:** o desfecho do processo é conhecido e reavaliado pela mesma função;
- **incompleta:** o Lighthouse foi interrompido;
- **corrompida.**

Nenhuma execução válida é repetida, e nenhum identificador se repete.

**Registro do censo.** O censo foi coletado em 29/10/2026, das 2h25 às 15h01 (horário de Brasília), com três repetições por município. Foram cinco rodadas, três regulares e duas de reposição, e 1 532 execuções: 1 482 com sucesso, 30 divergentes e 20 com falha. O horário, a rodada, a tentativa e o desfecho de cada execução estão em `data/manifest.csv`.

## 6. Contagem do DOM e densidade

**Mesma navegação.** Um coletor próprio, dentro do Lighthouse, conta os elementos na mesma navegação que o axe avalia, **antes** e **depois** da execução do axe. O executor do Lighthouse roda os coletores em sequência, na ordem configurada.

**O que é contado.**
- **Denominador da densidade** (`body`, da contagem de antes): elementos descendentes de `<body>`, incluindo shadow roots abertos e excluindo shadow roots fechados e o conteúdo de iframes. Em página de frames (`<frameset>`), o valor é nulo.
- **Controle:** o total de elementos do documento e a contagem de depois.

**Iframes.** O axe do Lighthouse não avalia o conteúdo de iframes, então numerador e denominador excluem esse conteúdo, e a densidade não infla. O risco é o oposto: um portal cujo conteúdo principal esteja em iframe parece "limpo". Por isso a contagem mede:
- a área da tela inicial coberta por iframes, pela união dos retângulos, sem contar duas vezes a área sobreposta;
- a mesma área em relação ao documento inteiro.

**Marcações.**
- `dom_instavel`: o DOM mudou mais de 5% durante a avaliação.
- `iframe_dominante`: iframes cobrem 50% ou mais da tela inicial.

Os dois limiares são **convenções operacionais**, fixadas antes do piloto. Eles não vêm da WCAG, da literatura nem dos dados. As marcações não excluem execuções. A análise reporta também os limiares de sensibilidade 0,02, 0,05 e 0,10 (DOM) e 0,25, 0,50 e 0,75 (iframe).

## 7. Cobertura das regras do axe

Fatos conferidos no código do Lighthouse 13.5.0 e do axe-core 4.14.0:

- **Subconjunto do axe.** O Lighthouse executa o axe com as tags `wcag2a` e `wcag2aa`, liga algumas regras explicitamente (por exemplo `target-size`, `heading-order` e `identical-links-same-purpose`) e **desliga 16 regras**: `area-alt`, `aria-braille-equivalent`, `aria-roledescription`, `audio-caption`, `blink`, `duplicate-id`, `frame-focusable-content`, `frame-title-unique`, `marquee`, `nested-interactive`, `no-autoplay-audio`, `role-img-alt`, `scrollable-region-focusable`, `server-side-image-map`, `summary-name` e `aria-tab-name`. Várias delas são de nível A.
- **Regras executadas.** São 66, de 105, listadas em `data/mappings/regras_executadas_esperadas.json`. A lista foi fixada antes do piloto e é conferida no início de cada sessão de coleta, que aborta se ela divergir. Cada execução registra se o conjunto bate (`cobertura_ok`).
- **Resultados "a revisar" cortados.** Os resultados `incomplete` (que precisam de revisão humana) vêm cortados a 1 elemento por regra. Na análise, eles aparecem só como regra sinalizada para revisão manual, nunca como contagem.
- **Elementos com falha completos.** As auditorias que falham trazem todos os elementos afetados e o impacto do axe.
- **Score ≠ conformidade.** O score do Lighthouse não equivale a conformidade: os pesos incluem boas práticas (`heading-order` pesa 3) e um critério da WCAG 2.2 (`target-size` pesa 7), e a regra AAA tem peso 0. Os pesos são lidos de cada relatório, nunca fixados no código.
- **Mapeamento WCAG.** `data/mappings/auditoria_wcag.csv` relaciona cada auditoria a seus critérios (relação muitos-para-muitos). A contagem de elementos nunca é somada por critério, para não duplicar elementos de regras ligadas a mais de um critério.

## 8. Agregação das execuções

Para cada município e auditoria, sobre as execuções válidas (com menos de 2, o município fica insuficiente), a ordem de avaliação é:

1. se alguma execução é manual → `manual`;
2. se não há execução aplicável nem "não aplicável" → `error`;
3. se "não aplicável" é maioria → `not_applicable`;
4. se há empate entre aplicáveis e "não aplicáveis" → `instavel`;
5. senão, pela maioria das aplicáveis: `fail` ou `pass`; empate → `instavel`.

O número de elementos é a mediana entre as execuções aplicáveis (passar conta 0). Para que nenhuma falha suma do agregado, cada linha também registra se houve falha em alguma execução (`falha_observada`) e com que frequência (`frequencia_falha`). Por exemplo, com 6 "não aplicável" e 4 falhas, o status é `not_applicable`, mas a frequência de falha é 0,4.

## 9. Número de repetições do censo

O piloto (10 municípios × 10 execuções) decide quantas repetições o censo usa, por uma regra fixada antes de ver os dados:

1. **Municípios e pares.** Entram os municípios com 10 execuções válidas. Contam os pares município × auditoria com ao menos uma falha nas 10, definidos antes da partição.
2. **Partições.** Para cada uma das 252 escolhas de uma referência de 5 execuções, as outras 5 formam o grupo de teste: R = 5 usa o grupo inteiro, e R = 3 usa cada um dos 10 trios do grupo. R = 3 e R = 5 são sempre comparados com a mesma referência, e o grupo testado nunca tem execução em comum com ela.
3. **Concordância (a):** fração das comparações em que o status agregado do grupo de teste é igual ao da referência.
4. **Diferença (b):** mediana, entre os pares, da média de `|t − c| / max(t, c, 10)` sobre o número de elementos.
5. **Decisão.** R passa se (a) ≥ 0,95 e (b) ≤ 0,10. O censo usa o menor R que passa; se nenhum passar, ou se menos de 8 municípios tiverem 10 execuções válidas, usa 10.

**Por que 2 520 comparações para R = 3, e não 120.** Comparar cada trio com as 7 execuções restantes daria 120 comparações, mas com referências de tamanhos diferentes para R = 3 (7) e R = 5 (5). Referências de tamanhos diferentes têm ruído diferente, e a comparação entre R = 3 e R = 5 deixaria de ser justa. Com a referência fixa de 5, as 2 520 = C(10,5) × C(5,3) comparações percorrem todos os pares disjuntos de trio e referência.

**Por que o piso.** `d ≤ 0,10` equivale a "diferença de até 10% do maior valor ou de até 1 elemento". Sem o piso, 1 contra 2 elementos daria 100%, e o critério mediria o tamanho da página, não a estabilidade. Exemplos: 1 contra 2 dá 0,1 (passa); 10 contra 12 dá 0,167 (não passa).

**Natureza dos limiares.** As contas usam aritmética exata, para que um valor exatamente no limite passe. Os limiares são critérios operacionais de estabilidade definidos para este trabalho, não níveis de confiança estatística: as comparações compartilham execuções. Comparar com uma referência de 5 execuções é conservador e favorece mais repetições, não menos.

## 10. Indícios de fornecedor e recursos de acessibilidade

Do HTML da página inicial e dos hosts requisitados durante a coleta, são extraídos só indícios brutos, sem inferir o fornecedor:
- `meta generator`;
- crédito no rodapé ("desenvolvido por" e equivalentes, buscado no texto inteiro);
- hosts de scripts e iframes;
- tradutores de Libras (VLibras, Hand Talk, Rybená);
- overlays de acessibilidade (UserWay, accessiBe, EqualWeb, AudioEye).

A identificação de fornecedores, quando houver, será feita por critérios auditáveis na análise.

## 11. Ameaças à validade

**Da ferramenta**
- O Lighthouse cobre só parte do axe, com 16 regras desativadas, várias de nível A.
- O score não equivale a conformidade, porque os pesos misturam boas práticas e versões da WCAG.
- Os resultados que pedem revisão humana são cortados a 1 elemento por regra.
- O conteúdo de iframes não é avaliado; o tamanho do problema é medido pela área.
- O teto da avaliação automática se mantém: os resultados são problemas detectados, não conformidade.

**Do escopo**
- Só a página inicial é avaliada.
- Só desktop, numa viewport fixa de 1350×940.
- O eMAG não entra nesta versão: não houve avaliação pelo ASES nem mapeamento das violações para as recomendações do eMAG.
- Os resultados são um retrato datado.

**Da medição do DOM**
- A contagem do DOM é aproximada: não inclui o `<head>`, iframes nem shadow roots fechados.
- O DOM pode mudar durante a avaliação (`dom_instavel`).

**Do protocolo**
- Os certificados são ignorados de forma uniforme.
- Portais com TLS obsoleto ficam inacessíveis ao Chrome.
- Alguns municípios podem ficar abaixo do número de execuções válidas mesmo com reposição.
- A avaliação é sempre de primeira visita, sem interação.

**Da identificação dos portais**
- O Wikidata é só semente e pode estar defasado.
- A heurística de identidade é complementada por revisão humana.
- A sonda da descoberta não segue meta refresh nem executa JavaScript, não tenta variantes de domínio com prefixo (como `pm`) e o filtro de Câmara também pega municípios com "Câmara" no nome; esses casos caem na revisão manual.
- Portais que barram navegadores automatizados (por exemplo, o desafio anti-bot do Anubis) são registrados como bloqueados, nunca contornados; a página de desafio nunca conta como portal avaliado.
- Um portal fora do ar durante a coleta (por exemplo, hospedagem suspensa) conta como indisponível, não como município sem site.

## 12. Versões e registro por execução

| Componente | Versão |
|---|---|
| Lighthouse | 13.5.0 |
| axe-core | 4.14.0 |
| Chrome for Testing | 156.0.8078.73 |
| Node.js | 24.18 |
| Python | 3.14.6 |

Cada linha de `data/manifest.csv` registra as versões efetivas, o User-Agent, as flags, os hashes da configuração, dos arquivos e da cópia congelada dos portais, a semente da rodada e o estado TLS. As versões efetivas foram conferidas no manifesto depois do piloto e do censo: todas as execuções com sucesso ou divergência registram o Lighthouse 13.5.0, o axe-core 4.14.0 e o Chrome 156 (o User-Agent informa 156.0.0.0, porque o Chrome reduz a versão nele); nas execuções com falha, esses campos podem ficar vazios.

## 13. Inspeção da subamostra

A inspeção compara a avaliação automatizada com a verificação de uma subamostra de páginas. Ela foi feita em 29/10/2026, e o registro, com uma linha por página, está em `data/inspecao_manual.csv`.

**Sorteio.** A subamostra tem 12 páginas (`analise.subamostra_manual`): 4 por tercil da nota, entre os municípios analisados. O sorteio usa a semente da análise e só é aceito se trouxer ao menos 2 portais da plataforma atende.net e 2 com tradutor de Libras; caso contrário, a semente é incrementada e o sorteio se repete, até 101 tentativas. A semente usada fica em `subamostra_manual.csv`, nas saídas da análise.

**Acesso.** Cada página é aberta primeiro num navegador comum, sem ignorar erros de certificado, para registrar se o cidadão chega ao portal (`abre_no_navegador` e `observacao_acesso`).

**Roteiro.** As páginas que abrem passam pelo mesmo roteiro, aplicado com o Chrome for Testing da coleta controlado por script:
- **Teclado:** as 15 primeiras tabulações, observando o indicador de foco, a ordem e a existência de link de salto.
- **Estrutura para leitor de tela:** título, idioma, títulos de seção, regiões e nomes acessíveis de links, botões e imagens, lidos do DOM e dos atributos ARIA.
- **Contraste:** razão de contraste calculada nos elementos apontados pela ferramenta.
- **Textos alternativos:** presença e qualidade (descritivo, genérico, repetido ou nome de arquivo).
- **Regras apontadas:** um elemento de exemplo de cada regra WCAG violada na página, para confirmar ou não o problema.
- **Ampliação:** exibição com 675 px de largura, metade da largura usada na coleta, o que equivale a uma ampliação de 200%, observando a rolagem horizontal.
- **Carrosséis:** observação por 9 s, para verificar a troca automática e a existência de controle de pausa.

**Evidências.** As capturas de tela (página inicial, foco nas tabulações e largura reduzida) e o relatório de cada página ficam em `data/raw/inspecao/`, fora do git, como os demais dados brutos, e estão no pacote `data-raw`.

**Limites.**
- Não se usa leitor de tela real: a estrutura é examinada como o navegador a expõe.
- Quando o servidor recusa o navegador controlado por script, o bloqueio não é contornado, e a página é verificada manualmente, só quanto à navegação por teclado. A coluna `forma_de_inspecao` registra como cada página foi inspecionada.
- A inspeção é uma verificação qualitativa, e não uma estimativa da taxa de falsos positivos ou de barreiras não detectadas no censo.
