"""Ubuntu noble amd64. SHA-256 of archive and copyright, then only selected regular files."""

# No maintainer scripts, symlinks, archive permissions or device nodes.
# The reference is verified inside the named package. Never follow archive links.
NOTICE_LINKS = {
    "binutils-x86-64-linux-gnu": "libbinutils",
    "g++-13-x86-64-linux-gnu": "gcc-13-base",
    "libbinutils": "binutils-common",
    "libctf0": "libbinutils",
    "qemu-system-x86": "qemu-system-common",
}

PINS = {
    "binutils-common": (
        "5e22790745db665919faabcfd4afd8fbe72553f58c7d7e479019669220788cbc",
        "a81bdd422c2c015deca84bf6ad249bf0d7d19885fc01d1894463291b0b7313e1",
        (),
    ),
    "binutils-x86-64-linux-gnu": (
        "bd898cf6c8a202568504ad00b8553c3ccc28fef3a3a3f6bad49c2c616566c79c",
        None,
        (
            ("usr/bin/x86_64-linux-gnu-as", "bin/as"),
            ("usr/bin/x86_64-linux-gnu-ld.bfd", "bin/ld.bfd"),
        ),
    ),
    "busybox-static": (
        "944b2728f53ceb3916cec2c962873c9951e612408099601751db2a0a5d81e0ed",
        "336d995e819d3a7a3fdbf3f5041c07094f75ee849acb3bb742b7503d45786329",
        (
            ("usr/bin/busybox", "bin/busybox"),
        ),
    ),
    "g++-13-x86-64-linux-gnu": (
        "cd4b9acb2e97fa3a1e060ad9a0c22163b0872ee8caacc710d3b8fa68eda3df0b",
        None,
        (
            ("usr/bin/x86_64-linux-gnu-g++-13", "bin/g++"),
            ("usr/libexec/gcc/x86_64-linux-gnu/13/cc1plus", "bin/cc1plus"),
        ),
    ),
    "gcc-13-base": (
        "caa8801348b2db39a319bc4dcbe979aa1974b61de5a4cd7adc806501168917b6",
        "08c6f3dee4c19aa1e57eb7d4ad45829b2e99656313bd07fa0922e2553f500be5",
        (),
    ),
    "libaio1t64": (
        "433212b33e26d424605c01cec1de33b63f2cc12870987b4cb7b3625baba66a19",
        "ce7a117c09040eeba9405980852248d95d8365102d1f79123a439d4c44e69717",
        (
            ("usr/lib/x86_64-linux-gnu/libaio.so.1t64.0.2", "lib/libaio.so.1t64"),
        ),
    ),
    "libbinutils": (
        "9681352d1e2e9ae04910f27179fcb0a9977dc6aca8100d819edbdfd0c8e51854",
        None,
        (
            ("usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so", "lib/libbfd-2.42-system.so"),
        ),
    ),
    "libblkid1": (
        "fc5c1719f0ab587554d299f8362523257fb1033aed987168d50697b95cf50562",
        "3492fb92cb56cf517d9a899828b4f989038421a38736e49e5525ffbd33196eab",
        (
            ("usr/lib/x86_64-linux-gnu/libblkid.so.1.1.0", "lib/libblkid.so.1"),
        ),
    ),
    "libbpf1": (
        "1c0677a80d29c4b7c0a3c6904893bac922f60d1e4cc0d731024b4722a8d9d30b",
        "4d0df00a62374f3992ad0f2ec566838cafb406d11bef776d2667d3aabaa4b430",
        (
            ("usr/lib/x86_64-linux-gnu/libbpf.so.1.3.0", "lib/libbpf.so.1"),
        ),
    ),
    "libc6": (
        "d8a19cfaa7f524f8027ba84763c984c2ca1667cc73f22c8bf9b9f8160e1019b6",
        "d3c95b56fa33e28b57860580f0baf4e4f4de2a268a2b80f1d031a5191bade265",
        (
            ("usr/lib/x86_64-linux-gnu/libc.so.6", "lib/libc.so.6"),
            ("usr/lib/x86_64-linux-gnu/libm.so.6", "lib/libm.so.6"),
            ("usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2", "lib64/ld-linux-x86-64.so.2"),
        ),
    ),
    "libcap-ng0": (
        "cf1e9437ac7ddf6539dbe87b68858cbdef84d78c6aac243ab3b6e564a52ed930",
        "567997de097e3738564c90e6fe13343b2daae21a7926d6fb161df41322c1840b",
        (
            ("usr/lib/x86_64-linux-gnu/libcap-ng.so.0.0.0", "lib/libcap-ng.so.0"),
        ),
    ),
    "libcap2": (
        "23c627c77c66552a658e62852f244f4946dc543898e0ec5428d5dc6bffde2d6a",
        "e60a5642e12e340060e4e519a65b2eb0330be2917854841c644e36268f607d54",
        (
            ("usr/lib/x86_64-linux-gnu/libcap.so.2.66", "lib/libcap.so.2"),
        ),
    ),
    "libctf0": (
        "87efe5c972579f2b8a973a4c42abc4b45a190b044b5ecb941d12be89a08b48ba",
        None,
        (
            ("usr/lib/x86_64-linux-gnu/libctf.so.0.0.0", "lib/libctf.so.0"),
        ),
    ),
    "libdaxctl1": (
        "c6629b49c79343fb11ae404aeaa3156f051168da6c6d3d9d8d516acd94705061",
        "08c91e2985450b08ec7bee049c0c1f897dfa60d94fc4dea65c0a9564f8b6d1f8",
        (
            ("usr/lib/x86_64-linux-gnu/libdaxctl.so.1.2.5", "lib/libdaxctl.so.1"),
        ),
    ),
    "libelf1t64": (
        "5c801e4dcaa377b8d122f55551d9a1b846c75f126608ab053636c1472b44a008",
        "657e078ed1e718b57ca839cdc38bb93196a0009488bea43cd0f429e7531530fa",
        (
            ("usr/lib/x86_64-linux-gnu/libelf-0.190.so", "lib/libelf.so.1"),
        ),
    ),
    "libexpat1": (
        "a0e034d5f62655f7176c888da29ce30578513d8fdfebccad7d0bc3decae224c2",
        "60919fe1a156395ff14511bb6ff79756c50ade2fff59ac60c9bae1d8a7fe6292",
        (
            ("usr/lib/x86_64-linux-gnu/libexpat.so.1.9.1", "lib/libexpat.so.1"),
        ),
    ),
    "libfdt1": (
        "274d20dfab9d6b216b5de85446a93f6ce5b2cd82c847b8dfdc508577f76eb96a",
        "95953beda954a8ebe99bdc54ac0ea947ec2644a30ba3b3b198646190a8a17c60",
        (
            ("usr/lib/x86_64-linux-gnu/libfdt-1.7.0.so", "lib/libfdt.so.1"),
        ),
    ),
    "libffi8": (
        "637e6a7744de08cd331a41f4efd0d24e6ea9064843dea9d1c6ca87bdb5f038a2",
        "737ff68f0eb104d3b0d96b291c3a8f40a775a3ec2b53f9b2e4bcfe3188bde118",
        (
            ("usr/lib/x86_64-linux-gnu/libffi.so.8.1.4", "lib/libffi.so.8"),
        ),
    ),
    "libfuse3-3": (
        "3042159c6d7d4dcb3df9d49cd21e49ecb57f4ba8c4153a72102f512a4fc534a2",
        "e3324ad43e309aae4f46501a20580d69fb3c69bf8f2fb0c7ae9e3d2408123a07",
        (
            ("lib/x86_64-linux-gnu/libfuse3.so.3.14.0", "lib/libfuse3.so.3"),
        ),
    ),
    "libglib2.0-0t64": (
        "ff1b650f655b36dfe202fdbae6bb02b363c7257b6dd23e4f95ab61f716190df3",
        "b52574b109fb876dfa71dea7a98b8aee1bb583f6aa90c327d1e4dc0a1d59f211",
        (
            ("usr/lib/x86_64-linux-gnu/libgio-2.0.so.0.8000.0", "lib/libgio-2.0.so.0"),
            ("usr/lib/x86_64-linux-gnu/libglib-2.0.so.0.8000.0", "lib/libglib-2.0.so.0"),
            ("usr/lib/x86_64-linux-gnu/libgmodule-2.0.so.0.8000.0", "lib/libgmodule-2.0.so.0"),
            ("usr/lib/x86_64-linux-gnu/libgobject-2.0.so.0.8000.0", "lib/libgobject-2.0.so.0"),
        ),
    ),
    "libgmp10": (
        "285f8a505dfa8e1b33f357a9d8d3477ad35bf18c0b34771a6df4c25923f3ae0d",
        "7d366aef5ba325150246de1d7820c4c9926cd27ca61a69948492b26cd3b61601",
        (
            ("usr/lib/x86_64-linux-gnu/libgmp.so.10.5.0", "lib/libgmp.so.10"),
        ),
    ),
    "libgnutls30t64": (
        "b8944756260c5ea6b7fac019745f931f905aa7a4df0763676b1b25c911b692e2",
        "51da5214308b87d6a0a2fbcaea1f7dbd15510be733e5921d9548ff6b88d84dd8",
        (
            ("usr/lib/x86_64-linux-gnu/libgnutls.so.30.37.1", "lib/libgnutls.so.30"),
        ),
    ),
    "libhogweed6t64": (
        "a9b5f7e9d49ba9060e1c933567046fbc6feab6096799cbf550b7214dc9b0f49b",
        "2cecdc7ac1913beb31299a41a8092fc936d9e6a1d00872fc3bf6e2263aecf842",
        (
            ("usr/lib/x86_64-linux-gnu/libhogweed.so.6.8", "lib/libhogweed.so.6"),
        ),
    ),
    "libibverbs1": (
        "8489558105ee1d1c65ae6e0f1bac0e9b15f314a68f106ee9a63c89821242bd8e",
        "37f80110080a724e03aa331779884c00860d8a0033cd7ca47030dd0f17794b4b",
        (
            ("usr/lib/x86_64-linux-gnu/libibverbs.so.1.14.50.0", "lib/libibverbs.so.1"),
        ),
    ),
    "libidn2-0": (
        "46bfd10df095a23b65f58115de47a547c9a2d14627749bd0423ae78c14be77d3",
        "41702469f28e8ff406345e3d1dd0c741f11bdfca319264f67036efd6aaa79e4b",
        (
            ("usr/lib/x86_64-linux-gnu/libidn2.so.0.4.0", "lib/libidn2.so.0"),
        ),
    ),
    "libisl23": (
        "4e040926e50fb961fae9bf95660189d468336a4a17bc321872c434fc8f777e7f",
        "fb1ea085945df53c756939eecf5d9bf4072316538bc3b314a5408350b679a637",
        (
            ("usr/lib/x86_64-linux-gnu/libisl.so.23.3.0", "lib/libisl.so.23"),
        ),
    ),
    "libjansson4": (
        "0cf79113f5d193ce9af2be2ff4b2c3b30dd4e55a0b6c47f7d28f6c849ff3aa60",
        "29347e2528ab31d20e8582b09aa89cd878d306c59a273541141c9aede1903cb8",
        (
            ("usr/lib/x86_64-linux-gnu/libjansson.so.4.14.0", "lib/libjansson.so.4"),
        ),
    ),
    "libjpeg-turbo8": (
        "f68b5b23bc8a1688fb787d2aed7e2cdf895a73022f6a5025e183162dac4500b2",
        "3821184e23385bf2cdc01f56bd999b34036fc3aa03d5135d41680374eb81bf8a",
        (
            ("usr/lib/x86_64-linux-gnu/libjpeg.so.8.2.2", "lib/libjpeg.so.8"),
        ),
    ),
    "libkmod2": (
        "a9cbdc424bc0a5c8af3d6445488a48de76df5ff4d76b7dab8aaf88f712358bbc",
        "86ed604b818ec1e47ad0e364b6261b8a11e2544af6f833c625dcf2311c1c8f13",
        (
            ("usr/lib/x86_64-linux-gnu/libkmod.so.2.4.1", "lib/libkmod.so.2"),
        ),
    ),
    "liblzma5": (
        "5bcf5da2339331e21d3f42a831e82c61c54c6b2f29804010e8d59abd0ae52167",
        "a2dc8fac0f496e1c58aff67018cf0c6b88336316afa5642f9335b71642e28aa8",
        (
            ("usr/lib/x86_64-linux-gnu/liblzma.so.5.4.5", "lib/liblzma.so.5"),
        ),
    ),
    "libmount1": (
        "ba2d9375c6464167172a07578e89ab7487ce2cfa8159a2fdae664563990bf47b",
        "3492fb92cb56cf517d9a899828b4f989038421a38736e49e5525ffbd33196eab",
        (
            ("usr/lib/x86_64-linux-gnu/libmount.so.1.1.0", "lib/libmount.so.1"),
        ),
    ),
    "libmpc3": (
        "cebe6098bb3d66fdacac9dc6fe406a651216d9c00f27c3f9c159d15d96cdf864",
        "80763e4cca3963670637b98abff467ee09b83d1737d683ad5ccfb1e919bea94b",
        (
            ("usr/lib/x86_64-linux-gnu/libmpc.so.3.3.1", "lib/libmpc.so.3"),
        ),
    ),
    "libmpfr6": (
        "aebc1c8b69a1f98bb43dfc268daecd181116dbf40b13ee4e822eb4bdd52b493a",
        "c434a44e656a89e72b5cee13bba6719011e0899bfc626ab9c08205010ab2dbbe",
        (
            ("usr/lib/x86_64-linux-gnu/libmpfr.so.6.2.1", "lib/libmpfr.so.6"),
        ),
    ),
    "libndctl6": (
        "4eab53588a8fa9e3192635e118c2d91bc069cde46a4a3785c77a0bb1ae001d02",
        "08c91e2985450b08ec7bee049c0c1f897dfa60d94fc4dea65c0a9564f8b6d1f8",
        (
            ("usr/lib/x86_64-linux-gnu/libndctl.so.6.1.21", "lib/libndctl.so.6"),
        ),
    ),
    "libnettle8t64": (
        "6d97fbc1972633083f08f51ccab433606c97bbceb897c631c66495117ca3406f",
        "2cecdc7ac1913beb31299a41a8092fc936d9e6a1d00872fc3bf6e2263aecf842",
        (
            ("usr/lib/x86_64-linux-gnu/libnettle.so.8.8", "lib/libnettle.so.8"),
        ),
    ),
    "libnl-3-200": (
        "15b3f61db753dc3db6f62f4259f8b822299343e500886776486612a13a2ed247",
        "9a3730df4bb18c8be5fdce05b9223f9b152b6bf40f7e45319529830ecd413eb2",
        (
            ("usr/lib/x86_64-linux-gnu/libnl-3.so.200.26.0", "lib/libnl-3.so.200"),
        ),
    ),
    "libnl-route-3-200": (
        "c9dbd29cb7fdcf1a0587726cbc5432a7d3e81242108dfcfa2dd6716c44c74d4d",
        "9a3730df4bb18c8be5fdce05b9223f9b152b6bf40f7e45319529830ecd413eb2",
        (
            ("usr/lib/x86_64-linux-gnu/libnl-route-3.so.200.26.0", "lib/libnl-route-3.so.200"),
        ),
    ),
    "libnuma1": (
        "f333b8edf6f0b705c19f2a67008194df66f7aab0fa2350dc98510569a033ff29",
        "179c34f5e56cd0b6b73dd7970a97357ee784e2236e8293826656c7ebb3bface7",
        (
            ("usr/lib/x86_64-linux-gnu/libnuma.so.1.0.0", "lib/libnuma.so.1"),
        ),
    ),
    "libp11-kit0": (
        "e7c58aeac19d89f5f1492dfaa52b8623bcd56edc40983f5243ad56d94f477bf2",
        "d33af1e069981d1c1b576cb22e4bc260a134ffa2fce6ddd3cbbbb5b181113f0c",
        (
            ("usr/lib/x86_64-linux-gnu/libp11-kit.so.0.3.1", "lib/libp11-kit.so.0"),
        ),
    ),
    "libpcre2-8-0": (
        "f41da7cb7e979d6b037ea92650c72ec8ec532ec3c93aa8d5b997207de56695ea",
        "030511beb4d9d620ad09914c369c36ec0528dcf301d1923cc643c948ee7c6a38",
        (
            ("usr/lib/x86_64-linux-gnu/libpcre2-8.so.0.11.2", "lib/libpcre2-8.so.0"),
        ),
    ),
    "libpixman-1-0": (
        "d9c2931c4c424615eeab9dd5ae08bfc608b84e803c1d3ccddf319270db213421",
        "1b3fb5690861e15ca4fd6640fd4def4b2576617942eec04b6fcb7d8bc6c4c9da",
        (
            ("usr/lib/x86_64-linux-gnu/libpixman-1.so.0.42.2", "lib/libpixman-1.so.0"),
        ),
    ),
    "libpmem1": (
        "8f1be1cc834a98f0cf5c0950153f7f939a0c2c92095e98cd7bb40c752c545c1b",
        "4e2aa16625fe2896dd1bf091a3f14849f7cdad0e3d9768aaab0c127670824eb0",
        (
            ("usr/lib/x86_64-linux-gnu/libpmem.so.1.0.0", "lib/libpmem.so.1"),
        ),
    ),
    "libpng16-16t64": (
        "863d6abb089b2820ceba98e6b18f06eaacc55f9b05827001e7b4021a9a7b246c",
        "4620d402b97601a910946acccbbe2e15bdffac11615bf9046520990d3b00f2b9",
        (
            ("usr/lib/x86_64-linux-gnu/libpng16.so.16.43.0", "lib/libpng16.so.16"),
        ),
    ),
    "libpython3.12-minimal": (
        "f2dbc60ff8cbc3a6b956c0b2f5c43cc5138294e3859ad435dd926bb2064b0a2f",
        "f1cbf908e1daa8789b389fdcf17811ed36b675d736b39a103591399861350382",
        (
            ("usr/lib/python3.12/encodings/__init__.py", "usr/lib/python3.12/encodings/__init__.py"),
            ("usr/lib/python3.12/encodings/aliases.py", "usr/lib/python3.12/encodings/aliases.py"),
            ("usr/lib/python3.12/encodings/ascii.py", "usr/lib/python3.12/encodings/ascii.py"),
            ("usr/lib/python3.12/encodings/utf_8.py", "usr/lib/python3.12/encodings/utf_8.py"),
            ("usr/lib/python3.12/os.py", "usr/lib/python3.12/os.py"),
            ("usr/lib/python3.12/struct.py", "usr/lib/python3.12/struct.py"),
        ),
    ),
    "librdmacm1t64": (
        "7b7cc2fa16564bf301751b43d05d16f0846288b080d9a25a92a691d0df33fc68",
        "37f80110080a724e03aa331779884c00860d8a0033cd7ca47030dd0f17794b4b",
        (
            ("usr/lib/x86_64-linux-gnu/librdmacm.so.1.3.50.0", "lib/librdmacm.so.1"),
        ),
    ),
    "libsasl2-2": (
        "6e9e95a9ff7b71109f059d0521663b6057e588409d76953e964276a82e06c8cb",
        "ddb128a81d3a140ef5b3574ae000a1a50d0cb9a2ec59917121a155f91b670166",
        (
            ("usr/lib/x86_64-linux-gnu/libsasl2.so.2.0.25", "lib/libsasl2.so.2"),
        ),
    ),
    "libseccomp2": (
        "33fc96f1e008d27c042a3db9bcd16f7f4d49e866f7a3141b758a799328dbdc3f",
        "6da0653a365b80ab31478dbfe9e7c358e80d58b6d2b52b4e16b4dbb42d7d9f5c",
        (
            ("usr/lib/x86_64-linux-gnu/libseccomp.so.2.5.5", "lib/libseccomp.so.2"),
        ),
    ),
    "libselinux1": (
        "6abaa6c26f46ef17764c4a753e0e84de1cdadde5634fd2987621fdc617988d19",
        "864f1bb189f609075d580b8c4aada16d85a44546884f1687989e1cacc8c56751",
        (
            ("usr/lib/x86_64-linux-gnu/libselinux.so.1", "lib/libselinux.so.1"),
        ),
    ),
    "libsframe1": (
        "78361191154e26b78f83ebe2ca6c9eff1edd12ff1ce1a5ed048b6c6187d83c81",
        "a81bdd422c2c015deca84bf6ad249bf0d7d19885fc01d1894463291b0b7313e1",
        (
            ("usr/lib/x86_64-linux-gnu/libsframe.so.1.0.0", "lib/libsframe.so.1"),
        ),
    ),
    "libslirp0": (
        "4efa2d1c509de4d10fe965e86a3d864bf542996caf476d9111fd882c73857164",
        "72bbbaf2539f2ad3a568da80758a6417b119bee5b19b988f8d99e2b3b80ae4a3",
        (
            ("usr/lib/x86_64-linux-gnu/libslirp.so.0.4.0", "lib/libslirp.so.0"),
        ),
    ),
    "libssl3t64": (
        "c2c941886904b537c1ce781eb0f6a4ff212c57daa699a1c721863693422049b9",
        "6a7da622fe0637a334d2a8fc470852d2ffb77d9a2b2f930f854e32a41ad6ef35",
        (
            ("usr/lib/x86_64-linux-gnu/libcrypto.so.3", "lib/libcrypto.so.3"),
        ),
    ),
    "libtasn1-6": (
        "f82c9ad142f952ea523bda5bfca7bb0802af3a50b8c0f0dd9ec18cdfa104bde7",
        "572ad60ad184d8f52c6dc66d83a61a68f137db560b3452ce00588c9ecf128a65",
        (
            ("usr/lib/x86_64-linux-gnu/libtasn1.so.6.6.3", "lib/libtasn1.so.6"),
        ),
    ),
    "libudev1": (
        "bab9dc308d71f6a5d7b91a50503ff3de70d49bcdad5e3aacfcbf951c88bb9260",
        "a7d06854714a1ca99f6dbd1a1641dde5bcf28635be149f6554449618f8f427f3",
        (
            ("usr/lib/x86_64-linux-gnu/libudev.so.1.7.8", "lib/libudev.so.1"),
        ),
    ),
    "libunistring5": (
        "203d7657b5f54633fba1a9c9b784d556ef83c9f6787b3185ba55a88e07b865a3",
        "dbbfee567c5eb53ad1c75ce666779e596b5f794b52be7f5834685ddd633185ea",
        (
            ("usr/lib/x86_64-linux-gnu/libunistring.so.5.0.0", "lib/libunistring.so.5"),
        ),
    ),
    "liburing2": (
        "c2aef62accee92a06263c3ad4ef46132c13e409b54296c44792a20491830a7b0",
        "fde2e550a181c59b9f0dfba1ddd81f5f0eb639670645b822faa44cbbc62743aa",
        (
            ("usr/lib/x86_64-linux-gnu/liburing.so.2.5", "lib/liburing.so.2"),
        ),
    ),
    "libuuid1": (
        "43c6f2ea80e8042f0635ba60e1d0aae78e83a07388ac6258befc938d492379a0",
        "3492fb92cb56cf517d9a899828b4f989038421a38736e49e5525ffbd33196eab",
        (
            ("usr/lib/x86_64-linux-gnu/libuuid.so.1.3.0", "lib/libuuid.so.1"),
        ),
    ),
    "libzstd1": (
        "e1fde746dfc7e66f0606c2d4e2c55c8f1f430f37ac3a634680ba77e73c114bdb",
        "35e85e8e9bbb71492c5f5dddf39ed65b68775a02ad8d710c25d097b497f06c49",
        (
            ("usr/lib/x86_64-linux-gnu/libzstd.so.1.5.5", "lib/libzstd.so.1"),
        ),
    ),
    "linux-image-6.8.0-163-generic": (
        "465838cf413229ec3fef3d7626d7029ec265c53bcb2cb3ce8ff347f967673292",
        "2464cf4959e6391dd238e2921d00d5bbc995f4f5a98434725985438ff70b7945",
        (
            ("boot/vmlinuz-6.8.0-163-generic", "kernel"),
        ),
    ),
    "mawk": (
        "dc7f7f4dad4b48f6012ea65de3198d8376604afef39f06d65ec6167740e203c9",
        "f6b94f461b09398ef192207356d89d7bf59833fe03082a14b910b3c740f2a318",
        (
            ("usr/bin/mawk", "bin/mawk"),
        ),
    ),
    "python3.12-minimal": (
        "88a2a37ce8d1d0bbf3a55728ece8c93b79542b9cbcac267a5431d766075498cd",
        "f1cbf908e1daa8789b389fdcf17811ed36b675d736b39a103591399861350382",
        (
            ("usr/bin/python3.12", "usr/bin/python3.12"),
        ),
    ),
    "qemu-system-common": (
        "829158405b08173620ab323508815310d130eb3627b21eb1941dc4be6b24e9ec",
        "38ed9e4ca12a9c52ff69079d7098672b2c9eb5a1f728cae402b57b268ec49767",
        (
            ("usr/lib/x86_64-linux-gnu/qemu/accel-tcg-x86_64.so", "usr/lib/x86_64-linux-gnu/qemu/accel-tcg-x86_64.so"),
        ),
    ),
    "qemu-system-data": (
        "8ab5e5d7d35b9babe2661b7b02cf52ba3c97c7a389aeae938b952cdaf12a227b",
        "38ed9e4ca12a9c52ff69079d7098672b2c9eb5a1f728cae402b57b268ec49767",
        (
            ("usr/share/qemu/linuxboot.bin", "fw/linuxboot.bin"),
            ("usr/share/qemu/linuxboot_dma.bin", "fw/linuxboot_dma.bin"),
        ),
    ),
    "qemu-system-x86": (
        "bb68e70dd706a929e517d6439a4b330728f4e48aec5a100a8d6fd8eebf102a9e",
        None,
        (
            ("usr/bin/qemu-system-x86_64", "qemu"),
        ),
    ),
    "seabios": (
        "cac4e59a66c834d19cae751c22ab3a0391c22f78010fd11aa2e3fe630e6bc0e0",
        "58b417317de591441140835ec61a35518441e465e2149aa8580a46e2ac6c18a7",
        (
            ("usr/share/seabios/bios-microvm.bin", "fw/bios-microvm.bin"),
        ),
    ),
    "util-linux": (
        "87935e6e31f3619836c2976dfd3febf4c0f9a4a5b9c63a40adc77934f2ad5086",
        "3492fb92cb56cf517d9a899828b4f989038421a38736e49e5525ffbd33196eab",
        (
            ("usr/bin/setpriv", "setpriv"),
        ),
    ),
    "zlib1g": (
        "376249c8de139568221dbb242318cc8cb8f02299e3a62b7432948e1754fbddf9",
        "9e5b96d63773a5d177ba264254390f792be07e41748ebd94730981c6cac31cc6",
        (
            ("usr/lib/x86_64-linux-gnu/libz.so.1.3", "lib/libz.so.1"),
        ),
    ),
}
