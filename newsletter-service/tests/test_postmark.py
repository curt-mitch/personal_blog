from app.config import get_settings
from app.postmark import build_broadcast_message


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
