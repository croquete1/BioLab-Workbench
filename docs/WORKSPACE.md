# Caderno local de trabalho — F06.3 (preparação)

Abrir [notebook.html](../workbench/notebook.html) diretamente a partir de um checkout local, em Chrome, Chromium ou Edge. Não abrir a vista de código do GitHub. Não é necessário Python, Rust, servidor ou instalação de dependências para utilizar a página.

1. Criar um registo de planeamento de software próprio: título, objetivo/critério de aceitação, notas opcionais e estado.
2. Guardar o registo em memória. Pesquisar ou filtrar o caderno; editar ou remover cada entrada.
3. Exportar JSON e confirmar que o navegador guardou o ficheiro. A exportação não confirma gravação em disco. Uma edição ainda por guardar deve ser guardada ou cancelada antes de exportar.
4. Abrir explicitamente um ficheiro JSON previamente exportado. Escolher antes se pretende substituir ou acrescentar. Ao acrescentar, os registos importados recebem identificadores novos, sem substituir entradas existentes; se exceder os limites, todo o lote é recusado. Não é uma fusão semântica nem deduplicação de títulos. Ambos os modos exigem confirmação quando alteram um caderno em uso.
5. Para alterar estados em lote, pesquisar/filtrar os registos pretendidos, escolher o novo estado e confirmar a quantidade. Apenas registos visíveis com estado diferente são alterados; os restantes são preservados. Uma edição por guardar impede a alteração em lote. O resumo mostra sempre a distribuição do caderno completo, independentemente do filtro.

O contrato v1 aceita até 100 registos, identificadores inteiros únicos positivos e campos fechados. A dimensão máxima UTF-8 é 128 KiB tanto na leitura como na exportação. O conteúdo é apresentado como texto, nunca interpretado como HTML ou como instruções; referências nas notas são texto. O parser JSON do navegador não deteta chaves repetidas no texto de origem; o objeto resultante é validado. Não é um verificador de evidência ou autenticidade. Não usa armazenamento do navegador, não abre ligações externas, não inicia tarefas e não lê automaticamente ficheiros. CSP impede ligações da página à rede, sem constituir sandbox do navegador.

Os registos são voláteis. O aviso ao abandonar a página é de melhor esforço e pode não ser mostrado pelo navegador. Exportar manualmente antes de fechar. Os ficheiros não são assinados nem cifrados; utilizar exclusivamente notas sintéticas ou de software próprio, sem dados pessoais, clínicos ou sensíveis. Os estados são de planeamento, não estados reais de execução ou aprovação.

## Provas

`python -m unittest discover -s tests -p test_workspace_notebook.py -v`

O teste estrutural verifica associações dos campos, identificadores e ausência de recursos externos. O teste em Chromium abre a página original e usa o cliente DevTools local já existente para aguardar a Promise de conclusão, com prazo absoluto. Simula a escolha explícita de ficheiros com File/DataTransfer e interceta a exportação antes do diálogo do navegador. Uma prova separada utiliza o input nativo com um ficheiro regular descartável escolhido via DevTools. Exercita criação, edição, filtros, pesquisa, texto não interpretado, exportação, importação, rejeição de documentos inválidos, duplicados e excesso, cancelamento e remoção, importação cumulativa com IDs novos, limite atómico e alterações de estado filtradas, incluindo proteção da edição em curso. Confere também UTF-8 inválido, campos desconhecidos, preservação da edição ao acrescentar e ausência de transbordo horizontal a 360 px. O tempo virtual de --dump-dom foi removido desta prova por não garantir a conclusão de I/O assíncrono; não se altera a cobertura exigida pelo CI existente. Não comprova gravação efetiva em disco, leitor de ecrã, revisão visual Windows ou execução científica. Reutiliza a descoberta e o browser existentes; nenhuma alteração aos workflows.

F06.3 continua aberta. Trata-se de uma ferramenta de trabalho manual e autónoma, não de uma interface científica integrada.
