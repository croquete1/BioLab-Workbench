# Demonstração portátil — entrega A1

Esta entrega reúne o painel fictício existente num ZIP autónomo, para abrir localmente sem servidor, Python no computador de destino, ou motores científicos. O gerador necessita de um checkout do projeto e Python; não requer pacotes externos. Não é uma release instalável, uma interface científica 3D ou um laboratório funcional.

## Gerar e utilizar

Linux ou Windows cmd.exe, na raiz do checkout:

```sh
python scripts/demo_package.py > biolab-demo.zip
```

Em PowerShell, usar a redireção binária de cmd.exe:

```powershell
cmd /c "python scripts\demo_package.py > biolab-demo.zip"
```

Confirmar código de saída 0 antes de extrair. A redireção pode criar um ficheiro vazio ou parcial em caso de falha; não o consumir. Extrair os quatro ficheiros para um diretório escolhido pelo operador e abrir painel.html no navegador local. Não adicionar o ZIP gerado ao Git. Não é necessária rede.

## Conteúdo e integridade

| Membro | Função |
|---|---|
| painel.html | Demonstração HTML estática com fixtures próprias, sem significado biológico |
| LEIA-ME.txt | Instruções e limitações |
| LICENSE.txt | Licença do código original, normalizada para UTF-8/LF |
| SHA256SUMS | SHA-256 dos três membros anteriores, ordenados por nome |

O pacote é gerado integralmente em memória antes de escrever stdout. Os nomes são fixos, a compressão é desativada, o timestamp e os atributos ZIP são fixos. Não inclui módulos executáveis, datasets, pesos, resultados científicos, caminhos da máquina ou ficheiros do utilizador. Os mesmos bytes de origem devem produzir o mesmo ZIP; o teste compara a geração repetida e o processo real. A identidade byte a byte entre plataformas diferentes requer comparação dos hashes efetivamente medidos, não apenas aprovação isolada do CI.

Após extração, em Linux: `sha256sum -c SHA256SUMS`. Em Windows, `Get-FileHash -Algorithm SHA256` sobre cada um dos três ficheiros e comparação com SHA256SUMS. Os hashes não certificam origem, revisão ou autenticidade. Não se trata de assinatura digital ou SBOM.

## Provas e limites

`python -m unittest discover -s tests -p test_demo_package.py -v`

Os testes verificam membros exatos, hashes, bytes reproduzíveis, extração em diretório descartável, execução direta e como módulo, e rejeição de falhas de preparação. A extração não equivale a prova de abertura real no browser Windows ou tecnologias assistivas. O CI existente executa os testes em Windows e Ubuntu. Não se publica uma release automaticamente.

Preparação F06.3/F09.3/F12.2: o pacote não fecha esses critérios. Faltam aplicação real, experiência autorizada integrada, validação assistiva, instalação/desinstalação, SBOM, revisão de dependências e aceitação científica independente. Consultar ROADMAP.md e STATUS.md.
