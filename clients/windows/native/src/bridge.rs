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

struct RawRequest {
    operation: *const u8,
    operation_length: usize,
    payload: *const u8,
    payload_length: usize,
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
    if reply.is_null() {
        return STATUS_FAILED;
    }

    let request = RawRequest {
        operation,
        operation_length,
        payload,
        payload_length,
    };

    unsafe {
        with_request(request, |operation, payload| {
            match dispatch(operation, payload) {
                Ok(answer) => unsafe { store_answer(reply, answer) },
                Err(_error) => STATUS_REJECTED,
            }
        })
    }
}

/// Release the answer of one successful `freefall_call`.
///
/// The reply is cleared before its bytes are dropped, so releasing it again does nothing.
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

    unsafe { reply.write(empty_reply()) };

    if stored.data.is_null() || stored.length == 0 {
        return;
    }

    let slice = ptr::slice_from_raw_parts_mut(stored.data, stored.length);
    unsafe { drop(Box::from_raw(slice)) };
}

fn empty_reply() -> Reply {
    Reply {
        data: ptr::null_mut(),
        length: 0,
    }
}

unsafe fn with_request<Run>(request: RawRequest, run: Run) -> i32
where
    Run: FnOnce(&str, &[u8]) -> i32,
{
    let Some(total_length) = request.operation_length.checked_add(request.payload_length) else {
        return STATUS_FAILED;
    };

    if total_length > MAXIMUM_MESSAGE_BYTES {
        return STATUS_FAILED;
    }

    let Some(operation_bytes) =
        (unsafe { borrow_bytes(request.operation, request.operation_length) })
    else {
        return STATUS_FAILED;
    };
    let Some(payload_bytes) = (unsafe { borrow_bytes(request.payload, request.payload_length) })
    else {
        return STATUS_FAILED;
    };
    let Ok(operation) = str::from_utf8(operation_bytes) else {
        return STATUS_FAILED;
    };

    run(operation, payload_bytes)
}

unsafe fn borrow_bytes<'borrowed>(pointer: *const u8, length: usize) -> Option<&'borrowed [u8]> {
    if length == 0 {
        return Some(&[]);
    }

    if pointer.is_null() {
        return None;
    }

    Some(unsafe { slice::from_raw_parts(pointer, length) })
}

fn store_answer(reply: *mut Reply, answer: Vec<u8>) -> i32 {
    if answer.len() > MAXIMUM_MESSAGE_BYTES {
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

    fn raw_call(operation: &[u8], payload: &[u8], reply: *mut Reply) -> i32 {
        unsafe {
            freefall_call(
                operation.as_ptr(),
                operation.len(),
                payload.as_ptr(),
                payload.len(),
                reply,
            )
        }
    }

    fn status_of(operation: &[u8], payload: &[u8]) -> i32 {
        let mut reply = empty_reply();
        let status = raw_call(operation, payload, &mut reply);

        unsafe { freefall_reply_free(&mut reply) };

        status
    }

    fn call(operation: &[u8], payload: &[u8]) -> (i32, Vec<u8>) {
        let mut reply = empty_reply();
        let status = raw_call(operation, payload, &mut reply);

        let answer = match status {
            STATUS_OK => unsafe { slice::from_raw_parts(reply.data, reply.length) }.to_vec(),
            _ => Vec::new(),
        };

        unsafe { freefall_reply_free(&mut reply) };

        (status, answer)
    }

    #[test]
    fn version_handshake_answers_the_json_integer() {
        assert_eq!(call(b"system.version", b"{}"), (STATUS_OK, b"1".to_vec()));
    }

    #[test]
    fn unknown_operation_is_rejected_without_an_answer() {
        assert_eq!(call(b"system.halt", b"{}"), (STATUS_REJECTED, Vec::new()));
    }

    #[test]
    fn payload_that_is_not_an_object_is_rejected() {
        assert_eq!(
            call(b"system.version", b"null"),
            (STATUS_REJECTED, Vec::new())
        );
    }

    #[test]
    fn operation_that_is_not_utf8_fails() {
        assert_eq!(status_of(&[0xff, 0xfe], b"{}"), STATUS_FAILED);
    }

    #[test]
    fn a_missing_reply_pointer_is_rejected_before_the_operation_runs() {
        assert_eq!(
            raw_call(b"system.halt", b"{}", ptr::null_mut()),
            STATUS_FAILED
        );
    }

    #[test]
    fn a_request_over_the_message_limit_fails_before_it_is_read() {
        let mut reply = empty_reply();
        let operation = b"system.version";

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                MAXIMUM_MESSAGE_BYTES + 1,
                b"{}".as_ptr(),
                2,
                &mut reply,
            )
        };

        assert_eq!(status, STATUS_FAILED);
        assert!(reply.data.is_null());
    }

    #[test]
    fn a_combined_length_over_the_limit_fails() {
        let mut reply = empty_reply();
        let operation = b"system.version";

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                operation.len(),
                b"{}".as_ptr(),
                MAXIMUM_MESSAGE_BYTES,
                &mut reply,
            )
        };

        assert_eq!(status, STATUS_FAILED);
    }

    #[test]
    fn a_null_payload_pointer_fails() {
        let mut reply = empty_reply();
        let operation = b"system.version";

        let status = unsafe {
            freefall_call(
                operation.as_ptr(),
                operation.len(),
                ptr::null(),
                2,
                &mut reply,
            )
        };

        assert_eq!(status, STATUS_FAILED);
    }

    #[test]
    fn releasing_a_reply_clears_it_so_it_can_be_released_again() {
        let mut reply = empty_reply();
        assert_eq!(raw_call(b"system.version", b"{}", &mut reply), STATUS_OK);

        unsafe { freefall_reply_free(&mut reply) };
        assert!(reply.data.is_null());
        assert_eq!(reply.length, 0);

        unsafe { freefall_reply_free(&mut reply) };
    }

    #[test]
    fn freeing_a_null_reply_does_nothing() {
        unsafe { freefall_reply_free(ptr::null_mut()) };
    }
}
