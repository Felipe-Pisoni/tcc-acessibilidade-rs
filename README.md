# Acessibilidade dos portais municipais do RS — coleta

Pipeline de coleta usado no TCC de Engenharia de Software (UNIJUÍ) sobre a acessibilidade das páginas iniciais dos portais oficiais das prefeituras dos 497 municípios do Rio Grande do Sul. Ele descobre o portal de cada município, executa o Lighthouse (categoria accessibility) com contagem do DOM na mesma navegação, guarda o JSON bruto de cada execução, gera tabelas para análise e produz as medidas, associações, figuras e tabelas usadas no artigo.

O protocolo metodológico (decisões, regras e limitações) está em [`docs/protocolo-coleta.md`](docs/protocolo-coleta.md).

## Requisitos

- Windows 10 ou 11, com PowerShell
- Python 3.14 (ou 3.13), pelo lançador `py`
- Node.js 24.18 ou superior (o Lighthouse 13.5.0 exige Node ≥ 22.19)
- Git
- Acesso à internet (IBGE, Wikidata, portais municipais e download do Chrome for Testing)

## Preparar o ambiente do zero

Num clone limpo, na raiz do repositório:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/preparar-ambiente.ps1
```

O script, que pode ser executado de novo sem efeitos colaterais:

1. cria o ambiente virtual `.venv` (Python 3.14; recorre ao 3.13 se faltar alguma dependência);
2. instala as dependências Python com as versões exatas de `requirements.lock` e o pacote local `tcc_a11y`;
3. instala as dependências Node com `npm ci`, pelas versões exatas de `package-lock.json`;
4. baixa o Chrome for Testing na versão fixada em `config.yaml` (`lighthouse.chrome_versao`) para `.cache/chrome/`;
5. confere as versões efetivas do Lighthouse, do axe-core e do Chrome;
6. roda o teste de integração do ambiente.

Para conferir as versões depois: `.venv\Scripts\python.exe -m tcc_a11y ambiente --conferir`.

Toda a configuração (intervalos, limites, tentativas, listas de padrões, limiares) está em `config.yaml`. Os comandos abaixo são executados sempre a partir da raiz do repositório.

## Executar a coleta

Os comandos usam `python -m tcc_a11y <subcomando>`, com o Python do `.venv`.

### 1. Municípios e descoberta dos portais

```powershell
.venv\Scripts\python.exe -m tcc_a11y municipios            # 497 municípios do IBGE
.venv\Scripts\python.exe -m tcc_a11y descobrir             # sonda os candidatos a portal
.venv\Scripts\python.exe -m tcc_a11y portais               # classifica e gera a fila de revisão
```

Os municípios `inconclusivo` (nenhum candidato respondeu) são sondados de novo, no mínimo 12 h depois da sondagem anterior, até três sondagens no total:

```powershell
.venv\Scripts\python.exe -m tcc_a11y descobrir --ressondar
.venv\Scripts\python.exe -m tcc_a11y portais
```

Se o código de identificação ou de decodificação mudar, `descobrir --reavaliar` recalcula título e identidade de todas as sondagens a partir do HTML já salvo, sem acessar a rede, e regera os portais e a fila de revisão.

### 2. Revisão manual

Os casos duvidosos ficam em `data/processed/revisao_pendente.csv`. As decisões da revisão manual vão para `data/revisao_manual.csv`, que o código nunca altera. O arquivo pode ser salvo pelo Excel: o leitor aceita BOM, `;` como separador e codificação windows-1252, e aponta numa só mensagem todos os problemas encontrados (decisão inválida, URL sem `http`/`https`, código desconhecido ou repetido). As colunas são:

```
codigo_ibge,decisao,url,observacao,revisado_em
```

- `aceitar`: confirma a URL proposta;
- `url`: informa a URL correta (preencher a coluna `url`);
- `sem_site`: confirma que o município não tem portal.
- `confirmado`: confirma a URL da coluna `url`, conferida no navegador, quando a sonda não consegue ler a página (desafio anti-bot ou resposta sem `Content-Type`); o município entra na coleta sem depender da sonda, e a coleta registra o que cada execução recebeu.

Depois das decisões de `url`, sonde essas URLs e regere os portais:

```powershell
.venv\Scripts\python.exe -m tcc_a11y descobrir --revisadas
.venv\Scripts\python.exe -m tcc_a11y portais
```

### 3. Cobertura das regras e mapeamento WCAG

```powershell
.venv\Scripts\python.exe -m tcc_a11y cobertura --validar   # confere as regras do axe executadas
.venv\Scripts\python.exe -m tcc_a11y mapear                # inventário de regras e mapeamento WCAG
```

### 4. Piloto

```powershell
.venv\Scripts\python.exe -m tcc_a11y indicios
.venv\Scripts\python.exe -m tcc_a11y piloto-candidatos      # candidatos por quintil de população
# os 10 municípios do piloto são escolhidos em data/piloto.csv
.venv\Scripts\python.exe -m tcc_a11y piloto-validar
.venv\Scripts\python.exe -m tcc_a11y coletar --piloto
.venv\Scripts\python.exe -m tcc_a11y extrair --fase piloto
.venv\Scripts\python.exe -m tcc_a11y agregar --fase piloto
.venv\Scripts\python.exe -m tcc_a11y piloto-relatorio       # inclui o número de repetições do censo
```

`data/piloto.csv` tem as colunas `codigo_ibge,quintil_populacao,populacao,justificativa`.

### 5. Censo

Grave em `coleta.repeticoes_censo` (`config.yaml`) o número de repetições indicado pelo relatório do piloto. Então:

```powershell
.venv\Scripts\python.exe -m tcc_a11y coletar --censo
.venv\Scripts\python.exe -m tcc_a11y extrair --fase censo
.venv\Scripts\python.exe -m tcc_a11y agregar --fase censo
```

A coleta pode ser interrompida (Ctrl+C, queda de energia) e retomada com o mesmo comando: ela continua de onde parou, sem repetir execução válida. Cada execução imprime uma linha de progresso. Durante a coleta:

- o Windows é impedido de suspender por ociosidade; mantenha a máquina na tomada e pause o Windows Update;
- só uma coleta roda por vez: uma segunda instância de `coletar` aborta com mensagem;
- não abra `data/manifest.csv` no Excel, que trava o arquivo e impede a gravação; para consultar, copie o arquivo antes.

O piloto e o censo só começam com a fila de revisão vazia e sem municípios `inconclusivo`.

### 6. Variáveis municipais e análise

A análise usa três variáveis municipais: a população do Censo 2022 (baixada pelo próprio código, da API de agregados do IBGE), a receita corrente per capita de 2024 (Siconfi, DCA) e o Idese 2024. O Idese é baixado manualmente do IdeseVis (https://idesevis.dee.rs.gov.br) e salvo como `data/fontes/base_idese.csv`, conforme `fontes.idese` em `config.yaml`. As bases usadas no artigo estão no pacote `data-fontes` (ver Pacotes de dados).

```powershell
.venv\Scripts\python.exe -m tcc_a11y fontes-receita          # DCA 2024 do Siconfi para os 497 municípios
.venv\Scripts\python.exe -m tcc_a11y analisar --fase censo   # medidas, associações, plataforma, subamostra, figuras e tabelas
```

As saídas vão para `data/processed/censo/analise/` (CSV, `resumo.md`, figuras em PDF e PNG e tabelas em LaTeX). A identificação dos portais da plataforma atende.net, com a evidência de cada um, está em `data/fornecedores.csv`; o registro da inspeção da subamostra, em `data/inspecao_manual.csv`.

## Onde fica cada arquivo

| Caminho | Conteúdo | No git |
|---|---|---|
| `data/municipios.csv` | código IBGE, nome e nome normalizado dos 497 municípios | sim |
| `data/sondagens.csv` | cada tentativa da descoberta (consolidação dos arquivos por município) | sim |
| `data/portais.csv` | portal de cada município, status e motivo | sim |
| `data/revisao_manual.csv` | decisões da revisão manual | sim |
| `data/piloto.csv` | municípios do piloto | sim |
| `data/manifest.csv` | uma linha por execução do Lighthouse (versões, User-Agent, flags, resultado, hashes) | sim |
| `data/mappings/` | regras executadas, inventário de cobertura e mapeamento WCAG (o do eMAG, `emag_wcag.csv`, ficou só com o cabeçalho) | sim |
| `data/fornecedores.csv` | portais identificados na plataforma atende.net, com a evidência | sim |
| `data/inspecao_manual.csv` | registro da inspeção da subamostra (uma linha por página) | sim |
| `data/fontes/` | respostas brutas do IBGE, do Wikidata, do SIDRA e do Siconfi, e a base do Idese | não |
| `data/raw/descoberta/<ibge>/` | sondagens por município e HTML das respostas (gzip) | não |
| `data/raw/<fase>/<ibge>/` | JSON completo de cada execução (`<timestamp>_run<r>_t<t>.json`) e pacote do axe (`..._axe.json.gz`) | não |
| `data/processed/` | tabelas de análise (CSV e Parquet), fila de revisão, indícios e relatório do piloto | não |
| `data/processed/censo/analise/` | saídas da análise: CSV, `resumo.md`, figuras e tabelas | não |

Os arquivos marcados com "não" ficam fora do git por causa do tamanho e estão publicados nos pacotes de dados descritos a seguir.

## Pacotes de dados

Os dados que ficam fora do git estão publicados, com datas e SHA-256, na versão [`censo-2026-10-29`](https://github.com/Felipe-Pisoni/tcc-acessibilidade-rs/releases/tag/censo-2026-10-29) da página de versões (Releases) do repositório:

| Pacote | Conteúdo |
|---|---|
| `censo-2026-10-29_data-raw.zip` | `data/raw/`: sondagens e HTML da descoberta, relatório do Lighthouse e pacote do axe de cada execução do piloto e do censo, e evidências da inspeção da subamostra |
| `censo-2026-10-29_data-fontes.zip` | `data/fontes/`: respostas do IBGE, do Wikidata e do Siconfi e a base do Idese, como foram obtidas em 28 e 29/10/2026 |
| `censo-2026-10-29_data-processed.zip` | `data/processed/`: tabelas extraídas e agregadas, relatório do piloto e saídas da análise usadas no artigo |

`SHA256SUMS.txt`, publicado com os pacotes, traz o SHA-256 de cada um. Cada pacote traz um `LEIA-ME.md` e o SHA-256 de cada arquivo em `data/<pasta>/SHA256SUMS.txt`; os relatórios do Lighthouse e os pacotes do axe também conferem com os hashes registrados em `data/manifest.csv`.

Para usar, extraia os pacotes na raiz de um clone desta versão (`git clone --branch censo-2026-10-29 https://github.com/Felipe-Pisoni/tcc-acessibilidade-rs.git`):

```powershell
Get-FileHash .\censo-2026-10-29_data-raw.zip -Algorithm SHA256    # compare com SHA256SUMS.txt
Expand-Archive .\censo-2026-10-29_data-raw.zip -DestinationPath .
Expand-Archive .\censo-2026-10-29_data-fontes.zip -DestinationPath .
Expand-Archive .\censo-2026-10-29_data-processed.zip -DestinationPath .
```

Com `data/raw/` e `data/fontes/` no lugar, os comandos `descobrir --reavaliar`, `indicios`, `extrair`, `agregar`, `piloto-relatorio` e `analisar` funcionam sem acesso à rede e refazem `data/processed/`. Para obter exatamente as saídas do artigo, rode `analisar` com o `indicios.csv` do pacote `data-processed`, sem gerá-lo de novo: ele foi gerado em 29/10/2026, antes de os 17 últimos portais serem confirmados na revisão manual. Gerado de novo, o arquivo inclui esses municípios, e só mudam as informações de tradutor de Libras e de ferramentas de sobreposição deles: passam a ser 247 os portais com o VLibras, em vez de 243, com as mesmas notas medianas.

Em 30 arquivos HTML da descoberta, o endereço IP da máquina de coleta, que as páginas exibiam ao visitante, foi substituído por `[IP removido]`; a lista está em `data/raw/LEIA-ME.md`. O conteúdo das páginas capturadas (HTML, trechos de código e capturas de tela) pertence aos respectivos portais e está nos pacotes apenas como registro da avaliação, e os arquivos de `data/fontes/` são de terceiros e seguem os termos das fontes originais. Os demais dados seguem a licença de `data/` (CC BY 4.0).

## Abrir os CSV no Excel

Os CSV estão em UTF-8, com vírgula como separador. No Excel, use **Dados → De Texto/CSV**, escolha a origem **65001: Unicode (UTF-8)** e o delimitador **Vírgula**. Abrir o arquivo com duplo clique costuma corromper os acentos e juntar as colunas.

## Testes

```powershell
.venv\Scripts\python.exe -m pytest tests -m "not rede and not integracao"   # unitários
.venv\Scripts\python.exe -m pytest tests -m integracao                      # com Chrome e servidores locais
.venv\Scripts\python.exe -m pytest tests -m rede                            # com IBGE e SIDRA reais
```

## Licença e citação

O código (`src/`, `tests/`, `scripts/`, `lighthouse/` e a configuração) está sob a licença MIT (`LICENSE`). Os dados de `data/` (inventário dos portais, sondagens, decisões da revisão, piloto, manifesto, inspeção, fornecedores e mapeamentos) estão sob a licença Creative Commons Atribuição 4.0 Internacional (`data/LICENSE`) e podem ser reutilizados com atribuição a este trabalho.

A versão usada no artigo é a etiqueta `censo-2026-10-29`. Para citar o trabalho: PISONI, Felipe Augusto. *Acessibilidade web nos portais municipais do Rio Grande do Sul: um censo das páginas iniciais das 497 prefeituras com avaliação automatizada*. Trabalho de Conclusão de Curso (Bacharelado em Engenharia de Software) – Universidade Regional do Noroeste do Estado do Rio Grande do Sul, Santa Rosa, 2026.
