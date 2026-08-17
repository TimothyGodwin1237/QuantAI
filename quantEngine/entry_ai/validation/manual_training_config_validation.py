from entry_ai.config.training_config import TrainingConfig

def test_negative_train_ratio():
    try:
        TrainingConfig(train_ratio=-0.1, validation_ratio=0.6, test_ratio=0.5)
        assert False, "Should reject negative train_ratio"
    except ValueError as e:
        assert "train_ratio must be > 0" in str(e)

def test_zero_validation_ratio():
    try:
        TrainingConfig(train_ratio=0.7, validation_ratio=0.0, test_ratio=0.3)
        assert False, "Should reject zero validation_ratio"
    except ValueError as e:
        assert "validation_ratio must be > 0" in str(e)

def test_invalid_sum():
    try:
        TrainingConfig(train_ratio=0.7, validation_ratio=0.2, test_ratio=0.2)
        assert False, "Should reject ratios that do not sum to 1"
    except ValueError as e:
        assert "Split ratios must sum to 1.0" in str(e)

def test_invalid_timezone():
    try:
        TrainingConfig(session_timezone="Invalid/Timezone")
        assert False, "Should reject invalid timezone"
    except ValueError as e:
        assert "Invalid session_timezone" in str(e)

def test_invalid_session_format():
    try:
        TrainingConfig(session_start="invalid")
        assert False, "Should reject invalid session format"
    except ValueError as e:
        assert "Invalid session time format" in str(e)

def test_reversed_session():
    try:
        TrainingConfig(session_start="15:30", session_end="09:15")
        assert False, "Should reject reversed session"
    except ValueError as e:
        assert "session_start must be before session_end" in str(e)

def test_invalid_min_trade_rate():
    try:
        TrainingConfig(min_trade_rate=1.5)
        assert False, "Should reject min_trade_rate > 1"
    except ValueError as e:
        assert "min_trade_rate must be between 0 and 1 inclusive" in str(e)

def test_invalid_types():
    try:
        TrainingConfig(train_ratio="0.7")
        assert False, "Should reject string ratio"
    except ValueError as e:
        assert "train_ratio must be a number" in str(e)
        
    try:
        TrainingConfig(validation_ratio=True)
        assert False, "Should reject boolean ratio"
    except ValueError as e:
        assert "validation_ratio must be a number" in str(e)
        
    try:
        TrainingConfig(min_trade_rate=False)
        assert False, "Should reject boolean min_trade_rate"
    except ValueError as e:
        assert "min_trade_rate must be a number" in str(e)

def test_default_config():
    # Should not raise any exceptions
    config = TrainingConfig()
    assert config.train_ratio == 0.70
    assert config.validation_ratio == 0.15
    assert config.test_ratio == 0.15

if __name__ == "__main__":
    print("Running TrainingConfig Validation...")
    test_negative_train_ratio()
    test_zero_validation_ratio()
    test_invalid_sum()
    test_invalid_timezone()
    test_invalid_session_format()
    test_reversed_session()
    test_invalid_min_trade_rate()
    test_invalid_types()
    test_default_config()
    print("TrainingConfig Validation PASSED.")
