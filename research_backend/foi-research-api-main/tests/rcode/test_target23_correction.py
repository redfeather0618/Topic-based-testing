from foi_details.procedures import has_explicit_no_correction


def test_explicit_refusal_to_continue_correction():
    assert has_explicit_no_correction('本中心通知補正。申請人表示未再進行後續補正。')
    assert not has_explicit_no_correction('本中心通知補正。申請人並未表示未再進行後續補正。')
