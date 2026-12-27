# Demonstração portátil — entrega A1

Esta entrega reúne o painel fictício existente num ZIP autónomo, para abrir localmente sem servidor, Python no computador de destino, ou motores científicos. O gerador necessita de um checkout do projeto e Python; não requer pacotes externos. Não é uma release instalável, uma interface científica 3D ou um laboratório funcional.

## Gerar e utilizar

Windows (PowerShell/cmd.exe) ou Linux, na raiz do checkout:

```sh
python -m scripts.demo_package --output biolab-demo.zip
```

Para gerar apenas o painel HTML autónomo:

```sh
python -m scripts.demo_panel --output painel.html
```

Escolher um destino novo numa pasta local estável com suporte a hard links. Ambos os comandos validam e preparam integralmente o resultado antes de publicar; recusam destinos existentes, incluindo ligações simbólicas. Se falhar a escrita ou publicação, verificar a mensagem e o código de saída; não há fallback que sobrescreva ficheiros. Uma interrupção abrupta pode deixar um temporário próprio. Sem `--output`, stdout mantém o contrato anterior; a redireção da shell continua a poder truncar ficheiros antes de o programa arrancar.

Confirmar código de saída 0, verificar a integridade do ZIP antes de extrair e abrir painel.html no navegador local. Não adicionar o ZIP gerado ao Git. Não é necessária rede.

## Conteúdo e integridade

| Membro | Função |
|---|---|
| painel.html | Demonstração HTML estática com fixtures próprias, sem significado biológico |
| LEIA-ME.txt | Instruções e limitações |
| LICENSE.txt | Licença do código original, normalizada para UTF-8/LF |
| SHA256SUMS | SHA-256 dos três membros anteriores, ordenados por nome |

O pacote é gerado integralmente em memória antes de publicar em destino novo ou escrever stdout. Os produtores A1/A2 partilham o formato e o limite de saída de 1 MiB com o verificador. O tamanho físico (incluindo cabeçalhos, nomes, manifesto e registo final) é calculado antes dos hashes e da construção do ZIP; excesso devolve código 2 sem publicar um pacote. Os testes cobrem a fronteira exata e o excesso de um byte. Os nomes são fixos, a compressão é desativada, o timestamp e os atributos ZIP são fixos. Não inclui módulos executáveis, datasets, pesos, resultados científicos, caminhos da máquina ou ficheiros do utilizador. Os mesmos bytes de origem devem produzir o mesmo ZIP; o teste compara a geração repetida e o processo real. A identidade byte a byte entre plataformas diferentes requer comparação dos hashes efetivamente medidos, não apenas aprovação isolada do CI.

Após extração, em Linux: `sha256sum -c SHA256SUMS`. Em Windows, `Get-FileHash -Algorithm SHA256` sobre cada um dos três ficheiros e comparação com SHA256SUMS. Os hashes não certificam origem, revisão ou autenticidade. Não se trata de assinatura digital ou SBOM.

## Provas e limites

`python -m unittest discover -s tests -p test_demo_package.py -v`

Os testes verificam membros exatos, hashes, bytes reproduzíveis, extração em diretório descartável, execução direta e como módulo, rejeição de falhas de preparação e publicação exclusiva de HTML/ZIP por execução direta e módulo, incluindo colisões e limpeza. A prova adicional `python -m unittest discover -s tests -p e2e_demo_browser.py -v` usa o Chrome/Chromium já instalado no runner (ou, na sua ausência, o Microsoft Edge preexistente, também Chromium; o browser usado aparece em A1_BROWSER), gera o ZIP pelo processo real, verifica os hashes, extrai para um diretório descartável e abre o HTML por file://. Exige DOM com cinco regiões e indicadores de demonstração; publica A1_PACKAGE (SO, Python, bytes, SHA-256) e A1_BROWSER. A ausência de browser falha explicitamente. Comparar hashes dos dois jobs do mesmo SHA antes de afirmar igualdade multiplataforma. Esta prova headless não substitui leitor de ecrã nem verificação visual ou isolamento de rede. O CI existente executa os testes em Windows e Ubuntu. Não se publica uma release automaticamente.

Preparação F06.3/F09.3/F12.2: o pacote não fecha esses critérios. Faltam aplicação real, experiência autorizada integrada, validação assistiva, instalação/desinstalação, SBOM, revisão de dependências e aceitação científica independente. Consultar ROADMAP.md e STATUS.md.

## Conferência local de integridade do ZIP

Depois de gerar o pacote, antes de o extrair, executar na raiz do checkout:

```sh
python scripts/package_verify.py demo biolab-demo.zip
```

Substituir o nome pelo ficheiro local a conferir. O código 0 confirma a coerência interna, 2 indica um pacote inválido ou incoerente e 1 uma falha de leitura ou de escrita. O verificador não extrai nem modifica o pacote. Os hashes podem ser recalculados por quem o alterar, por isso não provam autenticidade nem segurança. Usar apenas pacotes próprios ou de origem autorizada.

O verificador é o mesmo dos relatórios de metadados. As regras e os limites completos estão em [METADATA.md](METADATA.md#conferência-local-de-integridade-do-zip).
