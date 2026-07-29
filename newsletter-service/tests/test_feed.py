from app.feed import parse_feed

SAMPLE = """<?xml version="1.0"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>A Marvelous Balance</title>
    <item>
      <title>Newest Post</title>
      <link>https://curt-mitch.com/blog/newest</link>
      <description>A short summary.</description>
      <content:encoded><![CDATA[<p>Full <strong>body</strong> here.</p>]]></content:encoded>
    </item>
    <item>
      <title>Older Post</title>
      <link>https://curt-mitch.com/blog/older</link>
      <description>Only a description, no content.</description>
    </item>
  </channel>
</rss>
"""


def test_parse_feed_prefers_content_encoded():
    items = parse_feed(SAMPLE)
    assert len(items) == 2
    assert items[0].title == "Newest Post"
    assert items[0].content_html == "<p>Full <strong>body</strong> here.</p>"
    assert items[0].content_text == "Full body here."


def test_parse_feed_falls_back_to_description():
    items = parse_feed(SAMPLE)
    assert items[1].content_html == "Only a description, no content."


def test_feed_order_is_document_order():
    items = parse_feed(SAMPLE)
    # index 0 is the first (newest) item, matching the CLI's --index semantics
    assert [i.title for i in items] == ["Newest Post", "Older Post"]
