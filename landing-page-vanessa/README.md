# Landing page Vanessa

## Consulta de processos no Comprot

Foi adicionada a ferramenta `scripts/consulta_processos.py` para automatizar a chamada do endpoint oficial `https://comprot.fazenda.gov.br/comprotegov/api/processo` e listar todos os processos associados a um CNPJ.

### Preparar ambiente

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Executar a consulta

```bash
python scripts/consulta_processos.py --cnpj "00.000.000/0001-91" --start-date 2000-01-01 --end-date $(date +%Y-%m-%d)
```

O servico exige um token hCaptcha valido **para cada** chamada. Quando o script solicitar o token:

1. Abra `https://comprot.fazenda.gov.br/comprotegov/site/index.html#ajax/processo-consulta.html` em um navegador.
2. Configure a pesquisa para o mesmo CNPJ, clique em "Pesquisar" e aguarde o modal do hCaptcha.
3. Resolva o desafio e, no console do DevTools, execute `hcaptcha.getResponse()` (ou inspecione o campo oculto `#captcha-response`).
4. Copie o token retornado e cole no terminal.

O script repete o ciclo enquanto existirem paginas adicionais (30 itens por requisicao). O resultado consolidado e salvo em `processos.json` (ou no caminho informado por `--output`).

Caso deseje reutilizar um token ja obtido para a primeira chamada, informe-o via `--captcha-token`. Tokens expiram rapidamente e podem ser rejeitados pelo servidor; basta gerar um novo seguindo o passo a passo acima.
