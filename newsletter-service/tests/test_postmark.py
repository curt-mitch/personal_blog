import httpx
import pytest
import respx

from app.config import get_settings
from app.postmark import PostmarkError, build_broadcast_message, send_transactional

_ARGS = dict(to="reader@example.com", subject="Hi", html_body="<p>hi</p>", text_body="hi")


@respx.mock
@pytest.mark.asyncio
async def test_http_error_status_raises_postmark_error():
    respx.post("https://api.postmarkapp.com/email").mock(
        return_value=httpx.Response(422, json={"ErrorCode": 300, "Message": "bad"})
    )
    with pytest.raises(PostmarkError):
        await send_transactional(settings=get_settings(), **_ARGS)


@respx.mock
@pytest.mark.asyncio
async def test_transport_error_is_wrapped_as_postmark_error():
    # A timeout/connection failure must surface as PostmarkError, not a raw httpx
    # error, so callers only ever catch PostmarkError.
    respx.post("https://api.postmarkapp.com/email").mock(side_effect=httpx.ConnectTimeout("boom"))
    with pytest.raises(PostmarkError):
        await send_transactional(settings=get_settings(), **_ARGS)


def test_broadcast_message_disables_tracking_and_has_unsubscribe():
    settings = get_settings()
    msg = build_broadcast_message(
        to="reader@example.com",
        subject="Issue 1",
        html_body="<p>hi</p>",
        text_body="hi",
        unsubscribe_url="https://news.example.com/unsubscribe?token=abc",
        settings=settings,
    )
    # No reader tracking.
    assert msg["TrackOpens"] is False
    assert msg["TrackLinks"] == "None"
    # One-click unsubscribe headers present.
    header_names = {h["Name"] for h in msg["Headers"]}
    assert "List-Unsubscribe" in header_names
    assert "List-Unsubscribe-Post" in header_names
