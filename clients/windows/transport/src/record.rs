use std::io::{self, BufRead};

use crate::limits::MAX_RECORD_BYTES;

/// Writes one newline-terminated record to the core's standard input.
pub trait RecordSink: Send {
    /// Writes the record bytes exactly as given.
    fn write_record(&self, line: &[u8]) -> io::Result<()>;
}

/// Reads newline-delimited records from the core's standard output.
pub trait RecordSource: Send {
    /// Returns the next record without its newline, or `None` at end of input.
    fn read_record(&mut self, limit: usize) -> io::Result<Option<Vec<u8>>>;
}

/// Checks that `line` holds one bounded record ending in a single newline.
pub(crate) fn check_outgoing_record(line: &[u8]) -> io::Result<()> {
    if line.is_empty() {
        return Err(invalid("the record is empty"));
    }
    if line[line.len() - 1] != b'\n' {
        return Err(invalid("the record needs a trailing newline"));
    }
    let content = &line[..line.len() - 1];
    if content.contains(&b'\n') {
        return Err(invalid("the record holds more than one line"));
    }
    if content.len() > MAX_RECORD_BYTES {
        return Err(invalid("the record exceeds the byte budget"));
    }
    Ok(())
}

/// Reads one record, bounded by `limit` bytes and without its newline.
///
/// The Windows pipe source and this module's tests call it; on other platforms
/// the transport has no pipe to read.
#[cfg_attr(not(windows), allow(dead_code))]
pub(crate) fn read_bounded_line<R: BufRead>(
    reader: &mut R,
    limit: usize,
) -> io::Result<Option<Vec<u8>>> {
    let mut record: Vec<u8> = Vec::new();
    loop {
        let available = reader.fill_buf()?;
        if available.is_empty() {
            return if record.is_empty() {
                Ok(None)
            } else {
                Err(invalid("the record ended without a newline"))
            };
        }
        let newline = available.iter().position(|&byte| byte == b'\n');
        let content = newline.unwrap_or(available.len());
        if record.len() + content > limit {
            return Err(invalid("the record exceeds the byte budget"));
        }
        record.extend_from_slice(&available[..content]);
        reader.consume(content + usize::from(newline.is_some()));
        if newline.is_some() {
            return Ok(Some(record));
        }
    }
}

fn invalid(reason: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn splits_records_on_newlines() {
        let mut reader: &[u8] = b"one\ntwo\n";

        assert_eq!(
            read_bounded_line(&mut reader, MAX_RECORD_BYTES).unwrap(),
            Some(b"one".to_vec())
        );
        assert_eq!(
            read_bounded_line(&mut reader, MAX_RECORD_BYTES).unwrap(),
            Some(b"two".to_vec())
        );
        assert_eq!(
            read_bounded_line(&mut reader, MAX_RECORD_BYTES).unwrap(),
            None
        );
    }

    #[test]
    fn accepts_a_record_at_exactly_the_budget() {
        let mut bytes = vec![b'a'; MAX_RECORD_BYTES];
        bytes.push(b'\n');

        let mut reader: &[u8] = &bytes;
        let record = read_bounded_line(&mut reader, MAX_RECORD_BYTES).unwrap();

        assert_eq!(record.map(|bytes| bytes.len()), Some(MAX_RECORD_BYTES));
    }

    #[test]
    fn rejects_a_record_past_the_budget() {
        let mut bytes = vec![b'a'; MAX_RECORD_BYTES + 1];
        bytes.push(b'\n');

        let mut reader: &[u8] = &bytes;
        let error = read_bounded_line(&mut reader, MAX_RECORD_BYTES).unwrap_err();

        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
    }

    #[test]
    fn rejects_a_record_left_open_at_end_of_input() {
        let mut reader: &[u8] = b"half";

        let error = read_bounded_line(&mut reader, MAX_RECORD_BYTES).unwrap_err();

        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
    }

    #[test]
    fn rejects_an_empty_record_to_send() {
        assert!(check_outgoing_record(b"").is_err());
    }

    #[test]
    fn rejects_a_record_without_a_trailing_newline() {
        assert!(check_outgoing_record(b"{}").is_err());
    }

    #[test]
    fn rejects_more_than_one_record() {
        assert!(check_outgoing_record(b"{}\n{}\n").is_err());
    }

    #[test]
    fn accepts_one_terminated_record() {
        assert!(check_outgoing_record(b"{}\n").is_ok());
    }
}
