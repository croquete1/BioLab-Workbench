"""Formato fixo dos pacotes locais A1/A2, sem extração nem autenticação."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_STORED, ZipFile, ZipInfo

MAX_PACKAGE_BYTES = 1_048_576
FIXED_DATE = (1980, 1, 1, 0, 0, 0)
CREATE_SYSTEM = 3
EXTERNAL_ATTR = 0o100644 << 16
MEMBERS = {
    'catalog': ('LEIA-ME.txt', 'SHA256SUMS', 'entradas.json', 'comparacao.json', 'relatorio.html'),
    'demo': ('LEIA-ME.txt', 'LICENSE.txt', 'SHA256SUMS', 'painel.html'),
    'metadata': ('LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json'),
    'workspace': ('LEIA-ME.txt', 'LICENSE.txt', 'SHA256SUMS',
                  'caderno-exemplo.json', 'dossier-exemplo.html', 'notebook.html'),
}


def build_stored_package(kind, contents):
    """Empacotar os membros de dados fixos dentro do limite do verificador."""
    names = MEMBERS[kind]
    data_names = tuple(name for name in names if name != 'SHA256SUMS')
    if contents.keys() != set(data_names):
        raise ValueError('Membros inesperados.')
    # ZIP_STORED: cabeçalhos local (30) e central (46), dois nomes ASCII
    # por membro e EOCD (22). Sem comentários, extras ou descritores.
    manifest_size = sum(64 + 2 + len(name) + 1 for name in data_names)
    expected_size = (22 + sum(30 + 46 + 2 * len(name) for name in names)
                     + manifest_size + sum(len(contents[name]) for name in data_names))
    if expected_size > MAX_PACKAGE_BYTES:
        raise ValueError('Pacote demasiado extenso.')
    # Só calcular digests e criar a saída depois de confirmar o limite.
    manifest = ''.join(
        f'{sha256(contents[name]).hexdigest()}  {name}\n' for name in data_names
    ).encode('ascii')
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_STORED) as archive:
        for name in names:
            info = ZipInfo(name, date_time=FIXED_DATE)
            info.create_system = CREATE_SYSTEM
            info.external_attr = EXTERNAL_ATTR
            info.compress_type = ZIP_STORED
            archive.writestr(info, manifest if name == 'SHA256SUMS' else contents[name])
    # Detetar alterações futuras da representação sem publicar um ZIP divergente.
    result = output.getvalue()
    if len(result) != expected_size:
        raise ValueError('Tamanho do pacote incoerente.')
    return result
