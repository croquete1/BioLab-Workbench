"""Empacota duas representações do mesmo relatório declarativo validado."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_STORED, ZipFile, ZipInfo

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
    contents['SHA256SUMS'] = ''.join(
        f'{sha256(data).hexdigest()}  {name}\n'
        for name, data in sorted(contents.items())
    ).encode('ascii')
    output = BytesIO()
    # Sem datas da máquina, compressão ou nomes derivados da entrada.
    with ZipFile(output, 'w', compression=ZIP_STORED) as archive:
        for name, data in sorted(contents.items()):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_STORED
            archive.writestr(info, data)
    return output.getvalue()
