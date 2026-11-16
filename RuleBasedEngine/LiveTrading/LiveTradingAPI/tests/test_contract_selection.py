"""Near-ATM universe and per-contract premium regression fixtures."""
from copy import deepcopy
from datetime import datetime

import pytest
from sqlalchemy import create_engine

from app.db import Store, metadata, settings_table
from app.paper import contract_selection_policy, readiness, select_candidates
from app.settings import IST, PaperSettings

EXPIRY = '2026-11-17'
NOW = datetime(2026, 11, 16, 14, 16, 10, tzinfo=IST)


def market(strikes=(25150, 25200, 26650, 26700, 26750), side='PUT', spot=25184.2):
    contracts, chain = [], {'last_price': spot, 'oc': {}}
    for strike in strikes:
        sid = str(strike)
        contract = {'security_id': sid, 'symbol': 'NIFTY', 'option_type': 'PE' if side == 'PUT' else 'CE',
                    'expiry': EXPIRY, 'strike': strike, 'lot_size': 65, 'tick_size': .05}
        contracts.append(contract)
        chain['oc'][str(strike)] = {'pe' if side == 'PUT' else 'ce': {
            'security_id': sid, 'implied_volatility': 14 if strike < 26000 else 495,
            'greeks': {'delta': -.5 if side == 'PUT' else .5, 'gamma': .001, 'theta': -15, 'vega': 10}}}
    return chain, contracts


@pytest.mark.parametrize('side', ['CALL', 'PUT'])
def test_decision19_far_strikes_excluded_before_greeks_even_with_passing_delta(side):
    chain, contracts = market(side=side)
    diagnostics = []
    selected = select_candidates(chain, contracts, side, 25184.2, EXPIRY, PaperSettings(), diagnostics)
    assert [s['contract']['strike'] for s in selected] == [25200, 25150]
    for item in diagnostics:
        if float(item['strike']) > 26000:
            assert item['checks']['STRIKE_DISTANCE'] is False
            assert item['greek_checks_evaluated'] is False
    assert selected[0]['selection_policy']['reference_price'] == 25184.2


def test_no_valid_nearby_greeks_means_skip_not_distant_fallback():
    chain, contracts = market()
    for strike in ('25150', '25200'): chain['oc'][strike]['pe']['greeks']['delta'] = -.9
    assert not select_candidates(chain, contracts, 'PUT', 25184.2, EXPIRY, PaperSettings())
    # A sparse master/chain containing only distant contracts must not redefine ATM.
    chain, contracts = market(strikes=(26650, 26700))
    assert not select_candidates(chain, contracts, 'PUT', 25184.2, EXPIRY, PaperSettings())


def test_absolute_distance_boundaries_and_custom_window():
    chain, contracts = market(strikes=(25100, 25200, 25300, 25300.01), spot=25200)
    selected = select_candidates(chain, contracts, 'PUT', 25200, EXPIRY, PaperSettings())
    assert [s['contract']['strike'] for s in selected] == [25200, 25100, 25300]
    assert len(select_candidates(chain, contracts, 'PUT', 25200, EXPIRY,
                                 PaperSettings(max_strike_distance_points=25))) == 1


def test_latest_chain_underlying_defines_window_not_old_signal_price():
    chain, contracts = market(strikes=(25150, 25250, 25300), spot=25284.2)
    selected = select_candidates(chain, contracts, 'PUT', 25184.2, EXPIRY, PaperSettings())
    assert [s['contract']['strike'] for s in selected] == [25300, 25250]
    assert selected[0]['selection_policy']['reference_source'] == 'OPTION_CHAIN_UNDERLYING'
    # Legacy responses without an underlying value may use the causal signal close.
    chain.pop('last_price')
    assert contract_selection_policy(chain, 25184.2, PaperSettings())['reference_source'] == 'SIGNAL_CLOSE'


@pytest.mark.parametrize('spot', [0, -1, None, float('nan'), '25184'])
def test_invalid_present_underlying_does_not_silently_use_signal_close(spot):
    chain, contracts = market(spot=spot)
    assert not select_candidates(chain, contracts, 'PUT', 25184.2, EXPIRY, PaperSettings())


def test_wrong_underlying_expiry_type_and_strike_mapping_are_ineligible():
    chain, contracts = market(strikes=(25150, 25200, 25250, 25300), spot=25200)
    contracts[0]['symbol'] = 'BANKNIFTY'
    contracts[1]['expiry'] = '2026-11-23'
    contracts[2]['option_type'] = 'CE'
    contracts[3]['strike'] = 25250  # chain strike and instrument strike disagree
    assert not select_candidates(chain, contracts, 'PUT', 25200, EXPIRY, PaperSettings())


def test_bad_chain_strike_keys_are_rejected_safely():
    chain, contracts = market(strikes=(25200,))
    option = chain['oc'].pop('25200')
    for key in ('bad', 'NaN', 'inf'): chain['oc'][key] = option
    assert not select_candidates(chain, contracts, 'PUT', 25184.2, EXPIRY, PaperSettings())


def test_premiums_stay_bound_to_correct_contract_without_a_100_rupee_cap():
    chain, contracts = market(strikes=(25150, 25200))
    selected = select_candidates(chain, contracts, 'PUT', 25184.2, EXPIRY, PaperSettings())
    decision = {'signal': 'PUT', 'as_of': NOW.replace(second=0).isoformat(), 'price': 25184.2}
    for candidate, ask, expected in ((selected[0], 88.85, 88.90), (selected[1], 66.30, 66.35)):
        q = {'security_id': candidate['contract']['security_id'], 'ask': ask, 'bid': ask-.2,
             'ask_quantity': 65, 'bid_quantity': 65, 'received_at': NOW.isoformat(), 'trade_at': NOW.isoformat()}
        report = readiness(decision, candidate, q, 50000, PaperSettings(), NOW, NOW)
        assert report['passed'] and report['entry'] == expected and report['capital_required'] < 6000
        wrong = readiness(decision, candidate, dict(q, security_id='WRONG'), 50000, PaperSettings(), NOW, NOW)
        assert not wrong['checks']['QUOTE_MATCHES_CONTRACT']
        higher = readiness(decision, candidate, dict(q, bid=149.8, ask=150), 50000, PaperSettings(), NOW, NOW)
        assert higher['passed'] and higher['entry'] == 150.05  # no arbitrary premium<100 filter


def test_readiness_defends_against_bypassing_selection_window():
    chain, contracts = market(strikes=(26650,))
    selected = {'contract': contracts[0], 'option': chain['oc']['26650']['pe']}
    q = {'security_id': '26650', 'ask': 80, 'bid': 79.8, 'ask_quantity': 65, 'bid_quantity': 65,
         'received_at': NOW.isoformat(), 'trade_at': NOW.isoformat()}
    report = readiness({'signal': 'PUT', 'as_of': NOW.isoformat(), 'price': 25184.2}, selected, q,
                       50000, PaperSettings(), NOW, NOW)
    assert not report['checks']['STRIKE_DISTANCE'] and not report['passed']


def test_setting_migration_preserves_existing_values_and_frozen_session():
    engine = create_engine('sqlite://')
    metadata.create_all(engine)
    store = Store(engine)
    legacy = PaperSettings(target_rupees=12).model_dump()
    legacy.pop('max_strike_distance_points')
    session = store.session('2026-11-16', {'paper': deepcopy(legacy), 'hash': 'immutable'})
    with store.transaction() as conn: conn.execute(settings_table.insert().values(id=1, data=legacy))
    assert store.settings()['max_strike_distance_points'] == 100
    assert store.settings()['target_rupees'] == 12
    store.settings(PaperSettings(max_strike_distance_points=50))
    assert store.settings()['max_strike_distance_points'] == 50
    assert store.session('2026-11-16')['snapshot'] == session['snapshot']
    engine.dispose()


@pytest.mark.parametrize('limit', [0, -1, 501, float('nan')])
def test_invalid_distance_settings_are_rejected(limit):
    with pytest.raises(ValueError): PaperSettings(max_strike_distance_points=limit)
