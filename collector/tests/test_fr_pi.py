

def test_sec_trade_through_is_not_trade():
    from tradesignal.fr_pi import PIDocument, classify
    d = PIDocument(document_number="2099-1", title="The Trade-Through Rule and Locked and Crossed Markets Provisions of Regulation NMS",
                   doc_type="Proposed Rule", agencies=["Securities and Exchange Commission"], filing_type="regular",
                   filed_at=None, scheduled_pub_date=None, pdf_url=None, html_url=None)
    assert classify(d).relevance == "none"
