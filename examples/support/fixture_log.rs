//! Enquadrar apenas as mensagens sintéticas já limitadas das provas e do
//! exemplo. O consumidor volta a validar integralmente o resultado em Rust.
use biolab_core::exchange::{encode_request, Request};

pub(crate) fn pack(descriptor: &[u8], pairs: &[(Request, Vec<u8>)]) -> Vec<u8> {
    let mut bytes = format!(
        "biolab-exchange-log\t1\ndescriptor_bytes\t{}\npair_count\t{}\n",
        descriptor.len(),
        pairs.len()
    )
    .into_bytes();
    bytes.extend_from_slice(descriptor);
    for (request, response) in pairs {
        let request = encode_request(request);
        bytes.extend(
            format!(
                "request_bytes\t{}\nresponse_bytes\t{}\n",
                request.len(),
                response.len()
            )
            .bytes(),
        );
        bytes.extend_from_slice(&request);
        bytes.extend_from_slice(response);
    }
    bytes
}
