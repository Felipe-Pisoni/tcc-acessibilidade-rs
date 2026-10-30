# Acessibilidade dos portais municipais do RS — coleta

Pipeline de coleta usado no TCC de Engenharia de Software (UNIJUÍ) sobre a acessibilidade das páginas iniciais dos portais oficiais das prefeituras dos 497 municípios do Rio Grande do Sul. Ele descobre o portal de cada município, executa o Lighthouse (categoria accessibility) com contagem do DOM na mesma navegação, guarda o JSON bruto de cada execução e gera tabelas para análise.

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

## Onde fica cada arquivo

| Caminho | Conteúdo | No git |
|---|---|---|
| `data/municipios.csv` | código IBGE, nome e nome normalizado dos 497 municípios | sim |
| `data/sondagens.csv` | cada tentativa da descoberta (consolidação dos arquivos por município) | sim |
| `data/portais.csv` | portal de cada município, status e motivo | sim |
| `data/revisao_manual.csv` | decisões da revisão manual | sim |
| `data/piloto.csv` | municípios do piloto | sim |
| `data/manifest.csv` | uma linha por execução do Lighthouse (versões, User-Agent, flags, resultado, hashes) | sim |
| `data/mappings/` | regras executadas, inventário de cobertura e mapeamento WCAG (e eMAG) | sim |
| `data/fontes/` | respostas brutas do IBGE, do Wikidata e do SIDRA | não |
| `data/raw/descoberta/<ibge>/` | sondagens por município e HTML das respostas (gzip) | não |
| `data/raw/<fase>/<ibge>/` | JSON completo de cada execução (`<timestamp>_run<r>_t<t>.json`) e pacote do axe (`..._axe.json.gz`) | não |
| `data/processed/` | tabelas de análise (CSV e Parquet), fila de revisão, indícios e relatório do piloto | não |

Os dados brutos não vão para o git por causa do tamanho. Ao fim do censo, eles serão publicados como pacote datado, com checksums.

## Abrir os CSV no Excel

Os CSV estão em UTF-8, com vírgula como separador. No Excel, use **Dados → De Texto/CSV**, escolha a origem **65001: Unicode (UTF-8)** e o delimitador **Vírgula**. Abrir o arquivo com duplo clique costuma corromper os acentos e juntar as colunas.

## Testes

```powershell
.venv\Scripts\python.exe -m pytest tests -m "not rede and not integracao"   # unitários
.venv\Scripts\python.exe -m pytest tests -m integracao                      # com Chrome e servidores locais
.venv\Scripts\python.exe -m pytest tests -m rede                            # com IBGE e SIDRA reais
```
