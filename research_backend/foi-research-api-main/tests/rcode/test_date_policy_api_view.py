from foi_details.management_query import DetailQuery

def test_readonly_view_keeps_original_date_policy_separate_from_effective_fields():
    query=DetailQuery.__new__(DetailQuery)
    row={'original_fields':{'相對人回覆日期':None},'effective_fields':{'相對人回覆日期':'2026-01-26'},'_original_item':{'date_events':[{'event_type':'business_reply','raw_date':'115年1月5日'}],'date_null_reasons':{'相對人回覆日期':'多筆事件未選定'},'date_policy':{'human_approval':False}}}
    out=query.public(row)
    assert out['fields']==row['effective_fields']
    assert out['original_date_null_reasons']==row['_original_item']['date_null_reasons']
    assert out['original_date_events']==row['_original_item']['date_events']
    out['original_date_events'].clear()
    assert row['_original_item']['date_events']
