"""Reviewed input identities shared between the offline F01 tools."""

LLVM_SHA256 = "fbff17a19092d809b6df2351dd813e128b5092b6cb9be8255f46aa78858e57ab"
TOOLCHAIN_SHA256 = "c03e28179c876a090350440ec4922d0455a7b47dedc5b3995af2dcf7110dd609"
INDEX_SHA256 = "920049fd6bdadfed57169a0fac436ad0de4cb06c18a38a04d5d47a867e41cda4"
NOTICES_SHA256 = "326553c729c4ed1b67c7b0e9bd6da1e1320e853d5af55e50ac6f499bfe4958ab"
VIEWER_ORIGINALS = {
    "src/apps/viewer/extensions.ts": "886373fd8e373deca698e2524df06088b3a702baa797af483b9c3de19f28b0ac",
    "src/apps/viewer/index.ts": "d23a8782a6f88a47c574fad0d0afabea6430718573bc6757d1b5d7c6049cdc95",
}
VIEWER_DERIVED = {
    "src/apps/viewer/extensions.ts": "501f184fe5a166a15b6389f98605e1170a5b5efdf084fafe226856bb94d683ad",
    "src/apps/viewer/index.ts": "52f721ca0e2de876e7e0f7d3b00ac04f3cc34e7bcf59b866b57ceb11b3e5e14b",
}
VIEWER_DIGESTS = {
    "package.json": "017f5e7fe61e3e4abd8c76da903506b59f28f9683641f96b381aeae803b3889f",
    "package-lock.json": "d40889eefb7590de4895c59fe31cdea8464ca9fa3fcdd9c9f3fba55028177ef0",
}


VIEWER_SET_SHA256 = "45c94349fd92a4a7802aed38e97463a1648b47eb960f5506d0461c16a49d41ba"
RDKIT_ARCHIVES = {
    "boost_1_90_0.tar.bz2": "49551aff3b22cbc5c5a9ed3dbc92f0e23ea50a0f7325b0d198b705e8ee3fc305",
    "Catch2.tar.gz": "86488ca7b43da0644caa72cbe97b67065ef24ba61859ed25411c9071c6c237a3",
    "better-enums.tar.gz": "9b78dcef7f88d1345b6f25335bfbcba5f024b08990c7d6dc605b833f4128b8dd",
    "RingDecomposerLib.tar.gz": "7b33b7d7376eb9f1bf643d61596440e92b9dce4a0c4d405f7b17ab99e9d93448",
}

ENUM_SHA256 = "43a55c487052cfe068ecf1e4496d52128161bfb82c06c343eea85f177f235e04"
# Static projections from the pinned RingFamilies CMake recipe, not observed builds.
RING_CHANGES = {
    "RDLcycleFams.c": (
        "40fe29b37f7efb8ed027d0513c995055345fb58cc1e80a1165f04b7c13d190ca",
        "012819f50d5d516c72d215c0ad9dae71b75fb34184bc849f8cb5fec1914841b5",
    ),
    "RDLdimacs.c": (
        "3a7193747e4d8c3c86a8c7192f236534b0b26ed0175c93adf96b14e0857e8ccf",
        "4301bd0112618c03ab8932b787a95947195197dcab99661dbb1bafe9656a67f6",
    ),
    "RDLinfo.c": (
        "f0080f7d2b22d4fb4fc81da7c1bdc0f8c9962ce1bb07cf2a33970761eb6a584e",
        "43cc14fcca837f9a67c8cf3d53aaad3d8817012658d97036261bca9679f476d2",
    ),
    "RingDecomposerLib.h": (
        "7292fbe0285cc8b769b7bcce1c96a6ed356e0402e644fd6d9a8e1a374a922907",
        "5856a35f3d79efb99d9f2745bd0533038525186d91af0afd2591e8e4718d69de",
    ),
}


def staging_pins(system: str) -> dict[str, tuple[str | None, str | None]]:
    if system not in ("linux-x64", "windows-x64"):
        raise ValueError
    return {
        "Code/RDGeneral/enum.h": (None, ENUM_SHA256),
        **{"Code/RDGeneral/" + name: (None, None)
           for name in ("versions.cpp", "versions.h", "RDConfig.h")},
        **{"External/RingFamilies/RingDecomposerLib/src/RingDecomposerLib/" + name: hashes
           for name, hashes in RING_CHANGES.items()
           if name != "RingDecomposerLib.h" or system == "windows-x64"},
    }
