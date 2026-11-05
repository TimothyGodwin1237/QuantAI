import numpy as np
import pandas as pd

from research.option_surface_20261104.context import LEVEL_FEATURES
from research.option_surface_20261104.run import matched_data, VARIANTS


def sample():
    frame=pd.DataFrame({'timestamp':pd.date_range('2024-01-02T04:00Z',periods=4,freq='min')})
    context=pd.DataFrame({'price_action_side':[0,1,0,1], 'research_options_available':[True]*4})
    base=(frame,pd.Series([1]*4),np.ones(4,bool),np.array([0,1,2,-1]),np.array([0,1,2,-1]),
          context,pd.DataFrame({'core':[1.,2.,3.,4.]}),['core'],np.ones(4,bool))
    aligned=pd.DataFrame({LEVEL_FEATURES[0]:[.2,.3,.4,.5],LEVEL_FEATURES[1]:[.1,.2,.3,.4],
                          'option_surface_available':[True]*4})
    return base,aligned


def test_variants_share_population_and_keep_unknown_outcome_timeline():
    base,one=sample();three=one.copy();three.loc[2,'option_surface_available']=False
    outputs=[matched_data(base,one,three,variant) for variant in VARIANTS]
    for output in outputs:
        assert len(output[0])==4
        np.testing.assert_array_equal(output[-1],[True,True,False,True])
        assert output[3][-1]==-1 and output[-1][-1]
        assert output[5].price_action_side.tolist()==[0,1,2,1]
    assert base[5].price_action_side.tolist()==[0,1,0,1]
    assert list(base[6])==['core']
    np.testing.assert_allclose(outputs[1][6]['relative_'+LEVEL_FEATURES[0]],[.2,-.3,.4,-.5])


def test_nonfinite_information_is_not_backfilled_or_hidden_from_control():
    base,one=sample();three=one.copy();one.loc[1,LEVEL_FEATURES[0]]=np.nan
    for variant in VARIANTS:
        output=matched_data(base,one,three,variant)
        np.testing.assert_array_equal(output[-1],[True,False,True,True])
        assert not output[5].research_options_available.iloc[1]


def test_outcomes_cannot_change_feature_population():
    base,one=sample();changed=list(base);changed[3]=np.full(4,-1)
    before=matched_data(base,one,one,'surface_lag1')
    after=matched_data(changed,one,one,'surface_lag1')
    np.testing.assert_array_equal(before[-1],after[-1])
    pd.testing.assert_frame_equal(before[5],after[5])
    pd.testing.assert_frame_equal(before[6],after[6])
