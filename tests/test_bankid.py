from slotsnipe.bankid import BankIdOrder, BankIdPoll, BankIdStatus


def test_app_link_carries_autostart_token() -> None:
    order = BankIdOrder(reference={}, autostart_token="tok-123", qr_code="bankid.x")
    assert order.app_link.startswith("https://app.bankid.com/")
    assert "autostarttoken=tok-123" in order.app_link


def test_poll_completed() -> None:
    assert BankIdPoll(status="Completed", qr_code=None).completed
    assert not BankIdPoll(status="Pending", qr_code=None).completed


def test_poll_failed_states() -> None:
    assert BankIdPoll(status="Expired", qr_code=None).failed
    assert BankIdPoll(status=BankIdStatus.CANCELLED, qr_code=None).failed
    assert not BankIdPoll(status="Pending", qr_code=None).failed
    assert not BankIdPoll(status=None, qr_code=None).failed
