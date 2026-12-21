use std::ptr;
use std::slice;
use std::str;

use crate::{MAXIMUM_MESSAGE_BYTES, dispatch};

const STATUS_OK: i32 = 0;
const STATUS_REJECTED: i32 = 1;
const STATUS_FAILED: i32 = 2;

/// The bytes one successful call answered with, owned by the caller until it frees them.
#[repr(C)]
pub struct Reply {
    data: *mut u8,
    length: usize,
}

/// Run one operation and write its answer into `reply`.
///
/// The caller owns a successful answer and must release it with `freefall_reply_free`.
/// A non-zero status means nothing was written.
///
/// # Safety
///
/// `operation` and `payload` must point to readable memory of the given lengths, and `reply`
/// must be null or point to writable memory for one `Reply`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn freefall_call(
    operation: *const u8,
    operation_length: usize,
    payload: *const u8,
    payload_length: usize,
    reply: *mut Reply,
) -> i32 {
    let request = unsafe { read_request(operation, operation_length, payload, payload_length) };

    let Some((operation, payload)) = request else {
        return STATUS_FAILED;
    };

    match dispatch(operation, payload) {
        Ok(answer) => unsafe { store_answer(reply, answer) },
        Err(_error) => STATUS_REJECTED,
    }
}

/// Release the answer of one successful `freefall_call`.
///
/// # Safety
///
/// `reply` must be null or the reply of a successful call that was never freed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn freefall_reply_free(reply: *mut Reply) {
    if reply.is_null() {
        return;
    }

    let stored = unsafe { reply.read() };

    if stored.data.is_null() || stored.length == 0 {
        return;
    }

    let slice = ptr::slice_from_raw_parts_mut(stored.data, stored.length);
    unsafe { drop(Box::from_raw(slice)) };
}

unsafe fn read_request<'a>(
    operation: *const u8,
    operation_length: usize,
    payload: *const u8,
    payload_length: usize,
) -> Option<(&'a str, &'a [u8])> {
    let total_length = operation_length.checked_add(payload_length)?;

    if total_length > MAXIMUM_MESSAGE_BYTES {
        return None;
    }

    let operation_bytes = unsafe { read_slice(operation, operation_length)? };
    let payload_bytes = unsafe { read_slice(payload, payload_length)? };
    let operation = str::from_utf8(operation_bytes).ok()?;

    Some((operation, payload_bytes))
}

unsafe fn read_slice<'a>(pointer: *const u8, length: usize) -> Option<&'a [u8]> {
    if length == 0 {
        return Some(&[]);
    }

    if pointer.is_null() {
        return None;
    }

    Some(unsafe { slice::from_raw_parts(pointer, length) })
}

unsafe fn store_answer(reply: *mut Reply, answer: Vec<u8>) -> i32 {
    if reply.is_null() {
        return STATUS_FAILED;
    }

    let stored = answer.into_boxed_slice();
    let length = stored.len();
    let data = Box::into_raw(stored).cast::<u8>();

    unsafe { reply.write(Reply { data, length }) };

    STATUS_OK
}

#[cfg(test)]
mod tests {
    use super::*;

    fn call(operation: &str, payload: &[u8]) -> (i32, Vec<u8>) {
        let mut reply = Reply {
            data: ptr::null_mut(),
            length: 0,
        };

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                operation.len(),
                payload.as_ptr(),
                payload.len(),
                &mut reply,
            )
        };

        let answer = match status {
            STATUS_OK => unsafe { slice::from_raw_parts(reply.data, reply.length) }.to_vec(),
            _ => Vec::new(),
        };

        unsafe { freefall_reply_free(&mut reply) };

        (status, answer)
    }

    #[test]
    fn version_handshake_answers_the_json_integer() {
        assert_eq!(call("system.version", b"{}"), (STATUS_OK, b"1".to_vec()));
    }

    #[test]
    fn unknown_operation_is_rejected_without_an_answer() {
        assert_eq!(call("system.halt", b"{}"), (STATUS_REJECTED, Vec::new()));
    }

    #[test]
    fn payload_that_is_not_an_object_is_rejected() {
        assert_eq!(
            call("system.version", b"null"),
            (STATUS_REJECTED, Vec::new())
        );
    }

    #[test]
    fn operation_that_is_not_utf8_fails() {
        let mut reply = Reply {
            data: ptr::null_mut(),
            length: 0,
        };
        let operation = [0xffu8, 0xfe];

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                operation.len(),
                b"{}".as_ptr(),
                2,
                &mut reply,
            )
        };

        assert_eq!(status, STATUS_FAILED);
    }

    #[test]
    fn a_missing_reply_pointer_fails() {
        let status = unsafe {
            freefall_call(
                "system.version".as_ptr(),
                14,
                b"{}".as_ptr(),
                2,
                ptr::null_mut(),
            )
        };

        assert_eq!(status, STATUS_FAILED);
    }

    #[test]
    fn a_request_over_the_message_limit_fails_before_it_is_read() {
        let operation = b"system.version";

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                MAXIMUM_MESSAGE_BYTES + 1,
                b"{}".as_ptr(),
                2,
                ptr::null_mut(),
            )
        };

        assert_eq!(status, STATUS_FAILED);
    }

    #[test]
    fn a_null_payload_pointer_fails() {
        let operation = b"system.version";

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                operation.len(),
                ptr::null(),
                2,
                ptr::null_mut(),
            )
        };

        assert_eq!(status, STATUS_FAILED);
    }

    #[test]
    fn freeing_a_null_reply_does_nothing() {
        unsafe { freefall_reply_free(ptr::null_mut()) };
    }
}
