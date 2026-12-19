import io

from runtime import server, wire

SECRET_MARKER = "synthetic-secret-marker-7f3a"


class _FailingSettings:
    def read(self) -> wire.Settings:
        return wire.Settings()

    def apply(self, changes: wire.Changes) -> wire.Settings:
        raise RuntimeError(f"settings failed with {SECRET_MARKER}")


def _serve(line: str, settings: object = None) -> tuple[str, str]:
    output = io.StringIO()
    errors = io.StringIO()
    instance = server.Server(
        lambda **kwargs: object(),
        iter([line]),
        output,
        error_writer=errors,
        settings=object() if settings is None else settings,
        presence=lambda: (False, None),
    )
    instance.serve()
    return output.getvalue(), errors.getvalue()


def test_a_malformed_record_never_logs_its_content():
    line = f'{{"v":1,"type":"say","text":"{SECRET_MARKER}'

    output, errors = _serve(line)

    assert SECRET_MARKER not in errors
    assert SECRET_MARKER not in output
    assert "cannot be decoded" in errors
    assert "WireError" in errors


def test_a_record_with_an_unknown_field_never_leaks_its_content():
    line = f'{{"v":1,"type":"quit","unknown_field":"{SECRET_MARKER}"}}'

    output, errors = _serve(line)

    assert wire.decode(output.strip()) == wire.Bye()
    assert SECRET_MARKER not in output
    assert SECRET_MARKER not in errors


def test_a_record_with_an_unknown_enum_value_never_logs_its_content():
    line = f'{{"v":1,"type":"privacy_add","kind":"{SECRET_MARKER}","value":"example.com"}}'

    output, errors = _serve(line)

    assert SECRET_MARKER not in output
    assert SECRET_MARKER not in errors
    assert "cannot be decoded" in errors


def test_a_handler_failure_reports_its_category_without_its_message():
    line = '{"v":1,"type":"settings_set","changes":{}}'

    output, errors = _serve(line, settings=_FailingSettings())

    record = wire.decode(output.strip())
    assert isinstance(record, wire.Error)
    assert record.fatal is False
    assert record.message == "RuntimeError"
    assert SECRET_MARKER not in output
    assert SECRET_MARKER not in errors
