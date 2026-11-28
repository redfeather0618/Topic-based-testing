import pytest
from foi_details.scenario_task import project
from foi_details.contract import SCENARIOS

def test_previous_rule_set_can_only_be_projected_in_explicit_history_mode():
    # v4完整情境表不是任意子集；歷史沒有新情境，不能替它倒填NO。
    labels=SCENARIOS['R02'][:17]
    decisions={s:dict(decision='NO',snippet_ids=[],reason='歷史回答') for s in labels}
    assert project('R02',decisions,legacy=True)==([],[])
    with pytest.raises(ValueError):project('R02',decisions)
    decisions.pop(labels[-1])
    with pytest.raises(ValueError):project('R02',decisions,legacy=True)
