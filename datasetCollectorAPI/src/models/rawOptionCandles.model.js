const { DataTypes } = require('sequelize');
const { sequelize } = require('../config/database');

const RawOptionCandle = sequelize.define('RawOptionCandle', {
  id: {
    type: DataTypes.BIGINT,
    primaryKey: true,
    autoIncrement: true
  },
  instrument_token: {
    type: DataTypes.STRING(50),
    allowNull: true
  },
  symbol: {
    type: DataTypes.STRING(50),
    allowNull: false
  },
  underlying: {
    type: DataTypes.STRING(50),
    allowNull: true
  },
  exchange: {
    type: DataTypes.STRING(20),
    allowNull: true
  },
  expiry_flag: {
    type: DataTypes.STRING(20),
    allowNull: true
  },
  expiry_code: {
    type: DataTypes.INTEGER,
    allowNull: true
  },
  expiry_date: {
    type: DataTypes.DATEONLY,
    allowNull: true
  },
  strike: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('strike');
      return val === null ? null : parseFloat(val);
    }
  },
  option_type: {
    type: DataTypes.STRING(10),
    allowNull: false // CALL or PUT
  },
  timestamp: {
    type: DataTypes.DATE,
    allowNull: false
  },
  days_to_expiry: {
    type: DataTypes.DECIMAL(10, 4),
    allowNull: true,
    get() {
      const val = this.getDataValue('days_to_expiry');
      return val === null ? null : parseFloat(val);
    }
  },
  days_to_expiry_percent: {
    type: DataTypes.DECIMAL(10, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('days_to_expiry_percent');
      return val === null ? null : parseFloat(val);
    }
  },
  expiry_progress_percent: {
    type: DataTypes.DECIMAL(10, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('expiry_progress_percent');
      return val === null ? null : parseFloat(val);
    }
  },
  underlying_close: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('underlying_close');
      return val === null ? null : parseFloat(val);
    }
  },
  open: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: false,
    get() {
      const val = this.getDataValue('open');
      return val === null ? null : parseFloat(val);
    }
  },
  high: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: false,
    get() {
      const val = this.getDataValue('high');
      return val === null ? null : parseFloat(val);
    }
  },
  low: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: false,
    get() {
      const val = this.getDataValue('low');
      return val === null ? null : parseFloat(val);
    }
  },
  close: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: false,
    get() {
      const val = this.getDataValue('close');
      return val === null ? null : parseFloat(val);
    }
  },
  volume: {
    type: DataTypes.BIGINT,
    allowNull: true,
    get() {
      const val = this.getDataValue('volume');
      return val === null ? null : parseInt(val, 10);
    }
  },
  open_interest: {
    type: DataTypes.BIGINT,
    allowNull: true,
    get() {
      const val = this.getDataValue('open_interest');
      return val === null ? null : parseInt(val, 10);
    }
  },
  change_in_oi: {
    type: DataTypes.BIGINT,
    allowNull: true,
    get() {
      const val = this.getDataValue('change_in_oi');
      return val === null ? null : parseInt(val, 10);
    }
  },
  implied_volatility: {
    type: DataTypes.DECIMAL(10, 4),
    allowNull: true,
    get() {
      const val = this.getDataValue('implied_volatility');
      return val === null ? null : parseFloat(val);
    }
  },
  atm_distance: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('atm_distance');
      return val === null ? null : parseFloat(val);
    }
  },
  moneyness: {
    type: DataTypes.DECIMAL(10, 6),
    allowNull: true,
    get() {
      const val = this.getDataValue('moneyness');
      return val === null ? null : parseFloat(val);
    }
  },
  candle_range: {
    type: DataTypes.DECIMAL(12, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('candle_range');
      return val === null ? null : parseFloat(val);
    }
  },
  premium_return: {
    type: DataTypes.DECIMAL(10, 6),
    allowNull: true,
    get() {
      const val = this.getDataValue('premium_return');
      return val === null ? null : parseFloat(val);
    }
  },
  spot_return: {
    type: DataTypes.DECIMAL(10, 6),
    allowNull: true,
    get() {
      const val = this.getDataValue('spot_return');
      return val === null ? null : parseFloat(val);
    }
  },
  oi_change_percent: {
    type: DataTypes.DECIMAL(10, 4),
    allowNull: true,
    get() {
      const val = this.getDataValue('oi_change_percent');
      return val === null ? null : parseFloat(val);
    }
  },
  session_progress_percent: {
    type: DataTypes.DECIMAL(6, 2),
    allowNull: true,
    get() {
      const val = this.getDataValue('session_progress_percent');
      return val === null ? null : parseFloat(val);
    }
  },
  is_muhurat: {
    type: DataTypes.BOOLEAN,
    allowNull: false,
    defaultValue: false
  }
}, {
  tableName: 'raw_option_candles',
  timestamps: true,
  createdAt: 'created_at',
  updatedAt: 'updated_at',
  indexes: [
    {
      name: 'idx_raw_option_candles_unique',
      unique: true,
      fields: ['symbol', 'option_type', 'expiry_flag', 'expiry_code', 'expiry_date', 'strike', 'timestamp']
    },
    {
      name: 'idx_raw_option_candles_lookup',
      fields: ['symbol', 'option_type', 'timestamp']
    }
  ]
});

module.exports = RawOptionCandle;
