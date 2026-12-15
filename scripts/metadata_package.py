"""Empacota duas representações do mesmo relatório declarativo validado."""
if __package__:
    from .package_format import build_stored_package
else:
    from package_format import build_stored_package

INSTRUCTIONS = """BioLab Workbench — relatório local de metadados

relatorio.json e relatorio.html representam o mesmo envelope validado.
Consultar o HTML num navegador local e o JSON para tratamento de metadados.
SHA256SUMS contém os hashes dos três restantes membros.
Os hashes confirmam a integridade dos bytes face à lista, não a autenticidade.
O relatório não verifica conteúdo, revisão ou capacidade de cálculo.
Não inclui o inventário bruto, motores, modelos ou resultados científicos.
Manter o pacote local: os identificadores e metadados podem ser privados.
Não é uma release, assinatura digital ou autorização de tarefas.
"""


def build_package(json_bytes, html_bytes):
    """Recebe apenas as representações já produzidas; nunca lê ficheiros."""
    contents = {
        'LEIA-ME.txt': INSTRUCTIONS.encode('utf-8'),
        'relatorio.json': json_bytes,
        'relatorio.html': html_bytes,
    }
    return build_stored_package('metadata', contents)
