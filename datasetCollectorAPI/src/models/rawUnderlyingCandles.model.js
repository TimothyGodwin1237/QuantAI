const { DataTypes } = require('sequelize');
const { sequelize } = require('../config/database');

const RawUnderlyingCandle = sequelize.define('RawUnderlyingCandle', {
  id: {
    type: DataTypes.BIGINT,
    primaryKey: true,
    autoIncrement: true
  },
  symbol: {
    type: DataTypes.STRING(50),
    allowNull: false
  },
  token: {
    type: DataTypes.STRING(50),
    allowNull: true
  },
  interval: {
    type: DataTypes.STRING(20),
    allowNull: false
  },
  timestamp: {
    type: DataTypes.DATE,
    allowNull: false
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
    allowNull: false,
    get() {
      const val = this.getDataValue('volume');
      return val === null ? null : parseInt(val, 10);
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
  tableName: 'raw_underlying_candles',
  timestamps: false,
  indexes: [
    {
      name: 'idx_raw_candles_symbol_interval_ts',
      unique: true,
      fields: ['symbol', 'interval', 'timestamp']
    }
  ]
});

module.exports = RawUnderlyingCandle;
