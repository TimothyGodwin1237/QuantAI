const { DataTypes } = require('sequelize');
const { sequelize } = require('../config/database');

const MarketSymbol = sequelize.define('MarketSymbol', {
  id: {
    type: DataTypes.INTEGER,
    autoIncrement: true,
    primaryKey: true
  },
  token: {
    type: DataTypes.STRING(50),
    allowNull: false
  },
  symbol: {
    type: DataTypes.STRING(50),
    allowNull: false
  },
  name: {
    type: DataTypes.STRING(100),
    allowNull: true
  },
  expiry: {
    type: DataTypes.STRING(30),
    allowNull: true
  },
  strike: {
    type: DataTypes.STRING(30),
    allowNull: true
  },
  lotsize: {
    type: DataTypes.STRING(30),
    allowNull: true
  },
  instrumenttype: {
    type: DataTypes.STRING(30),
    allowNull: true
  },
  exch_seg: {
    type: DataTypes.STRING(20),
    allowNull: true
  },
  tick_size: {
    type: DataTypes.STRING(30),
    allowNull: true
  }
}, {
  tableName: 'market_symbols',
  timestamps: false,
  indexes: [
    {
      name: 'idx_market_symbols_token_seg',
      fields: ['token', 'exch_seg']
    },
    {
      name: 'idx_market_symbols_symbol',
      fields: ['symbol']
    },
    {
      name: 'idx_market_symbols_exch_seg',
      fields: ['exch_seg']
    }
  ]
});

module.exports = MarketSymbol;
